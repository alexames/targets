# Opt-in, per-target toolchain hygiene knobs for cpp_target: warning level,
# warnings-as-errors, sanitizers, and link-time optimization.
#
# Everything here is OFF by default. A target gets these flags only when the call or
# targets_configure() asks for them. Every flag is compiler-aware -- translated per MSVC / GCC /
# Clang via CXX_COMPILER_ID generator expressions -- and no-ops (or warns) where a toolchain
# cannot honor it.
#
# Each flag is wrapped in its OWN generator expression (rather than a single expression
# expanding to a ';'-list) so that the flags remain distinct list elements in the
# COMPILE_OPTIONS/LINK_OPTIONS properties and every generator expression stays bracket-
# balanced.

include_guard(GLOBAL)

# Validate the WARNINGS level. An empty value (the keyword omitted) is allowed and means
# "inject nothing", identical to "default". RULE names the calling rule for diagnostics.
#
# The accepted levels are defined inside the function (not as a module-scope variable):
# this module uses include_guard(GLOBAL), so its body runs only in the first directory
# scope that includes Targets, and a module-scope set() would be invisible to targets
# declared in other directories. Function bodies are global, so this stays correct
# everywhere.
#   off     -> silence warnings  (/W0 on MSVC, -w on GCC/Clang)
#   default -> inject nothing    (the compiler/CMake default; identical to omitting WARNINGS)
#   strict  -> a high level      (/W4 on MSVC, -Wall -Wextra -Wpedantic on GCC/Clang)
function(_targets_validate_warnings RULE LEVEL)
  if("${LEVEL}" STREQUAL "")
    return()
  endif()
  set(_levels off default strict)
  if(NOT "${LEVEL}" IN_LIST _levels)
    string(REPLACE ";" ", " _levels_pretty "${_levels}")
    message(FATAL_ERROR
      "${RULE}: WARNINGS '${LEVEL}' is not a valid level. Choose one of: ${_levels_pretty}.")
  endif()
endfunction()

# Report whether the toolchain can optimize at link time. CMake builds a small project to find
# out, which takes seconds, so the cache keeps a good answer, as it does for the checks of
# compiler flags. CONTEXT names the target that asks first.
function(_targets_supports_lto OUT_VAR CONTEXT)
  set(${OUT_VAR} TRUE PARENT_SCOPE)
  if(TARGETS_HAS_LTO)
    return()
  endif()
  _targets_property(missing GLOBAL PROPERTY _targets_has_no_lto)
  if(NOT missing)
    include(CheckIPOSupported)
    check_ipo_supported(RESULT works OUTPUT details LANGUAGES CXX)
    if(works)
      set(TARGETS_HAS_LTO TRUE CACHE INTERNAL "Whether the toolchain can optimize at link time")
      return()
    endif()
    set_property(GLOBAL PROPERTY _targets_has_no_lto TRUE)
    message(WARNING
      "${CONTEXT} requested LTO but interprocedural optimization is not supported by this "
      "toolchain; skipping, also for every other target. Details: ${details}")
  endif()
  set(${OUT_VAR} FALSE PARENT_SCOPE)
endfunction()

# Apply the opt-in hygiene knobs to a single target. Arguments are passed by keyword:
#   TARGET     <name>                 the target to configure (required)
#   CONTEXT    <text>                 how messages name the rule and the target (required)
#   WARNINGS   <off|default|strict>   warning level (empty/absent -> inject nothing)
#   WERROR     <ON|OFF>               treat warnings as errors
#   SANITIZERS <name>...              e.g. address undefined thread
#   LTO        <ON|OFF>               enable interprocedural optimization when supported
#
# OFF also undoes what the CMAKE_... variable of the same purpose does. Without the keyword, that
# variable decides.
#
# The caller validates WARNINGS; an unsupported sanitizer and an unsupported LTO toolchain
# each produce a WARNING and are skipped, so no knob turns an opt-in into a failed configure.
function(_targets_apply_toolchain_hygiene)
  set(one_value_args TARGET CONTEXT WARNINGS WERROR LTO)
  set(multi_value_args SANITIZERS)
  cmake_parse_arguments(PARSE_ARGV 0 h "" "${one_value_args}" "${multi_value_args}")

  set(msvc "$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>")  # Not for MASM

  # --- Warning level ---------------------------------------------------------------------
  # Flags are gated per-compiler with generator expressions so MSVC-only and GCC/Clang-only
  # forms never leak to the wrong toolchain. "default" (and an omitted WARNINGS) inject
  # nothing, preserving the compiler/CMake default.
  if(h_WARNINGS STREQUAL "strict")
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/W4>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wextra>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wpedantic>")
  elseif(h_WARNINGS STREQUAL "off")
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/W0>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-w>")
  endif()

  # --- Warnings as errors ----------------------------------------------------------------
  if(h_WERROR)
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/WX>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Werror>")
  elseif(DEFINED h_WERROR)
    set_property(TARGET ${h_TARGET} PROPERTY COMPILE_WARNING_AS_ERROR OFF)
  endif()

  # --- Sanitizers ------------------------------------------------------------------------
  # GCC/Clang accept a comma-separated sanitizer list and require the SAME flag at COMPILE
  # and LINK time (the flag both instruments code and pulls in the runtime). MSVC provides
  # only AddressSanitizer, as a compile option (its linker links the runtime automatically);
  # every other sanitizer is skipped there with a warning.
  if(h_SANITIZERS)
    string(REPLACE ";" "," _san_csv "${h_SANITIZERS}")
    target_compile_options(${h_TARGET} PRIVATE
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-fsanitize=${_san_csv}>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-fno-omit-frame-pointer>")
    # What links a library needs the runtime as well. CMake does not link a static library, so
    # the program that uses it is the only one to bring that.
    set(scope PUBLIC)
    get_target_property(type ${h_TARGET} TYPE)
    if(type STREQUAL "EXECUTABLE")
      set(scope PRIVATE)
    endif()
    target_link_options(${h_TARGET} ${scope}
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-fsanitize=${_san_csv}>")

    if("address" IN_LIST h_SANITIZERS)
      # MSVC AddressSanitizer is incompatible with the Debug runtime checks (/RTC1, part of
      # CMake's default CMAKE_CXX_FLAGS_DEBUG); cl.exe hard-errors (D8016) on that
      # combination. Edit-and-continue debug info (/ZI) is a second such conflict wherever
      # cpp_target injects it, which is Debug with no compiler launcher configured and no
      # whole-program optimization on the target. Gate the flag to non-Debug configurations
      # so an opted-in Debug build is a clean no-op instead of a compile error -- honoring
      # "no-op where unsupported" -- while Release / RelWithDebInfo get real ASan.
      target_compile_options(${h_TARGET} PRIVATE
        "$<$<AND:${msvc},$<NOT:$<CONFIG:Debug>>>:/fsanitize=address>")
    endif()

    # On MSVC, report (once, at configure time) the sanitizers that will not be applied:
    # everything other than address is unsupported, and address itself is limited to
    # non-Debug configurations (see above). CMAKE_CXX_COMPILER_ID is known at configure time,
    # so these diagnostics fire only for an actual MSVC build.
    if(CMAKE_CXX_COMPILER_ID MATCHES "MSVC")
      set(_unsupported "")
      foreach(_san IN LISTS h_SANITIZERS)
        if(NOT _san STREQUAL "address")
          list(APPEND _unsupported "${_san}")
        endif()
      endforeach()
      if(_unsupported)
        string(REPLACE ";" ", " _unsupported "${_unsupported}")
        message(WARNING
          "${h_CONTEXT} requested sanitizer(s) MSVC does not support: "
          "${_unsupported}. MSVC only provides AddressSanitizer (/fsanitize=address); the "
          "unsupported sanitizer(s) were skipped.")
      endif()
      if("address" IN_LIST h_SANITIZERS)
        message(STATUS
          "${h_CONTEXT} enables MSVC AddressSanitizer for non-Debug "
          "configurations only; Debug is skipped because its runtime checks (/RTC1) are "
          "incompatible with /fsanitize=address. Build Release or RelWithDebInfo for ASan.")
      endif()
    endif()
  endif()

  # --- Link-time optimization (IPO) ------------------------------------------------------
  # Use CMake's INTERPROCEDURAL_OPTIMIZATION target property, gated on what the toolchain
  # supports so it degrades to a warning where the toolchain cannot do it instead of failing the
  # build. On MSVC the property also costs the target edit-and-continue debug info in Debug:
  # cpp_target injects /ZI only where whole-program optimization is off, since cl.exe rejects
  # /GL with /ZI.
  if(h_LTO)
    _targets_supports_lto(supported "${h_CONTEXT}")
    if(supported)
      set_target_properties(${h_TARGET} PROPERTIES INTERPROCEDURAL_OPTIMIZATION ON)
    endif()
  elseif(DEFINED h_LTO)
    set_property(TARGET ${h_TARGET} PROPERTY INTERPROCEDURAL_OPTIMIZATION OFF)
    # A property for one configuration comes before the one for all.
    foreach(config IN LISTS CMAKE_CONFIGURATION_TYPES CMAKE_BUILD_TYPE)
      string(TOUPPER "INTERPROCEDURAL_OPTIMIZATION_${config}" key)
      _targets_property(value TARGET ${h_TARGET} PROPERTY ${key})
      if(value)
        set_property(TARGET ${h_TARGET} PROPERTY ${key} OFF)
      endif()
    endforeach()
  endif()
endfunction()

# Report the way from one directory to another, with a slash at the end, or nothing if they are the
# same.
function(_targets_way out from to)
  file(RELATIVE_PATH way "${from}" "${to}")
  if(NOT way STREQUAL "" AND NOT way MATCHES "/$")
    string(APPEND way "/")
  endif()
  set(${out} "${way}" PARENT_SCOPE)
endfunction()

# Report the names that paths get in the files of a REPRODUCIBLE target: a list of <from>=<to>, each
# for the beginning of a path. The longest <from> that fits is the right one, and it comes first.
#
# A file of the source tree becomes ./src/part.cpp. Any other file gets the way to it from WORK,
# where the compiler runs, such as generated/part.h. A compiler cache makes paths relative in the
# same way, but only below a certain directory. All its names have to become the same ones, or the
# result would depend on the cache. GCC replaces the beginning of ./src/part.cpp once more for the
# line numbers, so only the first of these names may fit that.
function(_targets_path_names OUT_VAR WORK)
  set(names "./=")
  if(NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_BINARY_DIR)
    _targets_way(way "${WORK}" "${CMAKE_SOURCE_DIR}")
    list(APPEND names "${CMAKE_SOURCE_DIR}/=./" "${way}=./")
  endif()
  cmake_path(IS_PREFIX CMAKE_SOURCE_DIR "${WORK}" inside)

  # Go up from WORK to the directory of the cache, or only to the top of the build tree if that is
  # somewhere else.
  _targets_cache_base_dir(base)
  set(top "${CMAKE_BINARY_DIR}")
  cmake_path(IS_PREFIX base "${top}" covers)
  if(covers)
    set(top "${base}")
  endif()
  set(dir "${WORK}")
  set(previous "")
  while(NOT dir STREQUAL previous)
    _targets_way(way "${WORK}" "${dir}")
    cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${dir}" built)
    cmake_path(IS_PREFIX CMAKE_SOURCE_DIR "${dir}" source)
    if(source AND NOT built)
      _targets_way(below "${CMAKE_SOURCE_DIR}" "${dir}")
      list(APPEND names "${way}=./${below}")
    else()
      list(APPEND names "${dir}/=${way}")
      if(inside AND NOT built)
        list(APPEND names "${way}=${way}")  # Otherwise, the name of a directory below it would fit.
      endif()
    endif()
    if(dir STREQUAL top)
      break()
    endif()
    set(previous "${dir}")
    cmake_path(GET dir PARENT_PATH dir)
  endwhile()
  set(${OUT_VAR} "${names}" PARENT_SCOPE)
endfunction()

# Sort names for the beginning of paths by the length of what they replace, the longest first.
function(_targets_sort_names LIST_VAR)
  set(sorted "")
  foreach(name IN LISTS ${LIST_VAR})
    string(REPLACE "//=" "/=" name "${name}")  # The root of a drive ends with a slash.
    string(FIND "${name}" "=" length)
    math(EXPR length "10000 + ${length}")
    list(APPEND sorted "${length}${name}")
  endforeach()
  list(REMOVE_DUPLICATES sorted)
  list(SORT sorted ORDER DESCENDING)
  list(TRANSFORM sorted REPLACE "^[0-9][0-9][0-9][0-9][0-9]" "")
  set(${LIST_VAR} "${sorted}" PARENT_SCOPE)
endfunction()

# Report the name that the longest beginning in NAMES gives PATH, or PATH itself.
function(_targets_name_path out path names)
  _targets_sort_names(names)
  foreach(name IN LISTS names)
    string(FIND "${name}" "=" length)
    string(SUBSTRING "${name}" 0 ${length} from)
    string(FIND "${path}" "${from}" index)
    if(index EQUAL 0)
      math(EXPR start "${length} + 1")
      string(SUBSTRING "${name}" ${start} -1 to)
      string(SUBSTRING "${path}" ${length} -1 rest)
      set(path "${to}${rest}")
      break()
    endif()
  endforeach()
  set(${out} "${path}" PARENT_SCOPE)
endfunction()

# Add the build directory itself to a list of names, as a dot. That also fits a path that only
# begins like it, such as build_info.cpp beside build, so whatever is there needs a name as well.
# Another build directory does not, and would add an option whenever somebody makes one.
function(_targets_name_build_directory LIST_VAR)
  set(names "${${LIST_VAR}}")
  string(REGEX REPLACE "([][*?])" "[\\1]" pattern "${CMAKE_BINARY_DIR}")
  file(GLOB others LIST_DIRECTORIES TRUE "${pattern}?*")
  foreach(other IN LISTS others)
    if(NOT EXISTS "${other}/CMakeCache.txt")
      _targets_name_path(name "${other}" "${${LIST_VAR}}")
      list(APPEND names "${other}=${name}")
    endif()
  endforeach()
  set(${LIST_VAR} "${names}" "${CMAKE_BINARY_DIR}=." PARENT_SCOPE)
endfunction()

# Report the options that take the directories of this build out of what the compiler writes
# (REPRODUCIBLE), or nothing if it has no such options.
function(_targets_path_maps OUT_VAR)
  set(${OUT_VAR} "" PARENT_SCOPE)
  set(work "${CMAKE_BINARY_DIR}")
  if(CMAKE_GENERATOR MATCHES "Makefiles")
    set(work "${CMAKE_CURRENT_BINARY_DIR}")
  endif()
  _targets_path_names(names "${work}")

  if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
    # The first map that fits counts. clang-tidy takes an option with a slash for a file.
    #
    # cl writes its paths with backslashes. An entry of a list cannot end with one, so each option is
    # a quoted text, in which two of them stand for one.
    _targets_sort_names(names)
    list(TRANSFORM names PREPEND "SHELL:\"-pathmap:")
    list(TRANSFORM names APPEND "\"")
    list(TRANSFORM names REPLACE "/" "\\\\\\\\")
    set(${OUT_VAR} "${names}" PARENT_SCOPE)
  elseif(CMAKE_CXX_COMPILER_ID)
    include(CheckCXXCompilerFlag)
    check_cxx_compiler_flag(-ffile-prefix-map=/from=/to TARGETS_HAS_FILE_PREFIX_MAP)
    if(TARGETS_HAS_FILE_PREFIX_MAP)
      # The debug information names the directory where the compiler runs. The path that the system
      # gives for it has no symbolic links.
      if(work STREQUAL CMAKE_BINARY_DIR)
        _targets_name_build_directory(names)
      endif()
      if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        list(APPEND names "${CMAKE_SOURCE_DIR}=.")
      endif()
      get_filename_component(real "${CMAKE_BINARY_DIR}" REALPATH)
      if(NOT real STREQUAL CMAKE_BINARY_DIR)
        _targets_way(way "${work}" "${CMAKE_BINARY_DIR}")
        list(APPEND names "${real}/=${way}")
        if(work STREQUAL CMAKE_BINARY_DIR)
          list(APPEND names "${real}=.")
        endif()
      endif()
      _targets_sort_names(names)
      list(REVERSE names)  # The last map that fits counts.
      list(TRANSFORM names PREPEND "-ffile-prefix-map=")
      set(${OUT_VAR} "${names}" PARENT_SCOPE)
    endif()
  endif()
endfunction()

# Make the files that are built for TARGET depend on its inputs alone, and not on the time or the
# directory of the build (REPRODUCIBLE). TARGET names a compiled target of this package.
#
# Debug builds stay as they are. A debugger looks for sources at the paths in the program, and
# MSVC offers neither edit-and-continue nor incremental linking together with this.
function(_targets_make_reproducible TARGET)
  set(shipped "$<NOT:$<CONFIG:Debug>>")
  set(languages C,CXX,ASM,OBJC,OBJCXX)
  _targets_path_maps(maps)
  # The GNU assembler maps the directory of a file, without a slash at its end.
  set(assembler "-ffile-prefix-map=${CMAKE_SOURCE_DIR}=.")
  if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
    set(languages C,CXX)
    set(flags /experimental:deterministic)
  else()
    set(flags -Wdate-time)
    if(MSVC)
      list(APPEND flags /Brepro)
    endif()
    if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
      # Debuggers put this in front of the paths of sources. With CXX=clang++ alone, C is a matter
      # for GCC, which does not have the option.
      check_cxx_compiler_flag(-fdebug-compilation-dir=. TARGETS_HAS_DEBUG_COMPILATION_DIR)
      if(TARGETS_HAS_DEBUG_COMPILATION_DIR)
        set(gnu "")
        foreach(language C ASM OBJC OBJCXX)
          list(APPEND gnu "$<COMPILE_LANG_AND_ID:${language},GNU>")
        endforeach()
        list(JOIN gnu "," gnu)
        list(APPEND flags "$<$<NOT:$<OR:${gnu}>>:-fdebug-compilation-dir=.>")
      endif()
    elseif(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
      # With LTO, the linker writes the debug information.
      foreach(map IN LISTS maps)
        if(NOT map STREQUAL assembler)
          target_link_options(${TARGET} PRIVATE "$<${shipped}:${map}>")
        endif()
      endforeach()
    endif()
  endif()
  list(APPEND flags ${maps})
  foreach(flag IN LISTS flags)
    set(only ${languages})
    if(flag STREQUAL assembler)
      set(only ASM)
    endif()
    target_compile_options(${TARGET} PRIVATE
      "$<$<AND:${shipped},$<COMPILE_LANGUAGE:${only}>>:${flag}>")
  endforeach()
  if(MSVC)
    foreach(flag /Brepro /INCREMENTAL:NO)
      target_link_options(${TARGET} PRIVATE "$<${shipped}:${flag}>")
    endforeach()
    set_property(TARGET ${TARGET} APPEND PROPERTY STATIC_LIBRARY_OPTIONS "$<${shipped}:/Brepro>")
    # The linker counts how often it has updated a .pdb, and writes that into the program too.
    # With Ninja, CMake's own step for WINDOWS_EXPORT_ALL_SYMBOLS follows in the same directory,
    # and looks for the objects from the top of the build tree.
    get_target_property(type ${TARGET} TYPE)
    if(type MATCHES "^(EXECUTABLE|SHARED_LIBRARY|MODULE_LIBRARY)$")
      # The linker writes the path of the .pdb into the program. Not every generator can pass on
      # %_PDB%, which stands for its name alone.
      target_link_options(${TARGET} PRIVATE
        "$<${shipped}:/PDBALTPATH:$<TARGET_PDB_FILE_NAME:${TARGET}>>")
      add_custom_command(TARGET ${TARGET} PRE_LINK
        COMMAND "${CMAKE_COMMAND}" -E "$<IF:${shipped},rm,true>" -f "$<TARGET_PDB_FILE:${TARGET}>"
        WORKING_DIRECTORY "${CMAKE_BINARY_DIR}" VERBATIM)
    endif()
  endif()
  if(APPLE)
    # The debug information stays in the objects, and the linker writes where they are.
    include(CheckLinkerFlag)
    check_linker_flag(CXX "LINKER:-oso_prefix,/from/" TARGETS_HAS_OSO_PREFIX)
    if(TARGETS_HAS_OSO_PREFIX)
      target_link_options(${TARGET} PRIVATE
        "$<${shipped}:LINKER:-oso_prefix,${CMAKE_BINARY_DIR}/>")
    endif()
  endif()
  set_target_properties(${TARGET} PROPERTIES
    BUILD_RPATH_USE_ORIGIN ON
    UNITY_BUILD_RELOCATABLE ON)  # The files of UNITY_BUILD name the sources. Needs CMake 4.0.
  _targets_property(planned DIRECTORY PROPERTY _targets_reproducible_commands)
  if(NOT planned)
    set_property(DIRECTORY PROPERTY _targets_reproducible_commands TRUE)
    cmake_language(DEFER CALL _targets_reproducible_commands)
  endif()
endfunction()

# Leave times and user ids out of what the calling directory archives and links (REPRODUCIBLE).
# CMake keeps the commands in variables, and reads them when it generates, so this runs after
# everything in the directory. A tool that leaves them out by itself needs nothing.
function(_targets_reproducible_commands)
  set(steps ARCHIVE_CREATE ARCHIVE_APPEND ARCHIVE_FINISH)
  set(prefix "")
  set(modifier "")
  if(APPLE)
    if(NOT CMAKE_SHARED_LIBRARY_RPATH_ORIGIN_TOKEN)
      # CMake has none for macOS, and without it, BUILD_RPATH_USE_ORIGIN has no effect.
      set(CMAKE_SHARED_LIBRARY_RPATH_ORIGIN_TOKEN "@loader_path" PARENT_SCOPE)
    endif()
    # This is for the archiver, and for the linker, which writes the times of the objects.
    set(prefix "<CMAKE_COMMAND> -E env ZERO_AR_DATE=1 ")
    list(APPEND steps LINK_EXECUTABLE CREATE_SHARED_LIBRARY CREATE_SHARED_MODULE)
  elseif(CMAKE_AR AND NOT MSVC)
    _targets_property(help GLOBAL PROPERTY _targets_archiver_help)
    if("${help}" STREQUAL "")
      execute_process(COMMAND "${CMAKE_AR}" --help OUTPUT_VARIABLE help ERROR_QUIET)
      set_property(GLOBAL PROPERTY _targets_archiver_help "?${help}")
    endif()
    if(help MATCHES "zero for timestamps" AND NOT help MATCHES "zero for timestamps[^\n]*default")
      set(modifier D)
    endif()
  endif()
  if(prefix OR modifier)
    foreach(language C CXX)
      foreach(step IN LISTS steps)
        set(variable CMAKE_${language}_${step})
        set(command "${${variable}}")
        if(command AND NOT command MATCHES "ZERO_AR_DATE|<CMAKE_AR> q[a-z]*D|<CMAKE_RANLIB> -D")
          string(REGEX REPLACE "(<CMAKE_AR> q[a-z]*)" "\\1${modifier}" command "${command}")
          if(modifier)
            string(REPLACE "<CMAKE_RANLIB>" "<CMAKE_RANLIB> -D" command "${command}")
          endif()
          set(${variable} "${prefix}${command}" PARENT_SCOPE)
        endif()
      endforeach()
    endforeach()
  endif()
endfunction()

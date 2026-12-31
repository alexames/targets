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

# Report the language whose compiler stands for the toolchain: C++, or C in a project without C++.
function(_targets_main_language out)
  set(${out} CXX PARENT_SCOPE)
  if("${CMAKE_CXX_COMPILER_ID}" STREQUAL "" AND NOT "${CMAKE_C_COMPILER_ID}" STREQUAL "")
    set(${out} C PARENT_SCOPE)
  endif()
endfunction()

# Warn about variables of the shell that the compiler or the linker takes as further options. Neither
# the project nor the command line shows them. INCLUDE and LIB are not among them: every developer
# prompt of Visual Studio sets those. This runs once, at the end of the configuration.
function(_targets_warn_environment)
  _targets_main_language(language)
  if(MSVC)
    set(names CL _CL_ LINK _LINK_)
  elseif("${CMAKE_${language}_COMPILER_ID}" MATCHES "GNU|Clang")
    set(names CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH)
  else()
    return()
  endif()
  set(found "")
  foreach(name IN LISTS names)
    if(NOT "$ENV{${name}}" STREQUAL "")
      list(APPEND found "${name}")
    endif()
  endforeach()
  if(found)
    list(JOIN found ", " found)
    message(WARNING
      "Targets: the environment sets ${found}, which can change what the compiler and the linker do. "
      "A build in another shell can give another result. Unset it, and put what the project needs into "
      "its rules, for example with INCLUDES, COPTS or LINKOPTS.")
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
    _targets_main_language(language)
    check_ipo_supported(RESULT works OUTPUT details LANGUAGES ${language})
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

  # Assemblers have options of their own.
  _targets_main_language(language)
  set(gnu_like "$<${language}_COMPILER_ID:GNU,Clang,AppleClang>")
  set(msvc "$<AND:$<${language}_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>")
  set(gnu "$<AND:${gnu_like},$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>")
  set(clang_cl FALSE)
  if(MSVC AND CMAKE_${language}_COMPILER_ID STREQUAL "Clang")
    # It takes the options of cl. To it, -Wall means every warning that exists.
    set(clang_cl TRUE)
    set(msvc "$<COMPILE_LANGUAGE:C,CXX>")
    set(gnu 0)
  endif()

  # --- Warning level ---------------------------------------------------------------------
  # Flags are gated per-compiler with generator expressions so MSVC-only and GCC/Clang-only
  # forms never leak to the wrong toolchain. "default" (and an omitted WARNINGS) inject
  # nothing, preserving the compiler/CMake default.
  if(h_WARNINGS STREQUAL "strict")
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/W4>"
      "$<${gnu}:-Wall>"
      "$<${gnu}:-Wextra>"
      "$<${gnu}:-Wpedantic>")
  elseif(h_WARNINGS STREQUAL "off")
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/W0>"
      "$<${gnu}:-w>")
  endif()

  # --- Warnings as errors ----------------------------------------------------------------
  if(h_WERROR)
    target_compile_options(${h_TARGET} PRIVATE
      "$<${msvc}:/WX>"
      "$<${gnu}:-Werror>")
  elseif(DEFINED h_WERROR)
    set_property(TARGET ${h_TARGET} PROPERTY COMPILE_WARNING_AS_ERROR OFF)
  endif()

  # --- Sanitizers ------------------------------------------------------------------------
  # GCC/Clang accept a comma-separated sanitizer list and require the SAME flag at COMPILE
  # and LINK time (the flag both instruments code and pulls in the runtime). MSVC provides
  # only AddressSanitizer, as a compile option (its linker links the runtime automatically);
  # every other sanitizer is skipped there with a warning.
  if(h_SANITIZERS AND clang_cl)
    _targets_property(reported GLOBAL PROPERTY _targets_reported_sanitizers)
    if(NOT reported)
      set_property(GLOBAL PROPERTY _targets_reported_sanitizers clang-cl)
      message(WARNING
        "${h_CONTEXT} has SANITIZERS. With clang-cl, CMake does not link what they need, so they are "
        "left out, also for every other target.")
    endif()
  elseif(h_SANITIZERS)
    string(REPLACE ";" "," _san_csv "${h_SANITIZERS}")
    target_compile_options(${h_TARGET} PRIVATE
      "$<${gnu}:-fsanitize=${_san_csv}>"
      "$<${gnu}:-fno-omit-frame-pointer>")
    # What links a library needs the runtime as well. CMake does not link a static library, so
    # the program that uses it is the only one to bring that.
    set(scope PUBLIC)
    get_target_property(type ${h_TARGET} TYPE)
    if(type STREQUAL "EXECUTABLE")
      set(scope PRIVATE)
    endif()
    target_link_options(${h_TARGET} ${scope}
      "$<${gnu_like}:-fsanitize=${_san_csv}>")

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
    # non-Debug configurations (see above). The compiler is known at configure time, so these
    # diagnostics fire only for an actual MSVC build.
    if(CMAKE_${language}_COMPILER_ID MATCHES "MSVC")
      _targets_property(reported GLOBAL PROPERTY _targets_reported_sanitizers)
      set_property(GLOBAL APPEND PROPERTY _targets_reported_sanitizers ${h_SANITIZERS})
      set(_unsupported ${h_SANITIZERS})
      list(REMOVE_ITEM _unsupported address ${reported})
      if(_unsupported)
        string(REPLACE ";" ", " _unsupported "${_unsupported}")
        message(WARNING
          "${h_CONTEXT} requested sanitizer(s) MSVC does not support: "
          "${_unsupported}. MSVC only provides AddressSanitizer (/fsanitize=address); the "
          "unsupported sanitizer(s) are skipped, also for every other target.")
      endif()
      if("address" IN_LIST h_SANITIZERS AND NOT "address" IN_LIST reported)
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

# Report the options that take the directories of this build out of what the compiler writes
# (REPRODUCIBLE). COMPILER is its CMAKE_<LANG>_COMPILER_ID, and WORK the directory where it runs. The paths
# in ODD need names of their own.
function(_targets_path_maps OUT_VAR COMPILER WORK ODD)
  _targets_path_names(known "${WORK}")
  set(names "${known}")
  if(NOT "${COMPILER}" STREQUAL "MSVC")
    # The debug information names the directory where the compiler runs. The path that the system
    # gives for it has no symbolic links.
    if("${WORK}" STREQUAL CMAKE_BINARY_DIR)
      list(APPEND names "${CMAKE_BINARY_DIR}=.")
    endif()
    if("${COMPILER}" STREQUAL "GNU")
      list(APPEND names "${CMAKE_SOURCE_DIR}=.")
    endif()
    # GCC also does this with a header of a SYSTEM directory if it makes the path shorter.
    get_filename_component(real "${CMAKE_SOURCE_DIR}" REALPATH)
    if(NOT real STREQUAL CMAKE_SOURCE_DIR)
      list(APPEND names "${real}/=./")
    endif()
    get_filename_component(real "${CMAKE_BINARY_DIR}" REALPATH)
    if(NOT real STREQUAL CMAKE_BINARY_DIR)
      _targets_way(way "${WORK}" "${CMAKE_BINARY_DIR}")
      list(APPEND names "${real}/=${way}")
      if("${WORK}" STREQUAL CMAKE_BINARY_DIR)
        list(APPEND names "${real}=.")
      endif()
    endif()
  endif()
  foreach(path IN LISTS ODD)
    cmake_path(NORMAL_PATH path OUTPUT_VARIABLE plain)
    _targets_name_path(name "${plain}" "${known}")
    string(FIND ";${names}" ";${path}=" index)
    if(index EQUAL -1 AND NOT name STREQUAL plain)
      list(APPEND names "${path}=${name}")
      if(CMAKE_GENERATOR MATCHES "Ninja" AND CMAKE_VERSION VERSION_LESS 3.21)
        # In a build directory below the sources, these versions name the way to an include directory.
        _targets_way(way "${WORK}" "${CMAKE_SOURCE_DIR}")
        string(REPLACE "${CMAKE_SOURCE_DIR}/" "${way}" path "${path}")
        list(APPEND names "${path}=${name}")
      endif()
    endif()
  endforeach()

  _targets_sort_names(names)
  if("${COMPILER}" STREQUAL "MSVC")
    # The first map that fits counts. clang-tidy takes an option with a slash for a file.
    #
    # cl writes its paths with backslashes. An entry of a list cannot end with one, so each option is
    # a quoted text, in which two of them stand for one.
    list(TRANSFORM names PREPEND "SHELL:\"-pathmap:")
    list(TRANSFORM names APPEND "\"")
    list(TRANSFORM names REPLACE "/" "\\\\\\\\")
  else()
    list(REVERSE names)  # The last map that fits counts.
    if(MSVC)
      # clang-cl passes these two on. Together, they are the option below, which ccache refuses there.
      list(TRANSFORM names REPLACE "(.+)"
        "SHELL:-Xclang \"-fmacro-prefix-map=\\1\" -Xclang \"-fdebug-prefix-map=\\1\"")
    else()
      list(TRANSFORM names PREPEND "-ffile-prefix-map=")
    endif()
  endif()
  set(${OUT_VAR} "${names}" PARENT_SCOPE)
endfunction()

# Report the beginnings of paths that need a name of their own in the options of a REPRODUCIBLE
# target.
#
# - The name of the build directory also fits what only begins like it, such as build_info.h beside
#   build. Only code counts there, not the build.log or build.zip that somebody leaves.
# - A compiler writes an include directory such as /checkout/src/../vendor with the dots, and a
#   compiler cache without them.
function(_targets_odd_paths OUT_VAR)
  string(REGEX REPLACE "([][+.*()^$?|\\\\])" "\\\\\\1" binary "${CMAKE_BINARY_DIR}")
  string(REGEX REPLACE "([][*?])" "[\\1]" pattern "${CMAKE_BINARY_DIR}")
  file(GLOB beside "${pattern}?*.h" "${pattern}?*.h[hpx]*" "${pattern}?*.i[np][clp]")
  _targets_property(dirs GLOBAL PROPERTY _targets_imported_roots)
  _targets_all_targets(items)
  foreach(item IN LISTS items)
    foreach(key SOURCES INTERFACE_SOURCES)
      _targets_property(files TARGET "${item}" PROPERTY ${key})
      list(APPEND beside ${files})
    endforeach()
    foreach(key INCLUDE_DIRECTORIES INTERFACE_INCLUDE_DIRECTORIES
        INTERFACE_SYSTEM_INCLUDE_DIRECTORIES)
      _targets_property(roots TARGET "${item}" PROPERTY ${key})
      list(APPEND dirs ${roots})
    endforeach()
  endforeach()
  list(APPEND beside ${dirs})
  list(FILTER beside INCLUDE REGEX "(^|:|,)${binary}[^/<>]")
  list(FILTER dirs INCLUDE REGEX "/[.][.]?(/|,|>|$)")

  set(odd "")
  foreach(entry IN LISTS beside dirs)
    _targets_expression_paths(paths "${entry}")
    foreach(path IN LISTS paths)
      if(path MATCHES "^(${binary}[^/]+)")
        list(APPEND odd "${CMAKE_MATCH_1}")
      endif()
      if(path MATCHES "/[.][.]?(/|$)")
        list(APPEND odd "${path}/")
      endif()
    endforeach()
  endforeach()
  list(REMOVE_DUPLICATES odd)
  set(${OUT_VAR} "${odd}" PARENT_SCOPE)
endfunction()

# Finish the targets that are REPRODUCIBLE. This runs at the end, because the names of files depend on
# the include directories of all libraries, and a target can get more properties after its rule.
function(_targets_finish_reproducible)
  set(shipped "$<NOT:$<CONFIG:Debug>>")
  set(languages C,CXX,ASM,OBJC,OBJCXX)
  _targets_property(items GLOBAL PROPERTY _targets_reproducible_items)
  _targets_property(compiler GLOBAL PROPERTY _targets_mapping_compiler)
  if(compiler)
    _targets_odd_paths(odd)
  endif()
  if(compiler STREQUAL "MSVC")
    set(languages C,CXX)
  endif()
  set(work "")
  foreach(item IN LISTS items)
    set(place "${CMAKE_BINARY_DIR}")
    if(CMAKE_GENERATOR MATCHES "Makefiles")
      _targets_property(place TARGET "${item}" PROPERTY BINARY_DIR)
    endif()
    if(compiler AND NOT place STREQUAL work)
      set(work "${place}")
      _targets_path_maps(maps "${compiler}" "${work}" "${odd}")
      set(compile "")
      set(link "")
      foreach(map IN LISTS maps)
        if(map STREQUAL "-ffile-prefix-map=${CMAKE_SOURCE_DIR}=."
           AND NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_BINARY_DIR)
          # The GNU assembler maps the directory of a file, without a slash at its end.
          list(APPEND compile "$<$<AND:${shipped},$<COMPILE_LANGUAGE:ASM>>:${map}>")
        else()
          list(APPEND compile "$<$<AND:${shipped},$<COMPILE_LANGUAGE:${languages}>>:${map}>")
          list(APPEND link "$<${shipped}:${map}>")
        endif()
      endforeach()
    endif()
    # A map that the project has itself comes before these.
    if(compiler STREQUAL "MSVC")
      target_compile_options("${item}" PRIVATE ${compile})
    elseif(compiler)
      target_compile_options("${item}" BEFORE PRIVATE ${compile})
      if(compiler STREQUAL "GNU")
        # With LTO, the linker writes the debug information.
        target_link_options("${item}" BEFORE PRIVATE ${link})
      endif()
    endif()

    # CMake looks for the way to a shared library from the folder of a bundle, and not from the one
    # inside where the program is.
    foreach(key MACOSX_BUNDLE BUNDLE FRAMEWORK)
      _targets_property(bundle TARGET "${item}" PROPERTY ${key})
      if(APPLE AND bundle)
        set_property(TARGET "${item}" PROPERTY BUILD_RPATH_USE_ORIGIN OFF)
      endif()
    endforeach()
  endforeach()
endfunction()

# Make the files that are built for TARGET depend on its inputs alone, and not on the time or the
# directory of the build (REPRODUCIBLE). TARGET names a compiled target of this package.
#
# Debug builds stay as they are. A debugger looks for sources at the paths in the program, and
# MSVC offers neither edit-and-continue nor incremental linking together with this.
function(_targets_make_reproducible TARGET)
  set(shipped "$<NOT:$<CONFIG:Debug>>")
  set(languages C,CXX,ASM,OBJC,OBJCXX)
  set(maps_names FALSE)
  _targets_main_language(main)
  set(compiler "${CMAKE_${main}_COMPILER_ID}")
  if(compiler STREQUAL "MSVC")
    set(maps_names TRUE)
    set(languages C,CXX)
    set(flags /experimental:deterministic)
  else()
    include(CheckCompilerFlag)
    set(flags -Wdate-time)
    if(MSVC)
      set(maps_names TRUE)
      list(APPEND flags /Brepro)
      # Otherwise, the debug information has the options, with all their paths.
      check_compiler_flag(${main} -gno-codeview-command-line TARGETS_HAS_NO_CODEVIEW_COMMAND_LINE)
      if(TARGETS_HAS_NO_CODEVIEW_COMMAND_LINE)
        list(APPEND flags -gno-codeview-command-line)
      endif()
    elseif(compiler)
      check_compiler_flag(${main} -ffile-prefix-map=/from=/to TARGETS_HAS_FILE_PREFIX_MAP)
      set(maps_names ${TARGETS_HAS_FILE_PREFIX_MAP})
    endif()
    if(compiler MATCHES "Clang")
      # Debuggers put this in front of the paths of sources. With CXX=clang++ alone, C is a matter
      # for GCC, which does not have the option.
      check_compiler_flag(${main} -fdebug-compilation-dir=. TARGETS_HAS_DEBUG_COMPILATION_DIR)
      if(TARGETS_HAS_DEBUG_COMPILATION_DIR)
        set(gnu "")
        foreach(language C ASM OBJC OBJCXX)
          list(APPEND gnu "$<COMPILE_LANG_AND_ID:${language},GNU>")
        endforeach()
        list(JOIN gnu "," gnu)
        list(APPEND flags "$<$<NOT:$<OR:${gnu}>>:-fdebug-compilation-dir=.>")
      endif()
    endif()
  endif()
  foreach(flag IN LISTS flags)
    target_compile_options(${TARGET} PRIVATE
      "$<$<AND:${shipped},$<COMPILE_LANGUAGE:${languages}>>:${flag}>")
  endforeach()
  set_property(GLOBAL APPEND PROPERTY _targets_reproducible_items "${TARGET}")
  if(maps_names)
    set_property(GLOBAL PROPERTY _targets_mapping_compiler "${compiler}")
  endif()
  if(MSVC)
    foreach(flag /Brepro /INCREMENTAL:NO)
      target_link_options(${TARGET} PRIVATE "$<${shipped}:${flag}>")
    endforeach()
    # The linker of LLVM numbers a program after its .pdb, and makes the paths in there absolute.
    set(uses_lld 1)
    if(NOT CMAKE_LINKER MATCHES "lld-link")
      set(uses_lld "$<STREQUAL:$<TARGET_PROPERTY:LINKER_TYPE>,LLD>")
    endif()
    target_link_options(${TARGET} PRIVATE "$<$<AND:${shipped},${uses_lld}>:/pdbsourcepath:.>")
    if(NOT CMAKE_AR MATCHES "llvm-lib")  # That one never writes the time.
      set_property(TARGET ${TARGET} APPEND PROPERTY STATIC_LIBRARY_OPTIONS "$<${shipped}:/Brepro>")
    endif()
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
    check_linker_flag(${main} "LINKER:-oso_prefix,/from/" TARGETS_HAS_OSO_PREFIX)
    if(TARGETS_HAS_OSO_PREFIX)
      get_filename_component(real "${CMAKE_BINARY_DIR}" REALPATH)  # The linker asks the system.
      target_link_options(${TARGET} PRIVATE "$<${shipped}:LINKER:-oso_prefix,${real}/>")
    endif()
  endif()
  set_target_properties(${TARGET} PROPERTIES
    BUILD_RPATH_USE_ORIGIN ON
    UNITY_BUILD_RELOCATABLE ON)  # The files of UNITY_BUILD name the sources. Needs CMake 4.0.
  _targets_separate_cache_entries(${TARGET})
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
  elseif(MSVC AND CMAKE_GENERATOR MATCHES "Makefiles")
    # There, the flags for a library come after its options. With /debug beside it, this one says
    # nothing that the linker would not do anyway.
    foreach(kind SHARED MODULE)
      foreach(config IN LISTS CMAKE_BUILD_TYPE)
        string(TOUPPER "CMAKE_${kind}_LINKER_FLAGS_${config}" variable)
        if("${${variable}}" MATCHES "[/-][Dd][Ee][Bb][Uu][Gg]" AND NOT config STREQUAL "Debug")
          string(REGEX REPLACE "(^| )[/-]INCREMENTAL( |$)" "\\2" flags "${${variable}}")
          set(${variable} "${flags}" PARENT_SCOPE)
        endif()
      endforeach()
    endforeach()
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
    foreach(language C CXX OBJC OBJCXX)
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

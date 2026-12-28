# Opt-in, per-target toolchain hygiene knobs for cpp_target: warning level,
# warnings-as-errors, sanitizers, and link-time optimization.
#
# Everything here is OFF by default. A target gets these flags only when it explicitly opts
# in via cpp_target's WARNINGS / WERROR / SANITIZERS / LTO keywords, so no existing target
# changes behavior. Every flag is compiler-aware -- translated per MSVC / GCC / Clang via
# CXX_COMPILER_ID generator expressions -- and no-ops (or warns) where a toolchain cannot
# honor it.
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

# Apply the opt-in hygiene knobs to a single target. Arguments are passed by keyword:
#   TARGET     <name>                 the target to configure (required)
#   CONTEXT    <text>                 how messages name the rule and the target (required)
#   WARNINGS   <off|default|strict>   warning level (empty/absent -> inject nothing)
#   WERROR                            treat warnings as errors
#   SANITIZERS <name>...              e.g. address undefined thread
#   LTO                               enable interprocedural optimization when supported
#
# The caller validates WARNINGS; an unsupported sanitizer and an unsupported LTO toolchain
# each produce a WARNING and are skipped, so no knob turns an opt-in into a failed configure.
function(_targets_apply_toolchain_hygiene)
  set(options WERROR LTO)
  set(one_value_args TARGET CONTEXT WARNINGS)
  set(multi_value_args SANITIZERS)
  cmake_parse_arguments(PARSE_ARGV 0 h "${options}" "${one_value_args}" "${multi_value_args}")

  # --- Warning level ---------------------------------------------------------------------
  # Flags are gated per-compiler with generator expressions so MSVC-only and GCC/Clang-only
  # forms never leak to the wrong toolchain. "default" (and an omitted WARNINGS) inject
  # nothing, preserving the compiler/CMake default.
  if(h_WARNINGS STREQUAL "strict")
    target_compile_options(${h_TARGET} PRIVATE
      "$<$<CXX_COMPILER_ID:MSVC>:/W4>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wextra>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wpedantic>")
  elseif(h_WARNINGS STREQUAL "off")
    target_compile_options(${h_TARGET} PRIVATE
      "$<$<CXX_COMPILER_ID:MSVC>:/W0>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-w>")
  endif()

  # --- Warnings as errors ----------------------------------------------------------------
  if(h_WERROR)
    target_compile_options(${h_TARGET} PRIVATE
      "$<$<CXX_COMPILER_ID:MSVC>:/WX>"
      "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Werror>")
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
    target_link_options(${h_TARGET} PRIVATE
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
        "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<NOT:$<CONFIG:Debug>>>:/fsanitize=address>")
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
  # Use CMake's INTERPROCEDURAL_OPTIMIZATION target property, gated on check_ipo_supported()
  # so it degrades to a warning where the toolchain cannot do it instead of failing the
  # build. On MSVC the property also costs the target edit-and-continue debug info in Debug:
  # cpp_target injects /ZI only where whole-program optimization is off, since cl.exe rejects
  # /GL with /ZI.
  if(h_LTO)
    include(CheckIPOSupported)
    check_ipo_supported(RESULT _ipo_ok OUTPUT _ipo_err LANGUAGES CXX)
    if(_ipo_ok)
      set_target_properties(${h_TARGET} PROPERTIES INTERPROCEDURAL_OPTIMIZATION ON)
    else()
      message(WARNING
        "${h_CONTEXT} requested LTO but interprocedural optimization is not "
        "supported by this toolchain; skipping. Details: ${_ipo_err}")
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
  if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
    # The build tree may be inside the source tree. Here the first map that matches counts, and
    # the last one with the other compilers. The object names itself with backslashes.
    file(TO_NATIVE_PATH "${CMAKE_BINARY_DIR}" build)
    file(TO_NATIVE_PATH "${CMAKE_SOURCE_DIR}" source)
    set(flags /experimental:deterministic "/pathmap:${build}=.\\_build" "/pathmap:${source}=.")
  else()
    include(CheckCXXCompilerFlag)
    check_cxx_compiler_flag(-ffile-prefix-map=/from=/to TARGETS_HAS_FILE_PREFIX_MAP)
    set(flags -Wdate-time)
    if(TARGETS_HAS_FILE_PREFIX_MAP)
      if(CMAKE_VERSION VERSION_LESS 3.21)
        # With Ninja, the paths of sources around the build tree used to be relative.
        file(RELATIVE_PATH up "${CMAKE_BINARY_DIR}" "${CMAKE_SOURCE_DIR}")
        if(up MATCHES "^[./]+$")
          list(APPEND flags "-ffile-prefix-map=${up}=./")
        endif()
      endif()
      list(APPEND flags
        "-ffile-prefix-map=${CMAKE_SOURCE_DIR}=." "-ffile-prefix-map=${CMAKE_BINARY_DIR}=./_build")
    endif()
    if(MSVC)
      list(APPEND flags /Brepro)
    endif()
  endif()
  foreach(flag IN LISTS flags)
    target_compile_options(${TARGET} PRIVATE
      "$<$<AND:${shipped},$<COMPILE_LANGUAGE:C,CXX>>:${flag}>")
  endforeach()
  if(MSVC)
    # The linker writes the path of the .pdb into the program. %_PDB% is its name alone.
    foreach(flag /Brepro /INCREMENTAL:NO "/PDBALTPATH:%_PDB%")
      target_link_options(${TARGET} PRIVATE "$<${shipped}:${flag}>")
    endforeach()
    set_property(TARGET ${TARGET} APPEND PROPERTY STATIC_LIBRARY_OPTIONS "$<${shipped}:/Brepro>")
    # The linker counts how often it has updated a .pdb, and writes that into the program too.
    get_target_property(type ${TARGET} TYPE)
    if(type MATCHES "^(EXECUTABLE|SHARED_LIBRARY|MODULE_LIBRARY)$")
      add_custom_command(TARGET ${TARGET} PRE_LINK
        COMMAND "${CMAKE_COMMAND}" -E "$<IF:${shipped},rm,true>" -f "$<TARGET_PDB_FILE:${TARGET}>"
        VERBATIM)
    endif()
  endif()
  set_property(TARGET ${TARGET} PROPERTY BUILD_RPATH_USE_ORIGIN ON)
endfunction()

# Leave times and user ids out of static libraries (REPRODUCIBLE). CMake keeps the commands that
# create one in variables. This changes them in the caller's scope where the archiver does not
# leave these fields out by itself, and returns the names of the variables in OUT_VAR.
function(_targets_reproducible_archives OUT_VAR)
  set(changed "")
  set(prefix "")
  set(modifier "")
  if(APPLE)
    set(prefix "<CMAKE_COMMAND> -E env ZERO_AR_DATE=1 ")
  elseif(CMAKE_AR AND NOT MSVC)
    execute_process(COMMAND "${CMAKE_AR}" --help OUTPUT_VARIABLE help ERROR_QUIET)
    if(help MATCHES "zero for timestamps" AND NOT help MATCHES "zero for timestamps[^\n]*default")
      set(modifier D)
    endif()
  endif()
  if(prefix OR modifier)
    foreach(language C CXX)
      foreach(step CREATE APPEND FINISH)
        set(variable CMAKE_${language}_ARCHIVE_${step})
        set(rule "${${variable}}")
        if(rule AND NOT rule MATCHES "ZERO_AR_DATE|<CMAKE_AR> q[a-z]*D|<CMAKE_RANLIB> -D")
          string(REGEX REPLACE "(<CMAKE_AR> q[a-z]*)" "\\1${modifier}" rule "${rule}")
          if(modifier)
            string(REPLACE "<CMAKE_RANLIB>" "<CMAKE_RANLIB> -D" rule "${rule}")
          endif()
          set(${variable} "${prefix}${rule}" PARENT_SCOPE)
          list(APPEND changed ${variable})
        endif()
      endforeach()
    endforeach()
  endif()
  set(${OUT_VAR} "${changed}" PARENT_SCOPE)
endfunction()

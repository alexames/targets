# The engine behind cpp_library(), cpp_binary() and cpp_test(): one function that turns a
# declarative target description into an ordinary CMake target, together with the
# argument-parsing helpers every rule in this package shares.

include_guard(GLOBAL)

# The IDE generators ignore a target's FOLDER property unless this is on, so it is turned on
# for the whole build as soon as this module is included.
set_property(GLOBAL PROPERTY USE_FOLDERS ON)

# Whether cpp_target injects MSVC edit-and-continue debug info (/ZI) into Debug builds. /ZI is a
# developer convenience that only applies to x86/x64 and must never reach Release, where it
# de-optimizes the build. It is gated to Debug via a generator expression and skipped entirely
# on ARM/ARM64. Set this to OFF to suppress /ZI in every configuration. Two situations take the
# decision out of this option's hands: a configured compiler launcher, where Debug gets the
# debug format a compile cache can serve, and a target compiled with whole-program optimization,
# which /ZI cannot coexist with.
option(TARGETS_MSVC_EDIT_AND_CONTINUE
  "Inject MSVC /ZI (edit-and-continue debug info) into Debug builds on x86/x64" ON)

# Whether cpp_target copies the runtime DLLs of an executable's shared-library dependencies next
# to the executable after it is built. On Windows a produced DLL must sit beside the consuming
# .exe (or be on PATH) or the process cannot start, which makes running/debugging a
# SHARED-linked executable from the build tree fail out of the box. This uses
# $<TARGET_RUNTIME_DLLS> (CMake >= 3.21) and is a no-op on platforms without DLLs (Linux/macOS
# rely on RPATH instead) and when an executable has no shared dependencies. Set this to OFF to
# suppress the staging step entirely.
option(TARGETS_STAGE_RUNTIME_DLLS
  "Copy dependency runtime DLLs next to each executable after build (Windows)" ON)

# Whether module-import scanning is left to CMake. Targets provides no way to declare a
# module interface unit, so the per-translation-unit scan that CMP0155 turns on for C++20 and
# later can never find one, and no compile cache can serve its cost; cpp_target therefore sets
# CXX_SCAN_FOR_MODULES OFF. Set this to ON to restore CMake's default project-wide.
option(TARGETS_SCAN_FOR_MODULES
  "Leave module-import scanning to CMake's default instead of disabling it per target" OFF)

# Whether every call that spells its file lists the deprecated way is reported, rather than
# only the first of a configure. A project with hundreds of targets buries every other
# message under the per-call form, so the first call alone is reported by default; the
# per-call form is what names the CMakeLists lines left to migrate. CMake's own
# -Wno-deprecated silences the report and -Werror=deprecated promotes it to a configure
# error whichever way this option is set.
option(TARGETS_WARN_ALL_LEGACY_SOURCES
  "Report every use of the deprecated bare SOURCES / HEADERS spelling, not just the first" OFF)

get_filename_component(_TARGETS_MODULE_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
get_filename_component(_TARGETS_ROOT_DIR "${_TARGETS_MODULE_DIR}" PATH)
include("${_TARGETS_ROOT_DIR}/dependencies/import_dependencies.cmake")
include("${_TARGETS_MODULE_DIR}/platform_parser.cmake")
include("${_TARGETS_MODULE_DIR}/project.cmake")
include("${_TARGETS_MODULE_DIR}/inputs.cmake")
include("${_TARGETS_MODULE_DIR}/resources.cmake")
include("${_TARGETS_MODULE_DIR}/rules.cmake")
include("${_TARGETS_MODULE_DIR}/install_export.cmake")
include("${_TARGETS_MODULE_DIR}/toolchain_hygiene.cmake")

# Reject arguments that cmake_parse_arguments could not assign to a known keyword.
#
# RULE names the calling rule for diagnostics. UNPARSED is the rule's
# <prefix>_UNPARSED_ARGUMENTS, MISSING is its <prefix>_KEYWORDS_MISSING_VALUES, and
# ARGN carries the rule's full set of valid keywords (printed as a hint). Values are
# passed positionally rather than under keywords so a stray token cannot collide with
# this helper's own argument names. An unrecognized argument is a hard error, because a
# misspelled keyword takes its values down with it: `SOURCE main.cpp` reaches here as two
# unassigned tokens and would otherwise leave the target with no sources at all. A keyword
# given no values is only a warning.
function(_targets_check_args RULE UNPARSED MISSING)
  if(NOT "${UNPARSED}" STREQUAL "")
    string(REPLACE ";" ", " _unparsed "${UNPARSED}")
    set(_hint "")
    if(NOT "${ARGN}" STREQUAL "")
      string(REPLACE ";" ", " _valid_keywords "${ARGN}")
      set(_hint " Valid keywords are: ${_valid_keywords}.")
    endif()
    message(FATAL_ERROR
      "${RULE}: unrecognized argument(s): ${_unparsed}. This is usually a "
      "misspelled keyword or a value missing its PUBLIC/PRIVATE keyword.${_hint}")
  endif()
  if(NOT "${MISSING}" STREQUAL "")
    string(REPLACE ";" ", " _missing "${MISSING}")
    message(WARNING "${RULE}: keyword(s) given with no values: ${_missing}.")
  endif()
endfunction()

# Split a visibility-taking argument's values into PUBLIC_<VAR_NAME> and
# PRIVATE_<VAR_NAME> (set in the caller's scope). RULE names the calling rule for
# diagnostics, VAR_NAME the argument, and the entries to split are the trailing arguments.
# Every value must appear under a PUBLIC or PRIVATE keyword: entries placed before the
# first access keyword would otherwise be dropped silently, so they are rejected with a
# hard error. This is the grammar a library takes, where both visibilities are meaningful.
function(_targets_parse_access_groups RULE VAR_NAME)
  set(options)
  set(one_value_args)
  set(multi_value_args PUBLIC PRIVATE)
  cmake_parse_arguments(
    PARSE_ARGV 2
    ACCESS_SPECIFIER
    "${options}"
    "${one_value_args}"
    "${multi_value_args}")
  if(NOT "${ACCESS_SPECIFIER_UNPARSED_ARGUMENTS}" STREQUAL "")
    message(FATAL_ERROR
      "${RULE}: ${VAR_NAME} values must be grouped under PUBLIC or PRIVATE. These "
      "entries precede the first access keyword and would be dropped: "
      "${ACCESS_SPECIFIER_UNPARSED_ARGUMENTS}.")
  endif()
  set(PUBLIC_${VAR_NAME} ${ACCESS_SPECIFIER_PUBLIC} PARENT_SCOPE)
  set(PRIVATE_${VAR_NAME} ${ACCESS_SPECIFIER_PRIVATE} PARENT_SCOPE)
endfunction()

# Split a leaf target's visibility-taking argument into PRIVATE_<VAR_NAME>, leaving
# PUBLIC_<VAR_NAME> empty (both set in the caller's scope). RULE names the calling rule for
# diagnostics, VAR_NAME the argument, and the entries to split are the trailing arguments.
#
# Nothing links an executable, so it has no consumer for a public entry to reach and every
# entry is private. The keyword is therefore implied and a bare list is the ordinary
# spelling; PUBLIC is rejected, because on a leaf target it can only name an interface that
# nothing can use.
#
# A leading PRIVATE stays legal, so one grammar reads on both a library and a leaf target. A
# list that opens bare and names PRIVATE later is rejected: the entries ahead of the keyword
# have no reading that keeps them, as in the grouped grammar.
function(_targets_parse_implied_private RULE VAR_NAME)
  set(entries ${ARGN})

  if("PUBLIC" IN_LIST entries)
    set(base_dir_note "")
    if(VAR_NAME STREQUAL "SOURCES")
      string(APPEND base_dir_note
        " Every file of a leaf target then resolves against SOURCE_DIR, and HEADER_DIR"
        " stays on its include path.")
    endif()
    message(FATAL_ERROR
      "${RULE}: ${VAR_NAME} groups entries under PUBLIC on an executable. Nothing links a "
      "cpp_binary or cpp_test, so a public entry reaches no consumer. Every entry on those "
      "rules is private and the keyword is implied: write the whole list bare, or put "
      "PRIVATE ahead of all of it.${base_dir_note}")
  endif()

  list(LENGTH entries entry_count)
  if(entry_count EQUAL 0)
    set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
    set(PRIVATE_${VAR_NAME} "" PARENT_SCOPE)
    return()
  endif()

  list(GET entries 0 first_entry)
  if(first_entry STREQUAL "PRIVATE")
    _targets_parse_access_groups("${RULE}" ${VAR_NAME} ${entries})
    set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
    set(PRIVATE_${VAR_NAME} "${PRIVATE_${VAR_NAME}}" PARENT_SCOPE)
    return()
  endif()

  if("PRIVATE" IN_LIST entries)
    message(FATAL_ERROR
      "${RULE}: ${VAR_NAME} opens with the bare entry '${first_entry}' and names PRIVATE "
      "later, so the entries ahead of that keyword would be dropped. Every entry on an "
      "executable is private: write the whole list bare, or put PRIVATE ahead of all of it.")
  endif()

  set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
  set(PRIVATE_${VAR_NAME} "${entries}" PARENT_SCOPE)
endfunction()

# Split a visibility-taking argument under the grammar TYPE calls for, into PUBLIC_<VAR_NAME>
# and PRIVATE_<VAR_NAME> (set in the caller's scope). RULE names the calling rule for
# diagnostics, TYPE is LIBRARY or EXECUTABLE, VAR_NAME the argument, and the entries to split
# are the trailing arguments.
#
# A library requires every entry under a PUBLIC or PRIVATE keyword. An executable takes a
# bare list, all of it private, and rejects PUBLIC.
function(_targets_parse_access_specifier RULE TYPE VAR_NAME)
  if(TYPE STREQUAL "EXECUTABLE")
    _targets_parse_implied_private("${RULE}" ${VAR_NAME} ${ARGN})
  else()
    _targets_parse_access_groups("${RULE}" ${VAR_NAME} ${ARGN})
  endif()
  set(PUBLIC_${VAR_NAME} "${PUBLIC_${VAR_NAME}}" PARENT_SCOPE)
  set(PRIVATE_${VAR_NAME} "${PRIVATE_${VAR_NAME}}" PARENT_SCOPE)
endfunction()

# Split a file-list argument into PUBLIC_<VAR_NAME>, PRIVATE_<VAR_NAME> and
# <VAR_NAME>_SPELLING (set in the caller's scope). RULE names the calling rule for
# diagnostics, TYPE is LIBRARY or EXECUTABLE, VAR_NAME the argument, and the entries to
# split are the trailing arguments. <VAR_NAME>_SPELLING reads "grouped", "legacy", "leaf" or
# "none", so the caller can report the deprecated spellings.
#
# On an executable the whole list is private, however it is spelled, and the spelling reads
# "leaf": a bare list is the ordinary form there rather than the deprecated one, so it is not
# reported.
#
# On a library the first entry alone decides. Opening with PUBLIC or PRIVATE selects the
# grouped spelling; any other opening entry is the deprecated bare list, every entry of which
# is private.
#
# A library list that opens bare and names PUBLIC or PRIVATE later is rejected here. Read as
# a bare list the keyword becomes a file name; read as a grouped one the entries ahead of it
# are exactly what _targets_parse_access_groups exists to reject -- but it never sees them,
# because cmake_parse_arguments leaves nothing unparsed once the first entry is a keyword.
# This check is the only thing standing between that shape and a silent misreading.
function(_targets_parse_source_visibility RULE TYPE VAR_NAME)
  set(entries ${ARGN})
  list(LENGTH entries entry_count)
  if(entry_count EQUAL 0)
    set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
    set(PRIVATE_${VAR_NAME} "" PARENT_SCOPE)
    set(${VAR_NAME}_SPELLING "none" PARENT_SCOPE)
    return()
  endif()

  if(TYPE STREQUAL "EXECUTABLE")
    _targets_parse_implied_private("${RULE}" ${VAR_NAME} ${entries})
    set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
    set(PRIVATE_${VAR_NAME} "${PRIVATE_${VAR_NAME}}" PARENT_SCOPE)
    set(${VAR_NAME}_SPELLING "leaf" PARENT_SCOPE)
    return()
  endif()

  list(GET entries 0 first_entry)
  if(first_entry STREQUAL "PUBLIC" OR first_entry STREQUAL "PRIVATE")
    _targets_parse_access_groups("${RULE}" ${VAR_NAME} ${entries})
    set(PUBLIC_${VAR_NAME} "${PUBLIC_${VAR_NAME}}" PARENT_SCOPE)
    set(PRIVATE_${VAR_NAME} "${PRIVATE_${VAR_NAME}}" PARENT_SCOPE)
    set(${VAR_NAME}_SPELLING "grouped" PARENT_SCOPE)
    return()
  endif()

  if("PUBLIC" IN_LIST entries OR "PRIVATE" IN_LIST entries)
    message(FATAL_ERROR
      "${RULE}: ${VAR_NAME} mixes the two spellings. It opens with the bare entry "
      "'${first_entry}' and names a PUBLIC or PRIVATE keyword later, so the entries ahead "
      "of that keyword would be dropped. Write either every entry under PUBLIC/PRIVATE "
      "groups -- PUBLIC resolves against HEADER_DIR, PRIVATE against SOURCE_DIR -- or none "
      "of them (the deprecated bare list, which is entirely private).")
  endif()

  set(PUBLIC_${VAR_NAME} "" PARENT_SCOPE)
  set(PRIVATE_${VAR_NAME} "${entries}" PARENT_SCOPE)
  set(${VAR_NAME}_SPELLING "legacy" PARENT_SCOPE)
endfunction()

# Report in OUT_VAR whether any of the trailing entries is a translation unit -- a file the
# compiler is asked to build -- rather than a header. This decides whether a target is given
# the shipped placeholder TU, so an entry whose type cannot be read off its name counts as a
# translation unit: a target left with nothing to compile fails configuration outright, while
# a needless placeholder beside a real TU costs an empty object file.
#
# The header list must never gain a module interface unit (.ixx, .cppm): those compile, and
# listing one as a header claims the opposite.
function(_targets_any_translation_unit OUT_VAR)
  set(header_extensions h hh hpp hxx h++ hp inl inc ipp tcc tpp)
  foreach(entry IN LISTS ARGN)
    get_filename_component(extension "${entry}" LAST_EXT)
    string(TOLOWER "${extension}" extension)
    string(REGEX REPLACE "^\\." "" extension "${extension}")
    if(NOT extension IN_LIST header_extensions)
      set(${OUT_VAR} TRUE PARENT_SCOPE)
      return()
    endif()
  endforeach()
  set(${OUT_VAR} FALSE PARENT_SCOPE)
endfunction()

# Report in OUT_VAR whether any of the trailing entries names a file with a compilable
# extension. Unlike the check above, this reads a RAW argument list -- one still holding the
# grammar's own tokens, so visibility keywords, platform sentinels and the literal-escape
# marker arrive mixed in with the file names. None of those carries an extension, so requiring
# one is what keeps them out.
#
# Requiring an extension also means a source file named without one is not counted. That is
# the trade: the alternative reads every grammar token as a file.
#
# OUT_VAR names the variable to set in the caller's scope, TRUE or FALSE.
function(_targets_any_declared_translation_unit OUT_VAR)
  set(header_extensions h hh hpp hxx h++ hp inl inc ipp tcc tpp)
  foreach(entry IN LISTS ARGN)
    get_filename_component(extension "${entry}" LAST_EXT)
    if(extension STREQUAL "")
      continue()
    endif()
    string(TOLOWER "${extension}" extension)
    string(REGEX REPLACE "^\\." "" extension "${extension}")
    if(NOT extension IN_LIST header_extensions)
      set(${OUT_VAR} TRUE PARENT_SCOPE)
      return()
    endif()
  endforeach()
  set(${OUT_VAR} FALSE PARENT_SCOPE)
endfunction()

# Report that TARGET_NAME spells its file lists the deprecated way. SPELLING names what the
# call wrote, for the diagnostic.
#
# Only the first such call of a configure is reported unless TARGETS_WARN_ALL_LEGACY_SOURCES
# is set. A global property carries the run-once state, which lives for one configure and so
# re-arms on the next.
function(_targets_warn_legacy_source_spelling TARGET_NAME SPELLING)
  if(NOT TARGETS_WARN_ALL_LEGACY_SOURCES)
    get_property(announced GLOBAL PROPERTY _TARGETS_LEGACY_SOURCES_ANNOUNCED)
    if(announced)
      return()
    endif()
    set_property(GLOBAL PROPERTY _TARGETS_LEGACY_SOURCES_ANNOUNCED ON)
    set(remaining_hint "")
    string(APPEND remaining_hint
      " Configure with -DTARGETS_WARN_ALL_LEGACY_SOURCES=ON to name every other call that"
      " still does.")
  else()
    set(remaining_hint "")
  endif()
  message(DEPRECATION
    "cpp_target: '${TARGET_NAME}' declares its files with ${SPELLING}. Group them under "
    "SOURCES instead: PUBLIC entries resolve against HEADER_DIR and PRIVATE entries against "
    "SOURCE_DIR, which is what HEADERS and a bare SOURCES list already mean. The old "
    "spelling still works and is scheduled for removal.${remaining_hint}")
endfunction()

# Resolve the relative entries of a file list against ROOT, and return the list in OUT_VAR.
function(_targets_absolute_files OUT_VAR ROOT)
  set(files "")
  foreach(entry IN LISTS ARGN)
    if(IS_ABSOLUTE "${entry}")
      list(APPEND files "${entry}")
    else()
      list(APPEND files "${ROOT}/${entry}")
    endif()
  endforeach()
  set(${OUT_VAR} "${files}" PARENT_SCOPE)
endfunction()

# Partition absolute file paths into those located under ROOT and those outside it.
# source_group(TREE ROOT FILES ...) is a hard configure error for any file that is not under
# ROOT: this happens for generated files in an out-of-source build tree, or for "../shared"
# sources. Callers keep such files out of the TREE grouping and place them in a flat group
# instead. The two lists are returned in the caller's UNDER_VAR and OUTSIDE_VAR; the file paths
# to classify are passed as trailing arguments.
function(_targets_partition_files_by_root ROOT UNDER_VAR OUTSIDE_VAR)
  get_filename_component(root_abs "${ROOT}" ABSOLUTE)
  set(under "")
  set(outside "")
  foreach(file IN LISTS ARGN)
    get_filename_component(file_abs "${file}" ABSOLUTE)
    file(RELATIVE_PATH rel "${root_abs}" "${file_abs}")
    # A file on a different drive keeps its absolute path; one above ROOT starts with
    # "..". Either way it is not under ROOT and must skip source_group(TREE ...).
    if(IS_ABSOLUTE "${rel}" OR rel STREQUAL ".." OR rel MATCHES "^\\.\\./")
      list(APPEND outside "${file}")
    else()
      list(APPEND under "${file}")
    endif()
  endforeach()
  set(${UNDER_VAR} "${under}" PARENT_SCOPE)
  set(${OUTSIDE_VAR} "${outside}" PARENT_SCOPE)
endfunction()

# Resolve the shipped placeholder translation unit (dummy.cpp) into OUT_VAR (set in the
# caller's scope). A target with no translation unit of its own -- a header-only library, or
# a codegen STATIC library whose translation units are produced by a custom command -- still
# needs at least one real TU for some toolchains (notably MSVC) to emit an archive;
# dummy.cpp is that TU.
#
# The file ships beside the CMake modules in both the source tree (cmake/dummy.cpp) and the
# installed package (share/targets/cmake/dummy.cpp), so one path relative to this module's
# own directory resolves in dev builds and for find_package consumers. The path is derived
# from CMAKE_CURRENT_FUNCTION_LIST_DIR rather than a variable set when this file was included:
# include_guard(GLOBAL) runs the file body in the first directory scope that includes Targets
# and nowhere else, so a sibling directory that includes Targets for itself sees no such
# variable.
#
# A missing file means a broken checkout or a package that failed to ship it, which would
# otherwise surface as a confusing "No SOURCES given to target" or an empty archive, so it is
# a hard error rather than a silent skip.
function(_targets_dummy_source OUT_VAR)
  get_filename_component(module_root "${CMAKE_CURRENT_FUNCTION_LIST_DIR}" PATH)
  set(dummy_file "${module_root}/dummy.cpp")
  if(NOT EXISTS "${dummy_file}")
    message(FATAL_ERROR
      "Targets: placeholder translation unit not found at '${dummy_file}'. The "
      "Targets package is incomplete -- dummy.cpp must ship beside the CMake modules.")
  endif()
  set(${OUT_VAR} "${dummy_file}" PARENT_SCOPE)
endfunction()

# Stage a target's runtime DATA next to its built artifact so the program (or test) finds it at
# run time. DATA entries are runtime dependencies -- data files a binary or test reads while
# running -- mirroring Bazel's `data` attribute. Each entry is resolved relative to SOURCE_DIR
# (absolute paths are kept as-is); a regular file is copied with copy_if_different and a
# directory is mirrored recursively into the output dir. A prerequisite runs even when
# only assets change. TARGET is the target to stage for,
# SOURCE_DIR resolves relative entries, and the entries are the trailing arguments; an empty
# entry list is a no-op.
function(_targets_stage_data TARGET SOURCE_DIR)
  set(files "")
  set(dirs "")
  foreach(entry IN LISTS ARGN)
    if(IS_ABSOLUTE "${entry}")
      set(entry_abs "${entry}")
    else()
      set(entry_abs "${SOURCE_DIR}/${entry}")
    endif()
    # A directory is classified only when it exists at configure time; a not-yet-generated
    # entry is treated as a file and copied at build time (when it should exist).
    if(IS_DIRECTORY "${entry_abs}")
      list(APPEND dirs "${entry_abs}")
    else()
      list(APPEND files "${entry_abs}")
    endif()
  endforeach()

  # Copy all plain files in one command (copy_if_different accepts many sources + a
  # destination directory), then mirror each directory into a same-named subdirectory.
  if(files)
    targets_resources(TARGET "${TARGET}" FILES ${files})
  endif()
  if(dirs)
    targets_resources(TARGET "${TARGET}" DIRECTORIES ${dirs})
  endif()
endfunction()

# Give TARGET a Debug debug-information format that a compile cache can serve.
#
# TARGET names an existing compiled target; the caller must have established that the
# compiler is MSVC.
#
# /Zi and /ZI put debug info in a .pdb shared by every translation unit of the target, which
# a cache hit cannot reproduce: ccache answers unsupported_compiler_option and compiles the
# unit uncached, so a Debug build hits nothing however the cache is configured. /Z7 carries
# the same information in the object file, where a cached object brings it along, and,
# unlike /ZI, carries no x86/x64 restriction.
#
# Only Debug is touched. Other configurations keep CMake's default format, so RelWithDebInfo
# still gets its .pdb -- a Debug-only generator expression on the property would leave every
# other configuration with no debug information at all. RelWithDebInfo therefore keeps /Zi
# and keeps missing the cache.
function(_targets_msvc_cacheable_debug_info TARGET)
  # CMake turns MSVC_DEBUG_INFORMATION_FORMAT into a flag from 3.25 on, and only under
  # CMP0141 NEW; otherwise the format is spelled in CMAKE_CXX_FLAGS_DEBUG, out of the
  # property's reach. A project that puts a debug-info flag there itself is in that same
  # position whatever the policy says, so both signals have to agree before the property is
  # trusted. Every way of getting this wrong lands on the flag route, where an appended /Z7
  # still overrides whatever came earlier.
  set(format_in_flags TRUE)
  if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.25)
    cmake_policy(GET CMP0141 debug_format_policy)
    if(debug_format_policy STREQUAL "NEW"
       AND NOT CMAKE_CXX_FLAGS_DEBUG MATCHES "(^| )[/-]Z[iI]( |$)")
      set(format_in_flags FALSE)
    endif()
  endif()

  # A project that names its own format has decided this question already, cacheable or not.
  if(NOT format_in_flags AND DEFINED CMAKE_MSVC_DEBUG_INFORMATION_FORMAT)
    return()
  endif()

  if(format_in_flags)
    # The last debug-info flag on the command line is the one cl.exe honors, and the one
    # ccache judges the compile by.
    target_compile_options(${TARGET} PRIVATE "$<$<CONFIG:Debug>:/Z7>")
  else()
    set_target_properties(${TARGET} PROPERTIES MSVC_DEBUG_INFORMATION_FORMAT
      "$<IF:$<CONFIG:Debug>,Embedded,$<$<CONFIG:RelWithDebInfo>:ProgramDatabase>>")
  endif()

  get_property(announced GLOBAL PROPERTY _TARGETS_MSVC_DEBUG_FORMAT_ANNOUNCED)
  if(announced)
    return()
  endif()
  set_property(GLOBAL PROPERTY _TARGETS_MSVC_DEBUG_FORMAT_ANNOUNCED ON)
  message(STATUS
    "cpp_target: a compiler launcher is configured, so Debug builds get embedded debug info "
    "(/Z7) in place of edit-and-continue (/ZI), which no compile cache accepts.")
  if(format_in_flags)
    message(STATUS
      "cpp_target: CMAKE_CXX_FLAGS_DEBUG spells the debug format here, so /Z7 is appended to "
      "override it and cl.exe reports D9025 once per translation unit. A project requiring "
      "CMake 3.25 or newer, or setting CMP0141 to NEW, keeps the format out of the flags.")
  endif()
endfunction()

# Apply the settings every compiled target this package creates carries, whatever rule created
# it. TARGET names an existing compiled target -- a static, shared, module or object library,
# or an executable.
#
# Every rule that creates a compiled target calls this; the common_target_defaults_coverage
# test fails a rule that does not.
#
# Call this after the target's own COPTS: the Debug debug-info format it can inject must be the
# last debug-info flag on the command line to take effect.
#
# The module-scanning suppression below matters even to a rule that never asks for C++20: a
# project-wide CMAKE_CXX_STANDARD of 20 or later reaches every target, and so does any
# dependency carrying an INTERFACE compile feature, which raises the standard its consumers
# are compiled at above their own CXX_STANDARD.
#
# FATAL_ERROR if TARGET names no target, or names a type with no private compile step (an
# INTERFACE or a custom target). An ALIAS and an IMPORTED target report the underlying type,
# so the guard passes them through -- pass a target this package created.
function(_targets_apply_common_target_defaults TARGET)
  if(NOT TARGET ${TARGET})
    message(FATAL_ERROR
      "_targets_apply_common_target_defaults: '${TARGET}' is not an existing target.")
  endif()
  get_target_property(target_type ${TARGET} TYPE)
  if(NOT target_type MATCHES
     "^(STATIC_LIBRARY|SHARED_LIBRARY|MODULE_LIBRARY|OBJECT_LIBRARY|EXECUTABLE)$")
    message(FATAL_ERROR
      "_targets_apply_common_target_defaults: '${TARGET}' is a ${target_type}, which has no "
      "private compile step; these settings apply only to compiled targets.")
  endif()

  # C++20 and later make CMake scan every TU for imports, to order module compilation.
  # Targets has no way to declare a module interface unit, so the scan cannot find one:
  # it costs a preprocessing pass per TU, produces an empty modmap, and no compile cache
  # can serve it. A target that genuinely needs modules re-enables scanning with
  # set_target_properties(<t> PROPERTIES CXX_SCAN_FOR_MODULES ON). CMake initializes the
  # property from CMAKE_CXX_SCAN_FOR_MODULES at target creation, so a consumer who sets that
  # variable keeps their choice.
  if(NOT TARGETS_SCAN_FOR_MODULES AND NOT DEFINED CMAKE_CXX_SCAN_FOR_MODULES)
    set_target_properties(${TARGET} PROPERTIES CXX_SCAN_FOR_MODULES OFF)
  endif()

  # MSVC compiler and linker flags. Each is scoped to the configurations and architectures
  # where it is valid: /ZI de-optimizes Release and applies only to x86/x64, and /SAFESEH:NO
  # is meaningful only on the x86 linker.
  if(CMAKE_CXX_COMPILER_ID MATCHES "MSVC")
    # UTF-8 source and execution character sets: safe in every configuration and
    # on every architecture.
    target_compile_options(${TARGET} PRIVATE /utf-8)

    # Edit-and-continue debug info (/ZI) is a Debug-only developer convenience. It
    # de-optimizes Release builds and is only valid on x86/x64, so it is gated to
    # Debug via a generator expression, skipped on ARM/ARM64, and can be disabled
    # entirely with -DTARGETS_MSVC_EDIT_AND_CONTINUE=OFF. A configured compiler launcher
    # outranks the option, whose ON cannot be told apart from its default anyway: /ZI is
    # what keeps a Debug translation unit out of a compile cache.
    #
    # A target compiled with whole-program optimization also never gets it: cl.exe rejects
    # /GL with /ZI (D8016), because /GL defers code generation to link time and leaves no
    # machine code in the object file for an edit to be spliced into. Whole-program
    # optimization is what the target asked for and /ZI arrives from a default, so the
    # default yields; Debug keeps the .pdb debug info CMake gives it by default (/Zi), which
    # /GL accepts. The test is a generator expression rather than an if() because the
    # property carrying /GL is set after this runs -- by cpp_target's LTO keyword, or by the
    # caller. It reads that property the way CMake does: INTERPROCEDURAL_OPTIMIZATION_DEBUG
    # decides Debug wherever it has a value, and the plain property answers when it does not.
    if(CMAKE_CXX_COMPILER_LAUNCHER)
      _targets_msvc_cacheable_debug_info(${TARGET})
    elseif(TARGETS_MSVC_EDIT_AND_CONTINUE
           AND NOT CMAKE_CXX_COMPILER_ARCHITECTURE_ID MATCHES "^(ARM|ARM64|ARM64EC)$")
      set(per_config "$<TARGET_PROPERTY:INTERPROCEDURAL_OPTIMIZATION_DEBUG>")
      string(CONCAT whole_program
        "$<IF:$<STREQUAL:${per_config},>,"
        "$<BOOL:$<TARGET_PROPERTY:INTERPROCEDURAL_OPTIMIZATION>>,"
        "$<BOOL:${per_config}>>")
      target_compile_options(${TARGET} PRIVATE
        "$<$<AND:$<CONFIG:Debug>,$<NOT:${whole_program}>>:/ZI>")
    endif()

    # /SAFESEH:NO only affects the x86 (32-bit) linker: it is a silent no-op on x64,
    # invalid on ARM64, and ignored on static libraries (which are archived, not
    # linked). Restrict it to x86 linked images: executables, shared and module libraries.
    if(CMAKE_CXX_COMPILER_ARCHITECTURE_ID STREQUAL "X86"
       AND target_type MATCHES "^(EXECUTABLE|SHARED_LIBRARY|MODULE_LIBRARY)$")
      target_link_options(${TARGET} PRIVATE /SAFESEH:NO)
    endif()
  endif()
endfunction()

# Create one C++ library or executable from a declarative description, plus its namespace
# alias. This is the shared implementation of cpp_library(), cpp_binary() and cpp_test();
# docs/API.md is the reference for every keyword below.
#
# TYPE (required) is LIBRARY or EXECUTABLE and TARGET (required) is the target name. A
# library is STATIC unless SHARED is given; a target with no compilable file of its own is
# given the shipped placeholder translation unit, so every library this creates is a compiled
# one and none is INTERFACE.
#
# Paths in SOURCES are stored on the target as absolute paths resolved once, here: a PUBLIC
# entry against HEADER_DIR and a PRIVATE entry against SOURCE_DIR. Nothing is re-resolved
# later, so a relative entry means the same file however the target is consumed. DATA entries
# are read at build time, from the location SOURCE_DIR resolves them to.
#
# FATAL_ERROR when: TYPE or TARGET is missing, or TYPE is neither LIBRARY nor EXECUTABLE; an
# argument is unrecognized; a list argument breaks the visibility grammar its rule takes;
# WARNINGS names a level that does not exist; STATIC and SHARED are both given, or either is
# given for an executable; EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS are combined, or
# either is given for an executable; grouped SOURCES is combined with HEADERS; a library
# offers its consumers nothing; a DEPENDENCIES label rooted at this project names a
# subdirectory that does not declare it (see import_dependencies); a platform-filtered list
# ends with a LITERAL escape and nothing to escape; or the placeholder translation unit is
# missing from the package.
function(cpp_target)
  set(options
    STATIC
    SHARED
    UNITY_BUILD
    INSTALL                   # Generate install + export rules
    EXPORT_HEADER             # Generate a GenerateExportHeader export header
    WINDOWS_EXPORT_ALL_SYMBOLS  # Auto-export all symbols of a SHARED library
    WERROR                    # Opt-in: treat warnings as errors
    LTO)                      # Opt-in: link-time (interprocedural) optimization
  set(one_value_args
    TYPE                      # LIBRARY or EXECUTABLE (required)
    TARGET                    # Target name (required)
    EXPORT                    # Export-set name for install/export (implies INSTALL)
    FOLDER                    # IDE folder path (default: derived from NAMESPACE_ROOT)
    SOURCE_DIR                # Source directory (default: CMAKE_CURRENT_LIST_DIR)
    HEADER_DIR                # Header directory (default: CMAKE_CURRENT_LIST_DIR/Include)
    WORKING_DIRECTORY         # Debugger working directory (executables only)
    COMMAND_ARGUMENTS         # Debugger command arguments (executables only)
    CXX_STANDARD              # C++ standard (default: 23)
    VERSION                   # Semantic version, e.g. "1.2.3" (libraries only)
    SOVERSION                 # ABI version (libraries only, with VERSION)
    UNITY_BUILD_BATCH_SIZE    # Files per unity chunk (default: 16)
    NAMESPACE_ROOT            # Root for namespace generation (default: PROJECT_SOURCE_DIR/Source)
    WARNINGS                  # Opt-in warning level: off | default | strict
  )
  set(multi_value_args
    # SOURCES, INCLUDES, DEFINITIONS, DEPENDENCIES, COPTS and LINKOPTS take PUBLIC/PRIVATE on
    # a library. On an executable every entry is private, so the keyword is implied there and
    # PUBLIC is rejected.
    SOURCES                   # Files (a library also takes a deprecated bare list)
    HEADERS                   # Deprecated spelling of SOURCES PUBLIC
    INCLUDES                  # Include directories
    DEFINITIONS               # Compiler definitions
    DEPENDENCIES              # Link libraries
    COPTS                     # Per-target compile options
    LINKOPTS                  # Per-target link options
    DATA                      # Runtime data files staged next to the artifact
    PROPERTIES                # Additional CMake properties, applied last
    PRECOMPILE_HEADERS        # Headers to precompile
    SANITIZERS                # Opt-in sanitizers, e.g. address undefined
  )
  # Permit old projects to use the new keywords literally in value lists.
  if(NOT TARGETS_LEGACY_KEYWORDS)
    list(APPEND options NO_DEFAULT_FLAGS NO_WERROR NO_LTO NO_PIC)
    if(NOT (ARGV0 STREQUAL "TYPE" AND ARGV1 STREQUAL "EXECUTABLE"))
      list(APPEND options INTERFACE OBJECT)
    endif()
    list(APPEND multi_value_args COMPILE_FEATURES)
  endif()
  cmake_parse_arguments(
    PARSE_ARGV 0
    args
    "${options}"
    "${one_value_args}"
    "${multi_value_args}")

  _targets_check_args("cpp_target"
    "${args_UNPARSED_ARGUMENTS}"
    "${args_KEYWORDS_MISSING_VALUES}"
    ${options} ${one_value_args} ${multi_value_args})

  # In legacy mode the parser has no variables for these options. Mask
  # values from a surrounding cpp_target call that triggered an auto-import.
  if(TARGETS_LEGACY_KEYWORDS)
    foreach(key COMPILE_FEATURES NO_DEFAULT_FLAGS NO_WERROR NO_LTO NO_PIC)
      set(args_${key} "")
    endforeach()
  endif()
  if(NOT "INTERFACE" IN_LIST options)
    set(args_INTERFACE FALSE)
    set(args_OBJECT FALSE)
  endif()
  if(NOT args_TYPE)
    message(FATAL_ERROR "cpp_target: TYPE argument is required (LIBRARY or EXECUTABLE)")
  endif()
  if(NOT args_TARGET)
    message(FATAL_ERROR "cpp_target: TARGET argument is required")
  endif()

  # Validate the opt-in warning level before the target exists, so a misspelled level is
  # reported against the call rather than at the point the level is applied.
  _targets_project_defaults()
  foreach(key CXX_STANDARD WARNINGS SANITIZERS)
    if(NOT DEFINED args_${key} AND DEFINED TARGETS_DEFAULT_${key} AND NOT args_NO_DEFAULT_FLAGS AND NOT args_INTERFACE)
      set(args_${key} "${TARGETS_DEFAULT_${key}}")
    endif()
  endforeach()
  foreach(key WERROR LTO)
    if(args_NO_${key})
      set(args_${key} OFF)
    elseif(TARGETS_DEFAULT_${key} AND NOT args_NO_DEFAULT_FLAGS AND NOT args_INTERFACE)
      set(args_${key} ON)
    endif()
  endforeach()
  _targets_validate_warnings("cpp_target" "${args_WARNINGS}")

  # EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS are two mutually exclusive strategies for
  # exporting a SHARED library's symbols: the former annotates the public API with generated
  # __declspec/visibility macros, the latter auto-exports every symbol. Combining them is
  # contradictory (and on MSVC provokes duplicate-export warnings), so reject it up front.
  if(args_EXPORT_HEADER AND args_WINDOWS_EXPORT_ALL_SYMBOLS)
    message(FATAL_ERROR
      "cpp_target: EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS are mutually exclusive "
      "symbol-export strategies; choose one.")
  endif()

  # Decide whether install/export rules are requested. EXPORT implies INSTALL: naming an
  # export set only makes sense if the target is installed. When INSTALL is given for a
  # library without an explicit EXPORT, default the export set to <Project>Targets so a
  # downstream find_package(<Project>) still yields the namespaced target. Executables
  # marked INSTALL without EXPORT are installed to the runtime dir but not exported.
  set(_do_install FALSE)
  set(_export_set "")
  if(args_INSTALL OR args_EXPORT)
    set(_do_install TRUE)
    if(args_EXPORT)
      set(_export_set "${args_EXPORT}")
    elseif(args_TYPE STREQUAL "LIBRARY")
      set(_export_set "${PROJECT_NAME}Targets")
    endif()
  endif()

  if(NOT args_SOURCE_DIR)
    set(args_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}")
  endif()
  if(NOT IS_ABSOLUTE "${args_SOURCE_DIR}")
    set(args_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}/${args_SOURCE_DIR}")
  endif()

  if(NOT args_HEADER_DIR)
    set(args_HEADER_DIR "${CMAKE_CURRENT_LIST_DIR}/Include")
  endif()
  if(NOT IS_ABSOLUTE "${args_HEADER_DIR}")
    set(args_HEADER_DIR "${CMAKE_CURRENT_LIST_DIR}/${args_HEADER_DIR}")
  endif()

  if(NOT args_CXX_STANDARD)
    set(args_CXX_STANDARD 23)
  endif()

  if(NOT args_NAMESPACE_ROOT)
    if(DEFINED _targets_${PROJECT_BINARY_DIR}_SOURCE_ROOT)
      set(args_NAMESPACE_ROOT "${_targets_${PROJECT_BINARY_DIR}_SOURCE_ROOT}")
    else()
      set(args_NAMESPACE_ROOT "${PROJECT_SOURCE_DIR}/Source")
    endif()
  endif()

  # Whether HEADERS was given any values. _targets_parse_platforms below defines the
  # variable whether or not the caller passed the keyword, so this has to be read first.
  set(headers_given FALSE)
  if(DEFINED args_HEADERS)
    set(headers_given TRUE)
  endif()

  # Split the file lists by visibility. PUBLIC entries are the target's interface and
  # resolve against HEADER_DIR; PRIVATE entries are its implementation and resolve against
  # SOURCE_DIR. On a library SOURCES accepts either the grouped spelling or the deprecated
  # bare list (entirely private); on an executable it is private throughout. HEADERS is the
  # deprecated spelling of the public group and is accepted by every rule.
  _targets_parse_source_visibility("cpp_target" "${args_TYPE}" SOURCES ${args_SOURCES})

  # One library call cannot use both spellings for its public files: the grouped SOURCES and
  # HEADERS describe the same list, and nothing in the call says which the author meant to
  # keep. An executable reaches neither spelling -- SOURCES has no public group there -- so
  # its HEADERS collides with nothing.
  if(SOURCES_SPELLING STREQUAL "grouped" AND headers_given)
    message(FATAL_ERROR
      "cpp_target: '${args_TARGET}' groups SOURCES under PUBLIC/PRIVATE and also passes "
      "HEADERS, which are two spellings of the same public file list. Move the HEADERS "
      "entries under SOURCES PUBLIC -- they resolve against HEADER_DIR either way.")
  endif()

  set(legacy_spelling "")
  if(SOURCES_SPELLING STREQUAL "legacy")
    set(legacy_spelling "a bare SOURCES list")
  endif()
  if(headers_given)
    if(legacy_spelling)
      string(APPEND legacy_spelling " and HEADERS")
    else()
      set(legacy_spelling "HEADERS")
    endif()
  endif()
  if(legacy_spelling)
    _targets_warn_legacy_source_spelling("${args_TARGET}" "${legacy_spelling}")
  endif()

  # Filter platform-conditional entries out of list arguments. The visibility split runs
  # first, so in the grouped spelling a platform sentinel acts inside one visibility group,
  # exactly as it does for DEPENDENCIES.
  _targets_parse_platforms(PUBLIC_SOURCES ${PUBLIC_SOURCES})
  _targets_parse_platforms(PRIVATE_SOURCES ${PRIVATE_SOURCES})
  _targets_parse_platforms(args_HEADERS ${args_HEADERS})
  list(APPEND PUBLIC_SOURCES ${args_HEADERS})
  list(APPEND PUBLIC_SOURCES_OTHER ${args_HEADERS_OTHER})
  # DATA carries no PUBLIC/PRIVATE (a runtime file has no visibility), so it is platform-
  # filtered directly here; COPTS/LINKOPTS carry visibility and are parsed in the compiled
  # branch alongside DEFINITIONS.
  _targets_parse_platforms(args_DATA ${args_DATA})

  _targets_absolute_files(private_files "${args_SOURCE_DIR}" ${PRIVATE_SOURCES})

  # Create source groups for IDE organization. source_group(TREE ...) hard-errors on any file
  # outside the tree root, so out-of-root files (generated files in an out-of-source build tree,
  # or ../shared sources) are collected into a flat "Generated Files" group instead of aborting
  # configuration. Only the caller's own files are grouped here: the dummy.cpp placeholder is
  # injected at target creation and gets its own "CMake Rules" group, so it never appears among
  # the sources someone wrote.
  if(private_files)
    _targets_partition_files_by_root(
      "${args_SOURCE_DIR}" in_tree_sources out_of_tree_sources ${private_files})
    if(in_tree_sources)
      source_group(TREE "${args_SOURCE_DIR}" PREFIX "Source Files" FILES ${in_tree_sources})
    endif()
    if(out_of_tree_sources)
      source_group("Generated Files" FILES ${out_of_tree_sources})
    endif()
  endif()

  _targets_absolute_files(public_files "${args_HEADER_DIR}" ${PUBLIC_SOURCES})

  # Create public source groups. Out-of-root public files get the same flat "Generated
  # Files" grouping as private ones so a generated header never aborts configuration.
  if(public_files)
    _targets_partition_files_by_root(
      "${args_HEADER_DIR}" in_tree_headers out_of_tree_headers ${public_files})
    if(in_tree_headers)
      source_group(TREE "${args_HEADER_DIR}" PREFIX "Header Files" FILES ${in_tree_headers})
    endif()
    if(out_of_tree_headers)
      source_group("Generated Files" FILES ${out_of_tree_headers})
    endif()
  endif()

  # A library exists to give the targets that link it something: files they can include,
  # dependencies they inherit, or usage requirements applied to their own compile. One that
  # offers none of those and has nothing of its own to compile archives only the placeholder
  # translation unit, so linking it cannot affect a consumer in any configuration.
  #
  # Private translation units are a different case and stay legal: object code is a
  # contribution in itself, whether or not any interface is exposed. Dependencies count
  # whatever their visibility, because a static library's private dependency still reaches
  # the consumer's link line as a LINK_ONLY usage requirement.
  #
  # Every check below reads the declared arguments rather than the parsed ones, so an entry
  # that platform filtering removes here still counts. The author declared it; failing the
  # target would reject a cross-platform declaration on every platform but one.
  # An interface exposed only by setting an INTERFACE_* property through PROPERTIES is
  # invisible to this, and the diagnostic says so.
  if(args_TYPE STREQUAL "LIBRARY")
    _targets_any_declared_translation_unit(_has_own_translation_unit ${args_SOURCES})
    set(_offers_consumers_something FALSE)
    # Every HEADERS entry is public; the keyword spelling carries its visibility instead.
    # headers_given records that the list arrived non-empty, before platform filtering
    # overwrote args_HEADERS in place.
    if(headers_given OR args_DEPENDENCIES)
      set(_offers_consumers_something TRUE)
    endif()
    foreach(_public_list IN ITEMS SOURCES INCLUDES DEFINITIONS COPTS LINKOPTS DEPENDENCIES COMPILE_FEATURES)
      if("PUBLIC" IN_LIST args_${_public_list})
        set(_offers_consumers_something TRUE)
      endif()
    endforeach()
    if(NOT _offers_consumers_something AND NOT _has_own_translation_unit)
      message(FATAL_ERROR
        "cpp_target: library '${args_TARGET}' offers consumers nothing. It declares no "
        "public files under SOURCES, no DEPENDENCIES, no PUBLIC entry under INCLUDES, "
        "DEFINITIONS, COPTS or LINKOPTS, and no source file to compile, so a target that "
        "links it is unaffected. Give it a public file, a dependency, a PUBLIC entry in one "
        "of those lists, or a source file. DATA does not count: it is staged beside this "
        "target's own artifact rather than propagated to whatever links it. An interface "
        "exposed only through PROPERTIES is not detected here; give the target a source "
        "file if that is the intent.")
    endif()
  endif()

  if(args_TYPE STREQUAL "LIBRARY")
    # STATIC and SHARED select the library's linkage and are mutually exclusive: passing both is
    # contradictory. Reject it with a clear error instead of silently letting SHARED win,
    # mirroring the EXECUTABLE validation below. A library defaults to STATIC when neither flag
    # is given.
    if(args_STATIC AND args_SHARED)
      message(FATAL_ERROR
        "cpp_target: STATIC and SHARED cannot both be specified for a library; choose "
        "one (a library defaults to STATIC when neither is given).")
    endif()
    if((args_INTERFACE OR args_OBJECT) AND (args_SHARED OR args_STATIC OR args_EXPORT_HEADER OR args_WINDOWS_EXPORT_ALL_SYMBOLS OR (args_INTERFACE AND args_OBJECT)))
      message(FATAL_ERROR "cpp_library: incompatible library kinds or symbol export flags")
    endif()
    if(args_INTERFACE)
      set(library_type INTERFACE)
    elseif(args_OBJECT)
      set(library_type OBJECT)
    elseif(args_SHARED)
      set(library_type SHARED)
    else()
      set(library_type STATIC)
    endif()

    # By default the rules create compiled libraries, so a consumer sees the same usage
    # requirements however it reached the target. A library with nothing of its own to
    # compile -- header-only, or a codegen target whose translation units are produced by a
    # custom command -- still needs one real TU to archive, and gets the shipped placeholder.
    # A private header supplies no translation unit, so it does not stand in for one.
    _targets_any_translation_unit(has_translation_unit ${private_files})
    if(args_INTERFACE AND (private_files OR args_PRECOMPILE_HEADERS OR args_UNITY_BUILD OR args_DATA OR args_LTO OR args_SANITIZERS))
      message(FATAL_ERROR "cpp_library: INTERFACE cannot compile private files or use build-only options")
    endif()
    if(NOT has_translation_unit AND NOT args_INTERFACE)
      _targets_dummy_source(dummy_file)
      list(APPEND private_files "${dummy_file}")
      source_group("CMake Rules" FILES "${dummy_file}")
    endif()
    add_library(${args_TARGET} ${library_type} ${private_files} ${public_files})
  elseif(args_TYPE STREQUAL "EXECUTABLE")
    if(args_STATIC OR args_SHARED OR args_OBJECT OR args_INTERFACE)
      message(FATAL_ERROR "cpp_target: Executables cannot be marked STATIC or SHARED")
    endif()
    # Symbol-export controls describe a library's ABI; an executable exports nothing, so reject
    # them rather than silently ignoring a misplaced flag.
    if(args_EXPORT_HEADER OR args_WINDOWS_EXPORT_ALL_SYMBOLS)
      message(FATAL_ERROR
        "cpp_target: EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS apply only to libraries, "
        "not executables.")
    endif()
    # An executable with no private files still needs a translation unit to configure, and
    # gets the same placeholder a library with nothing to compile does.
    _targets_any_translation_unit(has_translation_unit ${private_files})
    if(NOT has_translation_unit)
      _targets_dummy_source(dummy_file)
      list(APPEND private_files "${dummy_file}")
      source_group("CMake Rules" FILES "${dummy_file}")
    endif()
    add_executable(${args_TARGET} ${private_files} ${public_files})
  else()
    message(FATAL_ERROR "cpp_target: Invalid TYPE '${args_TYPE}'. Must be LIBRARY or EXECUTABLE")
  endif()

  if(EXISTS "${args_NAMESPACE_ROOT}")
    file(RELATIVE_PATH relative_path_from_root "${args_NAMESPACE_ROOT}" "${CMAKE_CURRENT_LIST_DIR}")
  else()
    set(relative_path_from_root "")
  endif()

  # The namespace root is the *enclosing* project (PROJECT_NAME) rather than the top-level
  # one (CMAKE_PROJECT_NAME), so a library keeps its alias when it is embedded via
  # add_subdirectory/FetchContent: a target in project(Sub)'s Source/Core is Sub::Core::Lib
  # both standalone and under project(Super), and references to it go on resolving.
  set(default_folder "${PROJECT_NAME}")
  if(relative_path_from_root AND NOT relative_path_from_root MATCHES "^\\.\\.")
    set(default_folder "${default_folder}/${relative_path_from_root}")
  endif()

  string(REPLACE "/" "::" namespace "${default_folder}")
  set(alias "${namespace}::${args_TARGET}")

  if(args_TYPE STREQUAL "EXECUTABLE")
    add_executable(${alias} ALIAS ${args_TARGET})
  else()
    add_library(${alias} ALIAS ${args_TARGET})
  endif()

  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" INCLUDES ${args_INCLUDES})
  _targets_parse_platforms(PUBLIC_INCLUDES ${PUBLIC_INCLUDES})
  _targets_parse_platforms(PRIVATE_INCLUDES ${PRIVATE_INCLUDES})

  # Generate an export header for a SHARED library so its public symbols are actually exported.
  # On Windows/MSVC a SHARED library with no __declspec(dllexport) produces an empty import
  # library and consumers fail to link; GenerateExportHeader writes a <target>_export.h defining
  # a <TARGET>_EXPORT macro that expands to the right dllexport/dllimport (and, on GCC/Clang,
  # visibility) attribute for the current build. CXX_VISIBILITY_PRESET hidden +
  # VISIBILITY_INLINES_HIDDEN give non-Windows toolchains the same "nothing exported unless
  # annotated" behavior MSVC has by default, so the macro is meaningful everywhere. The
  # generated header's directory is added to the target's PUBLIC includes; when the target is
  # also installed/exported it flows through the same BUILD/INSTALL_INTERFACE wrapping and
  # header install as the hand-written headers below, so downstream consumers still find
  # <target>_export.h.
  if(args_EXPORT_HEADER AND args_TYPE STREQUAL "LIBRARY")
    include(GenerateExportHeader)
    set(_export_header_dir "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}.export")
    # Create the directory now so it exists at configure time: the install(DIRECTORY ...)
    # rule for exported headers skips directories that are not present when it is generated.
    file(MAKE_DIRECTORY "${_export_header_dir}")
    string(TOLOWER "${args_TARGET}" _export_header_base)
    generate_export_header(${args_TARGET}
      EXPORT_FILE_NAME "${_export_header_dir}/${_export_header_base}_export.h")
    set_target_properties(${args_TARGET} PROPERTIES
      CXX_VISIBILITY_PRESET hidden
      VISIBILITY_INLINES_HIDDEN ON)
    list(APPEND PUBLIC_INCLUDES "${_export_header_dir}")
  endif()

  # Auto-export every symbol of a SHARED library on Windows as an alternative to annotating the
  # public API with export macros. CMake fills the module-definition table from the object
  # files' symbols; it is a no-op for STATIC libraries and on non-Windows toolchains.
  if(args_WINDOWS_EXPORT_ALL_SYMBOLS AND args_TYPE STREQUAL "LIBRARY")
    set_target_properties(${args_TARGET} PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
  endif()

  set(scope PUBLIC)
  if(args_INTERFACE)
    set(scope INTERFACE)
  endif()
  # A directory joins the include path when the target declares a header in it. The include
  # checks reject whatever else it holds.
  set(_public_include_entries "")
  _targets_serves_headers(serves_public "${args_HEADER_DIR}" ${public_files})
  if(serves_public)
    list(APPEND _public_include_entries "$<BUILD_INTERFACE:${args_HEADER_DIR}>")
  endif()
  foreach(dir IN LISTS PUBLIC_INCLUDES)
    if(dir MATCHES "[$]<")
      list(APPEND _public_include_entries "${dir}")
    else()
      get_filename_component(absolute "${dir}" ABSOLUTE)
      get_filename_component(header_root "${args_HEADER_DIR}" ABSOLUTE)
      if(NOT absolute STREQUAL header_root)
        if(_do_install)
          list(APPEND _public_include_entries "$<BUILD_INTERFACE:${absolute}>")
        else()
          list(APPEND _public_include_entries "${absolute}")
        endif()
      endif()
    endif()
  endforeach()
  if(_do_install)
    include(GNUInstallDirs)
    list(APPEND _public_include_entries "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>")
  endif()
  target_include_directories(${args_TARGET} ${scope} ${_public_include_entries})
  if(NOT args_INTERFACE)
    _targets_serves_headers(serves_private "${args_SOURCE_DIR}" ${private_files})
    if(serves_private)
      target_include_directories(${args_TARGET} PRIVATE "${args_SOURCE_DIR}")
    endif()
    target_include_directories(${args_TARGET} PRIVATE ${PRIVATE_INCLUDES})
  endif()
  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" COMPILE_FEATURES ${args_COMPILE_FEATURES})
  foreach(access PUBLIC PRIVATE)
    _targets_parse_platforms(${access}_COMPILE_FEATURES ${${access}_COMPILE_FEATURES})
  endforeach()
  if(PUBLIC_COMPILE_FEATURES)
    target_compile_features(${args_TARGET} ${scope} ${PUBLIC_COMPILE_FEATURES})
  endif()
  if(PRIVATE_COMPILE_FEATURES AND NOT args_INTERFACE)
    target_compile_features(${args_TARGET} PRIVATE ${PRIVATE_COMPILE_FEATURES})
  endif()

  set_target_properties(
    ${args_TARGET}
    PROPERTIES
      CXX_STANDARD ${args_CXX_STANDARD}
      CXX_STANDARD_REQUIRED ON
      CXX_EXTENSIONS OFF
  )

  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" DEFINITIONS ${args_DEFINITIONS})
  _targets_parse_platforms(PUBLIC_DEFINITIONS ${PUBLIC_DEFINITIONS})
  _targets_parse_platforms(PRIVATE_DEFINITIONS ${PRIVATE_DEFINITIONS})
  target_compile_definitions(
    ${args_TARGET}
    ${scope} ${PUBLIC_DEFINITIONS}
  )

  # Per-target compile / link options (Bazel copts / linkopts). Grouped under PUBLIC/PRIVATE and
  # platform-filtered exactly like DEFINITIONS, then translated to the native
  # target_compile_options / target_link_options. PUBLIC entries become usage requirements (also
  # applied to consumers via INTERFACE_COMPILE_OPTIONS/LINK_OPTIONS); PRIVATE entries apply only
  # to this target's own build. Each visibility is applied only when non-empty so an empty
  # section never reaches the underlying command.
  if(PRIVATE_DEFINITIONS AND NOT args_INTERFACE)
    target_compile_definitions(${args_TARGET} PRIVATE ${PRIVATE_DEFINITIONS})
  endif()
  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" COPTS ${args_COPTS})
  _targets_parse_platforms(PUBLIC_COPTS ${PUBLIC_COPTS})
  _targets_parse_platforms(PRIVATE_COPTS ${PRIVATE_COPTS})
  if(PUBLIC_COPTS)
    target_compile_options(${args_TARGET} ${scope} ${PUBLIC_COPTS})
  endif()
  if(PRIVATE_COPTS AND NOT args_INTERFACE)
    target_compile_options(${args_TARGET} PRIVATE ${PRIVATE_COPTS})
  endif()

  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" LINKOPTS ${args_LINKOPTS})
  _targets_parse_platforms(PUBLIC_LINKOPTS ${PUBLIC_LINKOPTS})
  _targets_parse_platforms(PRIVATE_LINKOPTS ${PRIVATE_LINKOPTS})
  if(PUBLIC_LINKOPTS)
    target_link_options(${args_TARGET} ${scope} ${PUBLIC_LINKOPTS})
  endif()
  if(PRIVATE_LINKOPTS AND NOT args_INTERFACE)
    target_link_options(${args_TARGET} PRIVATE ${PRIVATE_LINKOPTS})
  endif()

  # Applied after this target's own COPTS: the Debug debug-info format injected here has to
  # be the last debug-info flag on the command line.
  if(NOT args_INTERFACE AND NOT args_NO_DEFAULT_FLAGS)
    _targets_apply_common_target_defaults(${args_TARGET})
  endif()
  if(args_NO_PIC)
    set_property(TARGET ${args_TARGET} PROPERTY POSITION_INDEPENDENT_CODE OFF)
  elseif(TARGETS_DEFAULT_POSITION_INDEPENDENT_CODE AND NOT args_NO_DEFAULT_FLAGS AND NOT args_INTERFACE)
    set_property(TARGET ${args_TARGET} PROPERTY POSITION_INDEPENDENT_CODE ON)
  endif()

  _targets_parse_access_specifier("cpp_target" "${args_TYPE}" DEPENDENCIES ${args_DEPENDENCIES})
  _targets_parse_platforms(PUBLIC_DEPENDENCIES ${PUBLIC_DEPENDENCIES})
  _targets_parse_platforms(PRIVATE_DEPENDENCIES ${PRIVATE_DEPENDENCIES})
  import_dependencies(${args_TARGET} "${PUBLIC_DEPENDENCIES}")
  import_dependencies(${args_TARGET} "${PRIVATE_DEPENDENCIES}")
  if(args_INTERFACE)
    foreach(key INCLUDES DEFINITIONS COMPILE_FEATURES COPTS LINKOPTS DEPENDENCIES)
      if(PRIVATE_${key})
        message(FATAL_ERROR "cpp_library: INTERFACE cannot use PRIVATE ${key}")
      endif()
    endforeach()
    target_link_libraries(${args_TARGET} INTERFACE ${PUBLIC_DEPENDENCIES})
  else()
    target_link_libraries(${args_TARGET} PUBLIC ${PUBLIC_DEPENDENCIES} PRIVATE ${PRIVATE_DEPENDENCIES})
  endif()
  targets_register("${args_TARGET}" "${args_TYPE}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_ALIAS "${alias}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_PUBLIC_HEADERS "${public_files}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ROOT "${args_HEADER_DIR}")
  if(args_EXPORT_HEADER)
    set_property(TARGET ${args_TARGET} PROPERTY TARGETS_EXPORT_HEADER "${_export_header_dir}/${_export_header_base}_export.h")
  endif()
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ONLY TRUE)
  if(has_translation_unit)
    set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ONLY FALSE)
  endif()

  if(args_TYPE STREQUAL "LIBRARY" AND NOT "${args_VERSION}" STREQUAL "")
    set_target_properties(${args_TARGET} PROPERTIES VERSION "${args_VERSION}")
    if(NOT "${args_SOVERSION}" STREQUAL "")
      set_target_properties(${args_TARGET} PROPERTIES SOVERSION "${args_SOVERSION}")
    endif()
  endif()

  if(args_TYPE STREQUAL "EXECUTABLE" AND args_WORKING_DIRECTORY)
    set_target_properties(
      ${args_TARGET}
      PROPERTIES
        VS_DEBUGGER_WORKING_DIRECTORY "${args_WORKING_DIRECTORY}"
    )
  endif()

  if(args_TYPE STREQUAL "EXECUTABLE" AND args_COMMAND_ARGUMENTS)
    set_target_properties(
      ${args_TARGET}
      PROPERTIES
        VS_DEBUGGER_COMMAND_ARGUMENTS "${args_COMMAND_ARGUMENTS}"
    )
  endif()

  # Stage runtime DLLs next to the executable so it launches from the build tree. On Windows the
  # DLL of a SHARED dependency must sit beside the .exe (or be on PATH), or the process cannot
  # start. $<TARGET_RUNTIME_DLLS> resolves the transitive set of dependency DLLs for us; the
  # copy runs after every build so newly rebuilt DLLs are refreshed. It requires CMake >= 3.21
  # (this project's floor is 3.20), so it is version guarded and simply omitted on older CMake.
  # The command name is chosen at generate time: with no runtime DLLs (e.g. only STATIC deps, or
  # a non-DLL platform where the list is always empty) it degrades to `cmake -E true`, avoiding
  # a `copy_if_different` invoked with no source files -- which is an error, not a no-op.
  # COMMAND_EXPAND_LISTS splits the semicolon-separated DLL list into individual arguments.
  if(args_TYPE STREQUAL "EXECUTABLE"
     AND TARGETS_STAGE_RUNTIME_DLLS
     AND NOT CMAKE_VERSION VERSION_LESS "3.21")
    add_custom_command(TARGET ${args_TARGET} POST_BUILD
      COMMAND "${CMAKE_COMMAND}" -E
        "$<IF:$<BOOL:$<TARGET_RUNTIME_DLLS:${args_TARGET}>>,copy_if_different,true>"
        "$<TARGET_RUNTIME_DLLS:${args_TARGET}>"
        "$<TARGET_FILE_DIR:${args_TARGET}>"
      COMMAND_EXPAND_LISTS
      VERBATIM)
  endif()

  # Refresh platform-filtered DATA even when the executable does not relink.
  if(args_DATA)
    _targets_stage_data(${args_TARGET} "${args_SOURCE_DIR}" ${args_DATA})
  endif()

  if(args_PRECOMPILE_HEADERS)
    target_precompile_headers(${args_TARGET} PRIVATE ${args_PRECOMPILE_HEADERS})
  endif()

  if(args_UNITY_BUILD)
    set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD ON)
    if(args_UNITY_BUILD_BATCH_SIZE)
      set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD_BATCH_SIZE ${args_UNITY_BUILD_BATCH_SIZE})
    else()
      set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD_BATCH_SIZE 16)
    endif()
  endif()

  # Apply the opt-in toolchain hygiene knobs last, so they layer on top of the target's own
  # compile/link options. Each is a no-op unless the caller opted in, so this changes nothing
  # for existing targets. Only the keywords the caller actually gave are forwarded: passing an
  # empty WARNINGS/SANITIZERS would trip CMP0174's dev warning in the common opt-out case, so
  # they are appended only when present.
  set(_hygiene_args TARGET ${args_TARGET})
  if(NOT "${args_WARNINGS}" STREQUAL "")
    list(APPEND _hygiene_args WARNINGS "${args_WARNINGS}")
  endif()
  if(args_SANITIZERS)
    list(APPEND _hygiene_args SANITIZERS ${args_SANITIZERS})
  endif()
  if(args_WERROR)
    list(APPEND _hygiene_args WERROR)
  endif()
  if(args_LTO)
    list(APPEND _hygiene_args LTO)
  endif()
  if(NOT args_INTERFACE)
    _targets_apply_toolchain_hygiene(${_hygiene_args})
  endif()

  # An absent FOLDER derives one from the enclosing project, matching the alias above.
  # Presence is tested with DEFINED rather than truthiness so an explicit but falsey-looking
  # folder name (e.g. "0" or "OFF") is honored instead of falling through to that default.
  if(DEFINED args_FOLDER)
    set_target_properties(${args_TARGET} PROPERTIES FOLDER "${args_FOLDER}")
  elseif(relative_path_from_root AND NOT relative_path_from_root MATCHES "^\\.\\.")
    set_target_properties(${args_TARGET} PROPERTIES FOLDER "${PROJECT_NAME}/${relative_path_from_root}")
  else()
    set_target_properties(${args_TARGET} PROPERTIES FOLDER "${PROJECT_NAME}")
  endif()

  # Apply additional user-supplied properties last, so they can override anything set
  # above.
  if(args_PROPERTIES)
    set_target_properties(${args_TARGET} PROPERTIES ${args_PROPERTIES})
  endif()

  # Naming a header to precompile declares it.
  foreach(entry IN LISTS args_PRECOMPILE_HEADERS)
    if(NOT entry MATCHES "[<>\"]")
      get_filename_component(entry "${entry}" ABSOLUTE)
      if(NOT entry IN_LIST private_files AND NOT entry IN_LIST public_files)
        list(APPEND private_files "${entry}")
      endif()
    endif()
  endforeach()
  # The include checks need to know what was declared for the other platforms as well.
  _targets_absolute_files(other_public "${args_HEADER_DIR}" ${PUBLIC_SOURCES_OTHER})
  _targets_absolute_files(other_private "${args_SOURCE_DIR}" ${PRIVATE_SOURCES_OTHER})
  set_target_properties("${args_TARGET}" PROPERTIES
    TARGETS_PRIVATE_FILES "${private_files}"
    TARGETS_SOURCE_ROOT "${args_SOURCE_DIR}"
    TARGETS_PUBLIC_DEPS "${PUBLIC_DEPENDENCIES}"
    TARGETS_PRIVATE_DEPS "${PRIVATE_DEPENDENCIES}"
    TARGETS_OTHER_PUBLIC "${other_public}"
    TARGETS_OTHER_PRIVATE "${other_private}"
    TARGETS_OTHER_DEPS "${PUBLIC_DEPENDENCIES_OTHER};${PRIVATE_DEPENDENCIES_OTHER}")
  _targets_check_inputs("${args_TARGET}")

  # Generate install/export rules when requested. The public-include wrapping above already made
  # the target export-safe and collected its header directories; this installs the artifact and
  # headers and, when an export set is named, adds the target to it and emits the package config
  # so downstream find_package(<Project>) resolves the namespaced target. The namespace matches
  # the build-tree alias derived above.
  if(_do_install)
    _targets_install_target(
      TARGET ${args_TARGET}
      EXPORT "${_export_set}"
      NAMESPACE "${namespace}"
    )
  endif()
endfunction()

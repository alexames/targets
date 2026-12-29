# The engine behind cpp_library(), cpp_binary() and cpp_test(): one function that turns a
# declarative target description into an ordinary CMake target, together with the
# argument-parsing helpers every rule in this package shares.

include_guard(GLOBAL)

# Report an empty value like a missing one. Without this, CMake would warn about the policy.
if(POLICY CMP0174)
  cmake_policy(SET CMP0174 NEW)
endif()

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
include("${_TARGETS_MODULE_DIR}/expressions.cmake")
include("${_TARGETS_MODULE_DIR}/project.cmake")
include("${_TARGETS_MODULE_DIR}/inputs.cmake")
include("${_TARGETS_MODULE_DIR}/resources.cmake")
include("${_TARGETS_MODULE_DIR}/rules.cmake")
include("${_TARGETS_MODULE_DIR}/genrule.cmake")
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
# given no value is only a warning.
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
      "misspelled keyword.${_hint}")
  endif()
  if(NOT "${MISSING}" STREQUAL "")
    string(REPLACE ";" ", " _missing "${MISSING}")
    message(WARNING "${RULE}: keyword(s) given with no values: ${_missing}.")
  endif()
endfunction()

# Split the values of an argument by visibility. This sets PUBLIC_<VAR_NAME> and
# PRIVATE_<VAR_NAME> in the caller's scope, BARE_<VAR_NAME> to the values ahead of the first
# keyword, and <VAR_NAME>_GROUPED to whether there is a keyword.
#
# CONTEXT opens a diagnostic and reads like "cpp_library: 'Core'". TYPE is LIBRARY or
# EXECUTABLE, and the values are the trailing arguments. Nothing links an executable, so all of
# its values are private and a keyword is an error.
#
# LITERAL makes a value of the next word, even of one that is spelled like a keyword. It stays
# in the list for the platform filter, which runs next and removes it.
function(_targets_split_access CONTEXT TYPE VAR_NAME)
  if("${ARGN}" STREQUAL "")
    foreach(name BARE PUBLIC PRIVATE)
      set(${name}_${VAR_NAME} "" PARENT_SCOPE)
    endforeach()
    set(${VAR_NAME}_GROUPED FALSE PARENT_SCOPE)
    return()
  endif()
  set(BARE "")
  set(PUBLIC "")
  set(PRIVATE "")
  set(grouped FALSE)
  set(literal FALSE)
  set(group BARE)
  if("${TYPE}" STREQUAL "EXECUTABLE")
    set(group PRIVATE)
  endif()
  foreach(value IN LISTS ARGN)
    if(NOT literal AND "${TYPE}" STREQUAL "EXECUTABLE"
       AND value MATCHES "^(PUBLIC|PRIVATE|INTERFACE)$")
      set(note "")
      if("${VAR_NAME}" STREQUAL "SOURCES" AND NOT value STREQUAL "PRIVATE")
        set(note " All files of an executable resolve against SOURCE_DIR.")
      endif()
      message(FATAL_ERROR
        "${CONTEXT} lists ${VAR_NAME} under ${value}. Nothing links an executable, so its lists "
        "take no visibility. Delete the keyword.${note}")
    elseif(NOT literal AND value MATCHES "^(PUBLIC|PRIVATE)$")
      set(grouped TRUE)
      set(group "${value}")
      continue()
    endif()
    list(APPEND ${group} "${value}")
    if(NOT literal AND value STREQUAL "LITERAL")
      set(literal TRUE)
    else()
      set(literal FALSE)
    endif()
  endforeach()
  foreach(name BARE PUBLIC PRIVATE)
    set(${name}_${VAR_NAME} "${${name}}" PARENT_SCOPE)
  endforeach()
  set(${VAR_NAME}_GROUPED "${grouped}" PARENT_SCOPE)
endfunction()

# Split the values of an argument into PUBLIC_<VAR_NAME> and PRIVATE_<VAR_NAME>, set in the
# caller's scope. The arguments are those of _targets_split_access(). A library has to say which
# of the two each value is.
function(_targets_parse_access_specifier CONTEXT TYPE VAR_NAME)
  _targets_split_access("${CONTEXT}" "${TYPE}" ${VAR_NAME} ${ARGN})
  if(NOT BARE_${VAR_NAME} STREQUAL "")
    message(FATAL_ERROR
      "${CONTEXT} lists ${VAR_NAME} ahead of the first PUBLIC or PRIVATE: ${BARE_${VAR_NAME}}. "
      "Put PUBLIC in front of what the consumers of the library need too, and PRIVATE in front "
      "of the rest.")
  endif()
  set(PUBLIC_${VAR_NAME} "${PUBLIC_${VAR_NAME}}" PARENT_SCOPE)
  set(PRIVATE_${VAR_NAME} "${PRIVATE_${VAR_NAME}}" PARENT_SCOPE)
endfunction()

# Report in OUT_VAR whether a compiler builds any of the trailing files: YES, NO, or MAYBE if the
# names do not tell. That is so for a genrule(), an object file and a generator expression.
function(_targets_compiles OUT_VAR)
  # A file of a language that the project does not enable counts, too, because CMake reports it.
  set(extensions c c++ cc cpp cxx cu m mm s asm)
  _targets_property(languages GLOBAL PROPERTY ENABLED_LANGUAGES)
  foreach(language IN LISTS languages)
    if(NOT language MATCHES "^(RC|ISPC)$")
      list(APPEND extensions ${CMAKE_${language}_SOURCE_FILE_EXTENSIONS})
    endif()
  endforeach()
  list(TRANSFORM extensions TOLOWER)
  set(result NO)
  foreach(entry IN LISTS ARGN)
    if(entry MATCHES "[$]<|(^|/)[^./]*$|[.](o|obj)$")
      set(result MAYBE)
    elseif(entry MATCHES "[.]([^./]+)$")
      string(TOLOWER "${CMAKE_MATCH_1}" extension)
      if(extension IN_LIST extensions)
        set(result YES)
        break()
      endif()
    endif()
  endforeach()
  set(${OUT_VAR} "${result}" PARENT_SCOPE)
endfunction()

# Report that a target spells its file lists the deprecated way. CONTEXT and TYPE are those of
# _targets_split_access(), and SPELLING names what the call wrote.
#
# Only the first such call of a configure is reported unless TARGETS_WARN_ALL_LEGACY_SOURCES
# is set. A global property carries the run-once state, which lives for one configure and so
# re-arms on the next.
function(_targets_warn_legacy_source_spelling CONTEXT TYPE SPELLING)
  set(remaining_hint "")
  if(NOT TARGETS_WARN_ALL_LEGACY_SOURCES)
    _targets_property(announced GLOBAL PROPERTY _TARGETS_LEGACY_SOURCES_ANNOUNCED)
    if(announced)
      return()
    endif()
    set_property(GLOBAL PROPERTY _TARGETS_LEGACY_SOURCES_ANNOUNCED ON)
    string(APPEND remaining_hint
      " Configure with -DTARGETS_WARN_ALL_LEGACY_SOURCES=ON to name every other call that"
      " still does.")
  endif()
  if("${TYPE}" STREQUAL "EXECUTABLE")
    set(advice "List them in SOURCES, which resolves against SOURCE_DIR.")
  else()
    string(CONCAT advice "Group them under SOURCES instead: PUBLIC entries resolve against "
      "HEADER_DIR and PRIVATE entries against SOURCE_DIR, which is what HEADERS and a bare "
      "SOURCES list already mean.")
  endif()
  message(DEPRECATION
    "${CONTEXT} declares its files with ${SPELLING}. ${advice} The old spelling still works and "
    "is scheduled for removal.${remaining_hint}")
endfunction()

# Resolve the relative entries of a file list against ROOT, and return the list in OUT_VAR.
#
# With a condition, as in $<$<CONFIG:Debug>:debug.cpp>, ROOT goes in front of the file. The whole
# is empty where the condition does not hold. What a target builds has a full path already.
function(_targets_absolute_files OUT_VAR ROOT)
  set(full "^[$]<TARGET_|[$]<TARGET_([A-Z_]+_)?(FILE|DIRS?|OBJECTS|DLLS):|[$]<.*[:,]([A-Za-z]:)?/")
  _targets_known_compiler(entries ${ARGN})
  _targets_split_conditions(entries ${entries})
  set(files "")
  foreach(entry IN LISTS entries)
    _targets_take_condition(entry)
    if(NOT entry MATCHES "${full}" AND NOT IS_ABSOLUTE "${entry}")
      set(rest "${before}${entry}")
      while(rest MATCHES "[$]<[^<>]*>")
        string(REPLACE "${CMAKE_MATCH_0}" "" rest "${rest}")
      endwhile()
      if("${rest}" STREQUAL "")
        # The whole can be empty. Alone, ROOT would stand for everything in it.
        set(entry "$<$<NOT:$<STREQUAL:${entry},>>:${ROOT}/${entry}>")
      else()
        set(entry "${ROOT}/${entry}")
      endif()
    endif()
    list(APPEND files "${before}${entry}${behind}")
  endforeach()
  set(${OUT_VAR} "${files}" PARENT_SCOPE)
endfunction()

# Report the folders in ARGN with full paths, also those in a condition, as in $<BUILD_INTERFACE:a;b>.
# Each expression is one entry. CMake itself completes one that starts with the name of a folder. The
# folders of an installed library are relative to its place.
function(_targets_absolute_folders OUT_VAR)
  _targets_whole_expressions(entries ${ARGN})
  set(folders "")
  foreach(entry IN LISTS entries)
    if(NOT entry MATCHES "[$]<")
      get_filename_component(entry "${entry}" ABSOLUTE)
    elseif(entry MATCHES "^[$]<" AND NOT entry MATCHES "[$]<INSTALL_INTERFACE:")
      # What follows a condition, or another folder, starts a folder. A drive has a colon behind it.
      # The end of a folder can also be the start of the next one, which takes a second round.
      foreach(round 1 2)
        string(REGEX REPLACE "(([$]<(BUILD(_LOCAL)?_INTERFACE|[01])|>):|;)([^$<>/:,;]+[/;>$])"
          "\\1${CMAKE_CURRENT_SOURCE_DIR}/\\5" entry "${entry}")
      endforeach()
    endif()
    string(REPLACE ";" "\\;" entry "${entry}")
    list(APPEND folders "${entry}")
  endforeach()
  set(${OUT_VAR} "${folders}" PARENT_SCOPE)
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
    # An IDE lists the files in a generator expression by their paths.
    if(file MATCHES "[$]<")
      if(NOT file MATCHES "[:,](([A-Za-z]:)?/[^<>,]+)>*$")
        continue()
      endif()
      set(file "${CMAKE_MATCH_1}")
    endif()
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
# Targets compile a copy in the build tree. The path of an object repeats that of a source which lies
# outside the project, and Windows does not open files whose path has more than 260 characters.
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
  file(READ "${dummy_file}" text)
  set(copy "${CMAKE_BINARY_DIR}/_targets/dummy.cpp")
  _targets_main_language(language)
  if(language STREQUAL "C")
    # A file of C++ can be empty, and one of C cannot.
    set(copy "${CMAKE_BINARY_DIR}/_targets/dummy.c")
    set(text "typedef int targets_placeholder;\n")
  endif()
  _targets_write_if_different("${copy}" "${text}")
  set(${OUT_VAR} "${copy}" PARENT_SCOPE)
endfunction()

# Stage a target's runtime DATA next to its built artifact so the program (or test) finds it at
# run time. DATA entries are runtime dependencies -- data files a binary or test reads while
# running -- mirroring Bazel's `data` attribute. Each entry is resolved relative to SOURCE_DIR
# (absolute paths are kept as-is); a directory is mirrored recursively into the output dir. A
# prerequisite does the work, so it also runs when only assets change. CONTEXT opens a message,
# TARGET is the target to stage for, SOURCE_DIR resolves relative entries, and the entries are
# the trailing arguments; an empty entry list is a no-op.
function(_targets_stage_data CONTEXT TARGET SOURCE_DIR)
  set(files "")
  set(dirs "")
  _targets_split_generators(paths generators
    "${CONTEXT}" DATA "${TARGET}" "${SOURCE_DIR}" ${ARGN})
  foreach(generator IN LISTS generators)
    _targets_property(folders TARGET "${generator}" PROPERTY TARGETS_GENERATED_DIRECTORIES)
    if(folders)
      list(APPEND dirs "${generator}")
    else()
      list(APPEND files "${generator}")
    endif()
  endforeach()
  _targets_absolute_files(paths "${SOURCE_DIR}" ${paths})
  foreach(path IN LISTS paths)
    # A directory is classified only when it exists at configure time; a not-yet-generated
    # entry is treated as a file and copied at build time (when it should exist).
    if(IS_DIRECTORY "${path}")
      list(APPEND dirs "${path}")
    else()
      list(APPEND files "${path}")
    endif()
  endforeach()

  # Apart, because a plain file costs an unchanged build less than a directory does.
  set(context "${CONTEXT}")
  set(item "${TARGET}")
  _targets_copy_resources("." "${files}" "")
  _targets_copy_resources("." "" "${dirs}")
endfunction()

# Take /Zi out of the Debug flags of the calling directory if each target there has an option for the
# format. For every file, cl would warn that /ZI takes its place (D9025).
function(_targets_leave_debug_format_to_targets)
  set(users "")
  _targets_property(items DIRECTORY PROPERTY BUILDSYSTEM_TARGETS)
  foreach(item IN LISTS items)
    get_target_property(type ${item} TYPE)
    if(NOT type MATCHES "^(UTILITY|INTERFACE_LIBRARY)$")
      _targets_property(chooses TARGET ${item} PROPERTY _targets_chooses_debug_format)
      # To hand a precompiled header on, CMake looks for /Zi in the flags.
      _targets_property(source TARGET ${item} PROPERTY PRECOMPILE_HEADERS_REUSE_FROM)
      if(NOT chooses OR source)
        return()
      endif()
      list(APPEND users ${item})
    endif()
  endforeach()
  foreach(language C CXX)
    string(REGEX REPLACE "(^| )[/-]Zi( |$)" " " ${language} "${CMAKE_${language}_FLAGS_DEBUG}")
    if(CMAKE_${language}_COMPILER_LOADED AND ${language} STREQUAL "${CMAKE_${language}_FLAGS_DEBUG}")
      return()
    endif()
  endforeach()
  set(CMAKE_C_FLAGS_DEBUG "${C}" PARENT_SCOPE)
  set(CMAKE_CXX_FLAGS_DEBUG "${CXX}" PARENT_SCOPE)
  set_target_properties(${users} PROPERTIES _targets_debug_format "/Zi")
endfunction()

# Replace /Zi and /ZI in the flags of the calling directory, except in the variables that match
# KEEP. CMake reads the flags when it generates, so this runs after everything in the directory.
function(_targets_replace_debug_flags KEEP)
  foreach(language C CXX)
    foreach(config "" ${CMAKE_BUILD_TYPE} ${CMAKE_CONFIGURATION_TYPES})
      string(TOUPPER "CMAKE_${language}_FLAGS_${config}" variable)
      string(REGEX REPLACE "_$" "" variable "${variable}")
      string(REGEX REPLACE "(^| )[/-]Z[iI]( |$)" "\\1/Z7\\2" flags "${${variable}}")
      if(NOT "${flags}" STREQUAL "${${variable}}" AND NOT variable MATCHES "${KEEP}")
        set(${variable} "${flags}" PARENT_SCOPE)
      endif()
    endforeach()
  endforeach()
endfunction()

# Compile TARGET with its debug information in the object files (/Z7). The linker still writes a
# .pdb for programs and DLLs. The caller has checked that the compiler is MSVC.
#
# /Zi and /ZI put the information in a .pdb that all files of a target share. ccache refuses to
# cache such a compile, and the object names a state of that file, which depends on the compiles
# before it. DEBUG_TOO is off for a target that keeps the format CMake gives Debug.
function(_targets_embed_debug_info TARGET DEBUG_TOO)
  set(format "$<$<CONFIG:Debug,RelWithDebInfo>:Embedded>")
  if(NOT DEBUG_TOO)
    set(format "$<$<CONFIG:Debug>:ProgramDatabase>$<$<CONFIG:RelWithDebInfo>:Embedded>")
  endif()
  # From 3.25 on and with CMP0141 NEW, the format is a target property, and this variable shows
  # that the property counts. A project that names its own format has decided this already.
  if(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT_DEFAULT AND NOT DEFINED CMAKE_MSVC_DEBUG_INFORMATION_FORMAT)
    set_target_properties(${TARGET} PROPERTIES MSVC_DEBUG_INFORMATION_FORMAT "${format}")
  endif()
  # Otherwise the format is one of the flags. Appending /Z7 would make cl warn about every file.
  # A deferred call reads variables when it runs, so it gets its argument as a literal.
  _targets_property(planned DIRECTORY PROPERTY _targets_replaces_debug_flags_${DEBUG_TOO})
  if(NOT planned)
    set_property(DIRECTORY PROPERTY _targets_replaces_debug_flags_${DEBUG_TOO} TRUE)
    if(DEBUG_TOO)
      cmake_language(DEFER CALL _targets_replace_debug_flags "^$")
    else()
      cmake_language(DEFER CALL _targets_replace_debug_flags "FLAGS(_DEBUG)?$")
    endif()
  endif()

  _targets_property(announced GLOBAL PROPERTY _TARGETS_MSVC_DEBUG_FORMAT_ANNOUNCED)
  if(DEBUG_TOO AND NOT announced)
    set_property(GLOBAL PROPERTY _TARGETS_MSVC_DEBUG_FORMAT_ANNOUNCED ON)
    message(STATUS
      "cpp_target: a compiler launcher is configured, so /Z7 replaces /Zi and /ZI. A cache cannot "
      "store the debug information that those write.")
  endif()
endfunction()

# Give TARGET the trailing headers to precompile, and report those that are files in OUT_VAR.
# Those who link a library choose their own, so the headers are private unless the call says
# otherwise. Relative names mean the same files as under SOURCES, or else those beside the
# CMakeLists.txt.
function(_targets_precompile_headers OUT_VAR CONTEXT TYPE TARGET SOURCE_DIR HEADER_DIR)
  _targets_split_access("${CONTEXT}" "${TYPE}" PRECOMPILE_HEADERS ${ARGN})
  set(files "")
  foreach(access BARE PUBLIC PRIVATE)
    _targets_pick_platforms(${access} PRECOMPILE_HEADERS)
    set(root "${SOURCE_DIR}")
    if(access STREQUAL "PUBLIC")
      set(root "${HEADER_DIR}")
    endif()
    _targets_whole_expressions(headers ${${access}_PRECOMPILE_HEADERS})
    foreach(header IN LISTS headers)
      if(header MATCHES "[$]<")
        _targets_expression_paths(paths "${header}")
        foreach(path IN LISTS paths)
          _targets_find_makers(makers "${path}")
          if(makers OR (EXISTS "${path}" AND NOT IS_DIRECTORY "${path}"))
            list(APPEND files "${path}")
          endif()
        endforeach()
      elseif(NOT header MATCHES "^[<\"]")
        get_filename_component(path "${header}" ABSOLUTE BASE_DIR "${root}")
        get_filename_component(header "${header}" ABSOLUTE)
        if(EXISTS "${path}" OR NOT EXISTS "${header}")
          set(header "${path}")
        endif()
        list(APPEND files "${header}")
      endif()
      target_precompile_headers(${TARGET} PRIVATE "${header}")
      if(access STREQUAL "PUBLIC")
        # CMake would write it into an installed package, with the path that it has here.
        string(REGEX REPLACE "^(<.*)>$" "\\1$<ANGLE-R>" header "${header}")
        target_precompile_headers(${TARGET} INTERFACE "$<BUILD_INTERFACE:${header}>")
      endif()
    endforeach()
  endforeach()
  set(${OUT_VAR} "${files}" PARENT_SCOPE)
endfunction()

# Apply the settings every compiled target this package creates carries, whatever rule created
# it. TARGET names an existing compiled target -- a static, shared, module or object library,
# or an executable.
#
# Every rule that creates a compiled target calls this; the common_target_defaults_coverage
# test fails a rule that does not.
#
# Call this after the target's own COPTS: a debug-info flag it injects must be the last one on
# the command line to take effect.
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
  _targets_setting(scan SCAN_FOR_MODULES OFF)
  if(NOT DEFINED CMAKE_CXX_SCAN_FOR_MODULES)
    if(NOT scan)
      set_target_properties(${TARGET} PROPERTIES CXX_SCAN_FOR_MODULES OFF)
    elseif(CMAKE_CXX_SCANDEP_SOURCE AND CMAKE_GENERATOR MATCHES "Ninja|Visual Studio")
      # Without a value, a policy of the project decides.
      set_target_properties(${TARGET} PROPERTIES CXX_SCAN_FOR_MODULES ON)
    endif()
  endif()

  _targets_setting(reproducible REPRODUCIBLE OFF)
  if(reproducible)
    _targets_make_reproducible(${TARGET})
  endif()

  # MSVC compiler and linker flags. Each is scoped to the configurations and architectures
  # where it is valid: /ZI de-optimizes Release and applies only to x86/x64, and /SAFESEH:NO
  # is meaningful only on the x86 linker.
  _targets_main_language(language)
  if(CMAKE_${language}_COMPILER_ID MATCHES "MSVC")
    # UTF-8 source and execution character sets: safe in every configuration and
    # on every architecture.
    target_compile_options(${TARGET} PRIVATE "$<$<COMPILE_LANGUAGE:C,CXX>:/utf-8>")

    # Edit-and-continue debug info (/ZI) is a Debug-only developer convenience. It
    # de-optimizes Release builds and is only valid on x86/x64, so it is gated to
    # Debug via a generator expression, skipped on ARM/ARM64, and can be disabled
    # entirely with EDIT_AND_CONTINUE OFF. A configured compiler launcher outranks the
    # setting, because no compiler cache accepts /ZI.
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
    #
    # Where the format is a target property, CMake takes care of the rest. Otherwise it hands a
    # precompiled header on to another target without the files that go with /ZI.
    _targets_setting(edit_and_continue EDIT_AND_CONTINUE ON)
    if(CMAKE_CXX_COMPILER_LAUNCHER)
      _targets_embed_debug_info(${TARGET} ON)
    elseif(reproducible)
      _targets_embed_debug_info(${TARGET} OFF)
    endif()
    if(NOT CMAKE_CXX_COMPILER_LAUNCHER
       AND edit_and_continue
       AND NOT CMAKE_${language}_COMPILER_ARCHITECTURE_ID MATCHES "^(ARM|ARM64|ARM64EC)$")
      set(per_config "$<TARGET_PROPERTY:INTERPROCEDURAL_OPTIMIZATION_DEBUG>")
      string(CONCAT whole_program
        "$<IF:$<STREQUAL:${per_config},>,"
        "$<BOOL:$<TARGET_PROPERTY:INTERPROCEDURAL_OPTIMIZATION>>,"
        "$<BOOL:${per_config}>>")
      if(NOT CMAKE_MSVC_DEBUG_INFORMATION_FORMAT_DEFAULT)
        string(CONCAT format
          "$<IF:$<OR:${whole_program},$<BOOL:$<TARGET_PROPERTY:TARGETS_SHARES_PCH>>>,"
          "$<TARGET_PROPERTY:_targets_debug_format>,/ZI>")
        target_compile_options(${TARGET} PRIVATE
          "$<$<AND:$<CONFIG:Debug>,$<COMPILE_LANGUAGE:C,CXX>>:${format}>")
        set_target_properties(${TARGET} PROPERTIES _targets_chooses_debug_format ON)
        _targets_property(planned DIRECTORY PROPERTY _targets_leaves_debug_format)
        if(NOT planned)
          set_property(DIRECTORY PROPERTY _targets_leaves_debug_format TRUE)
          cmake_language(DEFER CALL _targets_leave_debug_format_to_targets)
        endif()
      elseif(NOT DEFINED CMAKE_MSVC_DEBUG_INFORMATION_FORMAT)
        get_target_property(format ${TARGET} MSVC_DEBUG_INFORMATION_FORMAT)
        if(NOT format)
          set(format "${CMAKE_MSVC_DEBUG_INFORMATION_FORMAT_DEFAULT}")
        endif()
        set_target_properties(${TARGET} PROPERTIES MSVC_DEBUG_INFORMATION_FORMAT
          "$<IF:$<AND:$<CONFIG:Debug>,$<NOT:${whole_program}>>,EditAndContinue,${format}>")
      endif()
    endif()

    # /SAFESEH:NO only affects the x86 (32-bit) linker: it is a silent no-op on x64,
    # invalid on ARM64, and ignored on static libraries (which are archived, not
    # linked). Restrict it to x86 linked images: executables, shared and module libraries.
    if(CMAKE_${language}_COMPILER_ARCHITECTURE_ID STREQUAL "X86"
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
# library is STATIC unless SHARED, OBJECT or INTERFACE is given. Any other target with no
# compilable file of its own is given the shipped placeholder translation unit, so only INTERFACE
# makes a library that compiles nothing.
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
  set(type "")
  if(ARGV0 STREQUAL "TYPE")
    set(type "${ARGV1}")
  endif()
  _targets_parse_cpp_rule(0 "${type}" "" "" "")
  _targets_add_cpp_target(cpp_target)
endfunction()

# Read the arguments of the calling function, one of the rules, into args_<KEYWORD>. The first
# START arguments are not part of them. TYPE is what the rule makes, and OWN_OPTIONS, OWN_VALUES
# and OWN_LISTS are the keywords that only this rule knows.
#
# The rules do not pass their arguments on in a call. That would lose empty values and take lists
# apart, which PROPERTIES needs.
macro(_targets_parse_cpp_rule START TYPE OWN_OPTIONS OWN_VALUES OWN_LISTS)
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
    WORKING_DIRECTORY         # Debugger working directory (default: that of the executable)
    COMMAND_ARGUMENTS         # Debugger command arguments (executables only)
    CXX_STANDARD              # C++ standard (default: 23)
    VERSION                   # Semantic version, e.g. "1.2.3" (libraries only)
    SOVERSION                 # ABI version (libraries only)
    UNITY_BUILD_BATCH_SIZE    # Files per unity chunk (default: 16)
    NAMESPACE_ROOT            # Root for namespace generation (default: PROJECT_SOURCE_DIR/Source)
    WARNINGS                  # Opt-in warning level: off | default | strict
  )
  set(multi_value_args
    # SOURCES, INCLUDES, DEFINITIONS, DEPENDENCIES, COPTS, LINKOPTS and COMPILE_FEATURES take
    # PUBLIC and PRIVATE on a library, and a plain list on an executable.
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
    if(NOT "${TYPE}" STREQUAL "EXECUTABLE")
      list(APPEND options INTERFACE OBJECT)
    endif()
    list(APPEND multi_value_args COMPILE_FEATURES)
  endif()
  set(lists ${multi_value_args} ${OWN_LISTS})
  set(keywords ${options} ${OWN_OPTIONS} ${one_value_args} ${OWN_VALUES} ${lists})
  cmake_parse_arguments(PARSE_ARGV ${START} args
    "${options};${OWN_OPTIONS}"
    "${one_value_args};${OWN_VALUES}"
    "${multi_value_args};${OWN_LISTS}")
  if(NOT args_TYPE)
    set(args_TYPE "${TYPE}")
  endif()

  # Everywhere else an empty value means nothing, and a list in quotes means its elements. A list
  # can be empty, because the variable in it can be.
  if(args_KEYWORDS_MISSING_VALUES)
    list(REMOVE_ITEM args_KEYWORDS_MISSING_VALUES ${multi_value_args} ${OWN_LISTS})
  endif()
  foreach(key ${one_value_args} ${OWN_VALUES})
    if(DEFINED args_${key} AND "${args_${key}}" STREQUAL "")
      unset(args_${key})
      list(APPEND args_KEYWORDS_MISSING_VALUES ${key})
    endif()
  endforeach()
  list(REMOVE_DUPLICATES args_KEYWORDS_MISSING_VALUES)
  foreach(key ${multi_value_args})
    if(DEFINED args_${key} AND NOT key STREQUAL "PROPERTIES")
      set(args_${key} ${args_${key}})
    endif()
  endforeach()
endmacro()

# Create the target that args_<KEYWORD> in the calling function describe. Diagnostics name RULE,
# which is what the project calls.
function(_targets_add_cpp_target rule)
  set(context "${rule}: '${args_TARGET}'")
  _targets_pick_platforms(args SANITIZERS)

  if(args_INTERFACE AND args_UNPARSED_ARGUMENTS)
    list(GET args_UNPARSED_ARGUMENTS 0 value)
    message(FATAL_ERROR
      "${context} has '${value}' after INTERFACE, which stands alone and makes a library that "
      "compiles nothing. Write PUBLIC for what those who link the library get.")
  endif()
  if("${args_TYPE}" STREQUAL "EXECUTABLE")
    # The parser knows these, so that each has a message of its own.
    list(REMOVE_ITEM keywords STATIC SHARED EXPORT_HEADER WINDOWS_EXPORT_ALL_SYMBOLS HEADERS
      HEADER_DIR SOVERSION)
  endif()
  if(NOT rule STREQUAL "cpp_target")
    list(REMOVE_ITEM keywords TYPE)
  endif()
  _targets_check_args("${rule}"
    "${args_UNPARSED_ARGUMENTS}"
    "${args_KEYWORDS_MISSING_VALUES}"
    ${keywords})
  _targets_check_spelling("${context}" args "${keywords}" ${lists})
  _targets_check_new_target("${args_TARGET}")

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
  if("${args_TARGET}" STREQUAL "")
    message(FATAL_ERROR "${rule}: TARGET argument is required")
  endif()

  # Fill in what the project sets with targets_configure(). An interface library compiles
  # nothing, so there is nothing for the options to apply to.
  set(project_options ON)
  if(args_NO_DEFAULT_FLAGS OR args_INTERFACE)
    set(project_options OFF)
  endif()
  foreach(key CXX_STANDARD WARNINGS WERROR)
    if(args_INTERFACE AND args_${key})
      message(WARNING
        "${context} is an INTERFACE library, which compiles nothing, so ${key} has no effect. To ask "
        "those who link it for a standard, write COMPILE_FEATURES PUBLIC cxx_std_20.")
    endif()
  endforeach()
  if(project_options)
    foreach(key WARNINGS SANITIZERS)
      if(NOT DEFINED args_${key})
        _targets_setting(args_${key} ${key})
      endif()
    endforeach()
  endif()
  # Nothing at all leaves the choice to CMake, which has variables for both of them.
  foreach(key WERROR LTO)
    if(args_NO_${key})
      set(args_${key} OFF)
    elseif(NOT args_${key})
      set(args_${key} "")
      if(project_options)
        _targets_setting(args_${key} ${key})
      endif()
    endif()
  endforeach()
  # Before the target exists, so that a misspelled level is reported against the call.
  _targets_validate_warnings("${rule}" "${args_WARNINGS}")

  # EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS are two mutually exclusive strategies for
  # exporting a SHARED library's symbols: the former annotates the public API with generated
  # __declspec/visibility macros, the latter auto-exports every symbol. Combining them is
  # contradictory (and on MSVC provokes duplicate-export warnings), so reject it up front.
  if(args_EXPORT_HEADER AND args_WINDOWS_EXPORT_ALL_SYMBOLS)
    message(FATAL_ERROR
      "${rule}: EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS are mutually exclusive "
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

  get_filename_component(args_SOURCE_DIR "${args_SOURCE_DIR}" ABSOLUTE
    BASE_DIR "${CMAKE_CURRENT_LIST_DIR}")
  if(NOT args_HEADER_DIR)
    _targets_setting(args_HEADER_DIR HEADER_DIR Include)
  endif()
  get_filename_component(args_HEADER_DIR "${args_HEADER_DIR}" ABSOLUTE
    BASE_DIR "${CMAKE_CURRENT_LIST_DIR}")

  if(NOT args_CXX_STANDARD)
    _targets_setting(args_CXX_STANDARD CXX_STANDARD "${CMAKE_CXX_STANDARD}")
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
  get_filename_component(args_NAMESPACE_ROOT "${args_NAMESPACE_ROOT}" ABSOLUTE
    BASE_DIR "${CMAKE_CURRENT_LIST_DIR}")

  # Whether HEADERS was given any values. _targets_parse_platforms below defines the
  # variable whether or not the caller passed the keyword, so this has to be read first.
  set(headers_given FALSE)
  if(DEFINED args_HEADERS)
    set(headers_given TRUE)
  endif()

  # Split the file lists by visibility. PUBLIC entries are the target's interface and
  # resolve against HEADER_DIR; PRIVATE entries are its implementation and resolve against
  # SOURCE_DIR. An executable lists all its files without a keyword, and they are private.
  # A library still accepts such a list, the deprecated spelling of an entirely private one,
  # and every rule accepts HEADERS, the deprecated spelling of the public group.
  _targets_split_access("${context}" "${args_TYPE}" SOURCES ${args_SOURCES})
  if(SOURCES_GROUPED AND NOT BARE_SOURCES STREQUAL "")
    message(FATAL_ERROR
      "${context} lists SOURCES ahead of the first PUBLIC or PRIVATE: ${BARE_SOURCES}. Put "
      "PUBLIC in front of the headers that consumers include, which resolve against HEADER_DIR, "
      "and PRIVATE in front of the rest, which resolves against SOURCE_DIR.")
  endif()

  # One library call cannot use both spellings for its public files: the grouped SOURCES and
  # HEADERS describe the same list, and nothing in the call says which the author meant to
  # keep.
  if(SOURCES_GROUPED AND headers_given)
    message(FATAL_ERROR
      "${context} groups SOURCES under PUBLIC/PRIVATE and also passes HEADERS, which are two "
      "spellings of the same public file list. Move the HEADERS entries under SOURCES PUBLIC "
      "-- they resolve against HEADER_DIR either way.")
  endif()

  set(legacy_spelling "")
  if(NOT BARE_SOURCES STREQUAL "")
    set(PRIVATE_SOURCES "${BARE_SOURCES}")
    list(APPEND legacy_spelling "a bare SOURCES list")
  endif()
  if(headers_given)
    list(APPEND legacy_spelling "HEADERS")
  endif()
  if(legacy_spelling)
    string(REPLACE ";" " and " legacy_spelling "${legacy_spelling}")
    _targets_warn_legacy_source_spelling("${context}" "${args_TYPE}" "${legacy_spelling}")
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

  # A genrule() can stand for the files that it makes. Its headers are as visible as its entry.
  # The rest is compiled here whatever the visibility, and so private.
  _targets_split_generators(PUBLIC_SOURCES public_rules
    "${context}" SOURCES "${args_TARGET}" "${args_HEADER_DIR}" ${PUBLIC_SOURCES})
  _targets_split_generators(PRIVATE_SOURCES private_rules
    "${context}" SOURCES "${args_TARGET}" "${args_SOURCE_DIR}" ${PRIVATE_SOURCES})
  _targets_generated_sources(PUBLIC_MADE "${context}" ${public_rules})
  _targets_generated_sources(PRIVATE_MADE "${context}" ${private_rules})

  _targets_absolute_files(private_files "${args_SOURCE_DIR}" ${PRIVATE_SOURCES})
  list(APPEND private_files ${PUBLIC_MADE_SOURCES} ${PRIVATE_MADE_SOURCES} ${PRIVATE_MADE_HEADERS})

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
  list(APPEND public_files ${PUBLIC_MADE_HEADERS})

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
    set(declared "${args_SOURCES}")
    list(REMOVE_ITEM declared
      PUBLIC PRIVATE LITERAL WINDOWS LINUX MACOS ANDROID EMSCRIPTEN DEFAULT)
    _targets_compiles(compiles ${declared})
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
    if(NOT _offers_consumers_something AND NOT compiles)
      message(FATAL_ERROR
        "${rule}: library '${args_TARGET}' offers consumers nothing. It declares no "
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
        "${rule}: STATIC and SHARED cannot both be specified for a library; choose "
        "one (a library defaults to STATIC when neither is given).")
    endif()
    if((args_INTERFACE OR args_OBJECT) AND (args_SHARED OR args_STATIC OR args_EXPORT_HEADER OR args_WINDOWS_EXPORT_ALL_SYMBOLS OR (args_INTERFACE AND args_OBJECT)))
      message(FATAL_ERROR
        "${context} can only be one of INTERFACE, OBJECT, SHARED and STATIC. EXPORT_HEADER and "
        "WINDOWS_EXPORT_ALL_SYMBOLS are for the last two.")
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
    # A private header supplies no translation unit, so it does not stand in for one. The
    # placeholder does no harm beside a file that may compile.
    _targets_compiles(compiles ${private_files})
    if(args_INTERFACE)
      _targets_compiles(lost ${public_files})
      if(private_files OR lost STREQUAL "YES")
        message(FATAL_ERROR
          "${context} is an INTERFACE library, which compiles nothing. Its SOURCES can only be "
          "PUBLIC headers.")
      endif()
      foreach(key PRECOMPILE_HEADERS UNITY_BUILD DATA LTO SANITIZERS)
        if(args_${key})
          message(FATAL_ERROR
            "${context} is an INTERFACE library, which compiles nothing, so it cannot have ${key}.")
        endif()
      endforeach()
    endif()
    if(NOT compiles STREQUAL "YES" AND NOT args_INTERFACE)
      _targets_dummy_source(dummy_file)
      list(APPEND private_files "${dummy_file}")
      source_group("CMake Rules" FILES "${dummy_file}")
    endif()
    add_library(${args_TARGET} ${library_type} ${private_files} ${public_files})
  elseif(args_TYPE STREQUAL "EXECUTABLE")
    if(args_STATIC OR args_SHARED OR args_OBJECT OR args_INTERFACE)
      message(FATAL_ERROR "${context} is an executable, which cannot be marked STATIC or SHARED.")
    endif()
    # Symbol-export controls describe a library's ABI; an executable exports nothing, so reject
    # them rather than silently ignoring a misplaced flag.
    if(args_EXPORT_HEADER OR args_WINDOWS_EXPORT_ALL_SYMBOLS)
      message(FATAL_ERROR
        "${rule}: EXPORT_HEADER and WINDOWS_EXPORT_ALL_SYMBOLS apply only to libraries, "
        "not executables.")
    endif()
    # An executable with no private files still needs a translation unit to configure, and
    # gets the same placeholder a library with nothing to compile does.
    _targets_compiles(compiles ${private_files})
    if(NOT compiles STREQUAL "YES")
      _targets_dummy_source(dummy_file)
      list(APPEND private_files "${dummy_file}")
      source_group("CMake Rules" FILES "${dummy_file}")
    endif()
    add_executable(${args_TARGET} ${private_files} ${public_files})
  else()
    message(FATAL_ERROR "cpp_target: Invalid TYPE '${args_TYPE}'. Must be LIBRARY or EXECUTABLE")
  endif()
  # A file of a rule can also be listed by its path.
  _targets_find_makers(rules ${public_files} ${private_files})
  list(REMOVE_ITEM rules "${args_TARGET}")
  list(APPEND rules ${public_rules} ${private_rules})
  if(rules)
    add_dependencies(${args_TARGET} ${rules})
  endif()

  set(relative_path_from_root "")
  if(EXISTS "${args_NAMESPACE_ROOT}")
    file(RELATIVE_PATH relative_path_from_root "${args_NAMESPACE_ROOT}" "${CMAKE_CURRENT_LIST_DIR}")
    if(relative_path_from_root MATCHES "^([.][.](/|$)|[A-Za-z]:)")
      set(relative_path_from_root "")  # A directory elsewhere adds nothing to the label.
    endif()
  endif()

  # The namespace root is the *enclosing* project (PROJECT_NAME) rather than the top-level
  # one (CMAKE_PROJECT_NAME), so a library keeps its alias when it is embedded via
  # add_subdirectory/FetchContent: a target in project(Sub)'s Source/Core is Sub::Core::Lib
  # both standalone and under project(Super), and references to it go on resolving.
  set(default_folder "${PROJECT_NAME}")
  if(NOT "${relative_path_from_root}" STREQUAL "")
    string(APPEND default_folder "/${relative_path_from_root}")
  endif()

  string(REPLACE "/" "::" namespace "${default_folder}")
  set(alias "${namespace}::${args_TARGET}")
  if(relative_path_from_root MATCHES "[^A-Za-z0-9_.+/-]")
    message(FATAL_ERROR
      "${context} gets its label from the folders below ${args_NAMESPACE_ROOT}, but CMake allows no "
      "target that is called ${alias}. Rename the folder, or set NAMESPACE_ROOT to it.")
  endif()

  if(args_TYPE STREQUAL "EXECUTABLE")
    add_executable(${alias} ALIAS ${args_TARGET})
  else()
    add_library(${alias} ALIAS ${args_TARGET})
  endif()

  _targets_parse_access_specifier("${context}" "${args_TYPE}" INCLUDES ${args_INCLUDES})
  _targets_parse_platforms(PUBLIC_INCLUDES ${PUBLIC_INCLUDES})
  _targets_parse_platforms(PRIVATE_INCLUDES ${PRIVATE_INCLUDES})

  # Generate an export header for a SHARED library so its public symbols are actually exported.
  # On Windows/MSVC a SHARED library with no __declspec(dllexport) produces an empty import
  # library and consumers fail to link; GenerateExportHeader writes a <target>_export.h defining
  # a <TARGET>_EXPORT macro that expands to the right dllexport/dllimport (and, on GCC/Clang,
  # visibility) attribute for the current build. CXX_VISIBILITY_PRESET hidden +
  # VISIBILITY_INLINES_HIDDEN give non-Windows toolchains the same "nothing exported unless
  # annotated" behavior MSVC has by default, so the macro is meaningful everywhere. The
  # generated header's directory is added to the target's PUBLIC includes, and an installation
  # holds <target>_export.h beside the other public headers.
  if(args_EXPORT_HEADER AND args_TYPE STREQUAL "LIBRARY")
    include(GenerateExportHeader)
    set(_export_header_dir "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}.export")
    string(TOLOWER "${args_TARGET}" _export_header_base)
    generate_export_header(${args_TARGET}
      EXPORT_FILE_NAME "${_export_header_dir}/${_export_header_base}_export.h")
    set_target_properties(${args_TARGET} PROPERTIES
      CXX_VISIBILITY_PRESET hidden
      VISIBILITY_INLINES_HIDDEN ON)
    list(APPEND PUBLIC_INCLUDES "$<BUILD_INTERFACE:${_export_header_dir}>")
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
  # checks reject whatever else it holds. Without them, both directories are open.
  _targets_checks_includes(include_checks)
  set(_public_include_entries "")
  _targets_serves_headers(serves_public "${args_HEADER_DIR}" ${public_files})
  if(serves_public OR (NOT include_checks AND IS_DIRECTORY "${args_HEADER_DIR}"))
    list(APPEND _public_include_entries "$<BUILD_INTERFACE:${args_HEADER_DIR}>")
  endif()
  foreach(dir IN LISTS PUBLIC_MADE_ROOTS)
    list(APPEND _public_include_entries "$<BUILD_INTERFACE:${dir}>")
  endforeach()
  _targets_absolute_folders(folders ${PUBLIC_INCLUDES})
  set(included "")
  foreach(dir IN LISTS _public_include_entries folders)
    if("${dir}" STREQUAL "${args_HEADER_DIR}")
      # A project that installs the library by itself finds the headers elsewhere.
      set(dir "$<BUILD_INTERFACE:${dir}>")
    endif()
    if(NOT "${dir}" IN_LIST included)
      target_include_directories(${args_TARGET} ${scope} "${dir}")
      string(REPLACE ";" "\\;" dir "${dir}")
      list(APPEND included "${dir}")
    endif()
  endforeach()
  if(NOT args_INTERFACE)
    _targets_serves_headers(serves_private "${args_SOURCE_DIR}" ${private_files})
    if(serves_private OR NOT include_checks)
      target_include_directories(${args_TARGET} PRIVATE "${args_SOURCE_DIR}")
    endif()
    _targets_absolute_folders(folders ${PRIVATE_INCLUDES})
    foreach(dir IN LISTS PRIVATE_MADE_ROOTS folders)
      target_include_directories(${args_TARGET} PRIVATE "${dir}")
    endforeach()
  endif()
  _targets_parse_access_specifier("${context}" "${args_TYPE}" COMPILE_FEATURES ${args_COMPILE_FEATURES})
  foreach(access PUBLIC PRIVATE)
    _targets_parse_platforms(${access}_COMPILE_FEATURES ${${access}_COMPILE_FEATURES})
  endforeach()
  if(PUBLIC_COMPILE_FEATURES)
    target_compile_features(${args_TARGET} ${scope} ${PUBLIC_COMPILE_FEATURES})
  endif()
  if(PRIVATE_COMPILE_FEATURES AND NOT args_INTERFACE)
    target_compile_features(${args_TARGET} PRIVATE ${PRIVATE_COMPILE_FEATURES})
  endif()

  set_property(TARGET ${args_TARGET} PROPERTY CXX_STANDARD ${args_CXX_STANDARD})
  # CMake has initialized these from the variables that the project defines.
  if(NOT DEFINED CMAKE_CXX_STANDARD_REQUIRED)
    set_property(TARGET ${args_TARGET} PROPERTY CXX_STANDARD_REQUIRED ON)
  endif()
  if(NOT DEFINED CMAKE_CXX_EXTENSIONS)
    set_property(TARGET ${args_TARGET} PROPERTY CXX_EXTENSIONS OFF)
  endif()

  # The settings for warnings, sanitizers and LTO come first, so that COPTS can make exceptions, such
  # as -Wno-unused-parameter. Only the keywords the caller actually gave are forwarded: passing an
  # empty WARNINGS/SANITIZERS would trip CMP0174's dev warning in the common opt-out case, so
  # they are appended only when present.
  set(_hygiene_args TARGET ${args_TARGET} CONTEXT "${context}")
  if(NOT "${args_WARNINGS}" STREQUAL "")
    list(APPEND _hygiene_args WARNINGS "${args_WARNINGS}")
  endif()
  if(args_SANITIZERS)
    list(APPEND _hygiene_args SANITIZERS ${args_SANITIZERS})
  endif()
  foreach(key WERROR LTO)
    if(NOT "${args_${key}}" STREQUAL "")
      list(APPEND _hygiene_args ${key} "${args_${key}}")
    endif()
  endforeach()
  if(NOT args_INTERFACE)
    _targets_apply_toolchain_hygiene(${_hygiene_args})
  endif()

  # The options of the project precede those of the target, which can override them.
  if(project_options)
    foreach(key DEFINITIONS COPTS LINKOPTS)
      _targets_setting(project_${key} ${key})
    endforeach()
    target_compile_definitions(${args_TARGET} PRIVATE ${project_DEFINITIONS})
    target_compile_options(${args_TARGET} PRIVATE ${project_COPTS})
    target_link_options(${args_TARGET} PRIVATE ${project_LINKOPTS})
  endif()

  _targets_parse_access_specifier("${context}" "${args_TYPE}" DEFINITIONS ${args_DEFINITIONS})
  _targets_parse_platforms(PUBLIC_DEFINITIONS ${PUBLIC_DEFINITIONS})
  _targets_parse_platforms(PRIVATE_DEFINITIONS ${PRIVATE_DEFINITIONS})
  foreach(access PUBLIC PRIVATE)
    # target_compile_definitions() would take a macro of this name for its own keyword.
    list(TRANSFORM ${access}_DEFINITIONS REPLACE "^(PUBLIC|PRIVATE|INTERFACE)$" "-D\\1")
  endforeach()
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
  if(NOT "${PRIVATE_DEFINITIONS}" STREQUAL "" AND NOT args_INTERFACE)
    target_compile_definitions(${args_TARGET} PRIVATE ${PRIVATE_DEFINITIONS})
  endif()
  _targets_parse_access_specifier("${context}" "${args_TYPE}" COPTS ${args_COPTS})
  _targets_parse_platforms(PUBLIC_COPTS ${PUBLIC_COPTS})
  _targets_parse_platforms(PRIVATE_COPTS ${PRIVATE_COPTS})
  if(PUBLIC_COPTS)
    target_compile_options(${args_TARGET} ${scope} ${PUBLIC_COPTS})
  endif()
  if(PRIVATE_COPTS AND NOT args_INTERFACE)
    target_compile_options(${args_TARGET} PRIVATE ${PRIVATE_COPTS})
  endif()

  _targets_parse_access_specifier("${context}" "${args_TYPE}" LINKOPTS ${args_LINKOPTS})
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
  set(position_independent "")
  if(args_NO_PIC)
    set(position_independent OFF)
  elseif(project_options)
    _targets_setting(position_independent POSITION_INDEPENDENT_CODE)
  endif()
  if(NOT position_independent STREQUAL "")
    set_property(TARGET ${args_TARGET} PROPERTY POSITION_INDEPENDENT_CODE ${position_independent})
  endif()

  _targets_parse_access_specifier("${context}" "${args_TYPE}" DEPENDENCIES ${args_DEPENDENCIES})
  _targets_parse_platforms(PUBLIC_DEPENDENCIES ${PUBLIC_DEPENDENCIES})
  _targets_parse_platforms(PRIVATE_DEPENDENCIES ${PRIVATE_DEPENDENCIES})
  import_dependencies(${args_TARGET} "${PUBLIC_DEPENDENCIES}")
  import_dependencies(${args_TARGET} "${PRIVATE_DEPENDENCIES}")
  # CMake 3.20 would link one piece of an expression after the other.
  _targets_whole_expressions(public_deps ${PUBLIC_DEPENDENCIES})
  _targets_whole_expressions(private_deps ${PRIVATE_DEPENDENCIES})
  foreach(dep IN LISTS public_deps private_deps)
    _targets_find_generator(generator "${args_TARGET}" "${dep}" "")
    if(generator)
      message(FATAL_ERROR
        "${context} lists ${dep} under DEPENDENCIES, which makes files and no library. Put it "
        "under SOURCES to compile and include them, or under DATA to have them at run time.")
    endif()
  endforeach()
  if(args_INTERFACE)
    foreach(key INCLUDES DEFINITIONS COMPILE_FEATURES COPTS LINKOPTS DEPENDENCIES)
      if(PRIVATE_${key})
        message(FATAL_ERROR
          "${context} is an INTERFACE library, which compiles nothing, so its ${key} can only be "
          "PUBLIC.")
      endif()
    endforeach()
    target_link_libraries(${args_TARGET} INTERFACE ${public_deps})
  else()
    target_link_libraries(${args_TARGET} PUBLIC ${public_deps} PRIVATE ${private_deps})
  endif()
  targets_register("${args_TARGET}" "${args_TYPE}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_ALIAS "${alias}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_PUBLIC_HEADERS "${public_files}")
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ROOT "${args_HEADER_DIR}")
  if(args_EXPORT_HEADER)
    set_property(TARGET ${args_TARGET} PROPERTY TARGETS_EXPORT_HEADER "${_export_header_dir}/${_export_header_base}_export.h")
  endif()
  set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ONLY TRUE)
  if(compiles)
    set_property(TARGET ${args_TARGET} PROPERTY TARGETS_HEADER_ONLY FALSE)
  endif()

  if(args_TYPE STREQUAL "LIBRARY")
    foreach(key VERSION SOVERSION)
      if(NOT "${args_${key}}" STREQUAL "")
        set_property(TARGET ${args_TARGET} PROPERTY ${key} "${args_${key}}")
      endif()
    endforeach()
  endif()

  if(args_TYPE STREQUAL "EXECUTABLE")
    # Start where the DATA is, as other IDEs do.
    set(folder "$<TARGET_FILE_DIR:${args_TARGET}>")
    if(NOT "${args_WORKING_DIRECTORY}" STREQUAL "")
      _targets_working_folder(folder "${args_WORKING_DIRECTORY}")
    endif()
    set_property(TARGET ${args_TARGET} PROPERTY VS_DEBUGGER_WORKING_DIRECTORY "${folder}")
  endif()

  if(args_TYPE STREQUAL "EXECUTABLE" AND NOT "${args_COMMAND_ARGUMENTS}" STREQUAL "")
    set_target_properties(
      ${args_TARGET}
      PROPERTIES
        VS_DEBUGGER_COMMAND_ARGUMENTS "${args_COMMAND_ARGUMENTS}"
    )
  endif()

  # Copy the DLLs that a program needs beside it after linking, or it could not start. A program
  # without any runs "cmake -E true" instead. The list expands to nothing where the condition does
  # not hold, and COMMAND_EXPAND_LISTS leaves empty arguments out. CMake knows the DLLs since 3.21.
  _targets_setting(stage_runtime_dlls STAGE_RUNTIME_DLLS ON)
  if(args_TYPE STREQUAL "EXECUTABLE" AND WIN32 AND stage_runtime_dlls
     AND NOT CMAKE_VERSION VERSION_LESS "3.21")
    set(dlls "$<TARGET_RUNTIME_DLLS:${args_TARGET}>")
    set(some "$<BOOL:${dlls}>")
    set(none "$<NOT:${some}>")
    _targets_python(python)
    add_custom_command(TARGET ${args_TARGET} POST_BUILD
      COMMAND "$<${none}:${CMAKE_COMMAND};-E;true>" "$<${some}:${python};-I;-S;-B>"
        "$<${some}:${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/stage_files.py>"
        "$<${some}:--into;$<TARGET_FILE_DIR:${args_TARGET}>>" "${dlls}"
      COMMAND_EXPAND_LISTS
      VERBATIM)
  endif()
  if(args_SHARED)
    _targets_relink_users(${args_TARGET})
  endif()

  # Refresh platform-filtered DATA even when the executable does not relink.
  if(NOT "${args_DATA}" STREQUAL "")
    _targets_stage_data("${context}" ${args_TARGET} "${args_SOURCE_DIR}" ${args_DATA})
  endif()

  _targets_precompile_headers(precompiled "${context}" "${args_TYPE}" "${args_TARGET}"
    "${args_SOURCE_DIR}" "${args_HEADER_DIR}" ${args_PRECOMPILE_HEADERS})

  if(args_UNITY_BUILD)
    set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD ON)
    if(args_UNITY_BUILD_BATCH_SIZE)
      set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD_BATCH_SIZE ${args_UNITY_BUILD_BATCH_SIZE})
    else()
      set_target_properties(${args_TARGET} PROPERTIES UNITY_BUILD_BATCH_SIZE 16)
    endif()
  endif()

  # An absent FOLDER derives one from the enclosing project, matching the alias above.
  # Presence is tested with DEFINED rather than truthiness so an explicit but falsey-looking
  # folder name (e.g. "0" or "OFF") is honored instead of falling through to that default.
  if(DEFINED args_FOLDER)
    set_target_properties(${args_TARGET} PROPERTIES FOLDER "${args_FOLDER}")
  else()
    set_target_properties(${args_TARGET} PROPERTIES FOLDER "${default_folder}")
  endif()

  # Apply additional user-supplied properties last, so they can override anything set
  # above. A value can be empty or a list. A list where a name belongs holds several of both.
  set(name "")
  foreach(word IN LISTS args_PROPERTIES)
    if(NOT name STREQUAL "")
      set_property(TARGET ${args_TARGET} PROPERTY "${name}" "${word}")
      if(name STREQUAL "INSTALL_RPATH")
        set_property(TARGET ${args_TARGET} PROPERTY TARGETS_OWN_RPATH TRUE)
      endif()
      set(name "")
    elseif(word MATCHES ";")
      set_target_properties(${args_TARGET} PROPERTIES ${word})
    else()
      set(name "${word}")
    endif()
  endforeach()
  if(NOT name STREQUAL "")
    message(FATAL_ERROR "${context} has ${name} under PROPERTIES without a value.")
  endif()

  # Naming a header to precompile declares it.
  list(REMOVE_ITEM precompiled "" ${private_files} ${public_files})
  list(APPEND private_files ${precompiled})
  # The include checks need to know what was declared for the other platforms as well.
  _targets_absolute_files(other_public "${args_HEADER_DIR}" ${PUBLIC_SOURCES_OTHER})
  _targets_absolute_files(other_private "${args_SOURCE_DIR}" ${PRIVATE_SOURCES_OTHER})
  set_target_properties("${args_TARGET}" PROPERTIES
    TARGETS_PRIVATE_FILES "${private_files}"
    TARGETS_SOURCE_ROOT "${args_SOURCE_DIR}"
    TARGETS_OTHER_PUBLIC "${other_public}"
    TARGETS_OTHER_PRIVATE "${other_private}"
    TARGETS_OTHER_DEPS "${PUBLIC_DEPENDENCIES_OTHER};${PRIVATE_DEPENDENCIES_OTHER}")
  _targets_check_inputs("${args_TARGET}" ${rules})

  if(_do_install)
    _targets_install_rule("${args_TARGET}" "${_export_set}")
  endif()
endfunction()

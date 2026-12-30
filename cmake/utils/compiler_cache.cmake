# targets_enable_compiler_cache(): route C and C++ compiles through ccache or sccache.

include_guard(GLOBAL)

# For the shared _targets_check_args() argument validator.
get_filename_component(_TARGETS_UTILS_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
get_filename_component(_TARGETS_ROOT_DIR "${_TARGETS_UTILS_DIR}" PATH)
include("${_TARGETS_ROOT_DIR}/core/cpp_target.cmake")

# Report the mode that cmake -DTARGETS_COMPILER_CACHE=<mode> asks for, or nothing. The rule itself
# keeps the path of the program under this name, and says so in the description of the cache entry.
function(_targets_cache_choice out)
  set(choice "${TARGETS_COMPILER_CACHE}")  # Otherwise, CMake would report the option as unused.
  set(choice "$CACHE{TARGETS_COMPILER_CACHE}")
  _targets_is_off(disabled "${choice}")
  _targets_property(description CACHE TARGETS_COMPILER_CACHE PROPERTY HELPSTRING)
  if(disabled)
    set(choice OFF)
  elseif(IS_ABSOLUTE "${choice}" AND description MATCHES "targets_enable_compiler_cache")
    set(choice "")
  elseif(NOT choice MATCHES "^(AUTO|REQUIRED)?$")
    message(FATAL_ERROR
      "TARGETS_COMPILER_CACHE is '${choice}' in the cache. Use one of: AUTO, REQUIRED, OFF.")
  endif()
  set(${out} "${choice}" PARENT_SCOPE)
endfunction()

# Report whether this rule installed a compiler launcher, in this configure or an earlier one of
# the same build tree. The launcher then runs a program that the rule recorded, with a setting
# that nobody would pass by accident.
function(_targets_owns_launcher out launcher)
  set(${out} FALSE PARENT_SCOPE)
  _targets_property(programs GLOBAL PROPERTY _targets_cache_programs)
  foreach(program IN LISTS programs _targets_cache_program ITEMS "$CACHE{TARGETS_COMPILER_CACHE}")
    if(program AND program IN_LIST launcher
       AND launcher MATCHES "(CCACHE_NOHASHDIR=1|hash_dir=false)")
      set(${out} TRUE PARENT_SCOPE)
    endif()
  endforeach()
endfunction()

# Remove the launchers that this rule installed. They are cache entries, so otherwise they stay
# in the build tree when the project stops asking for them. Any other launcher is left alone.
# This is a macro because a normal variable in the calling scope hides a cache entry. That is
# also how an embedded project does without the launcher of its parent.
macro(_targets_forget_compiler_cache)
  _targets_is_top_level(_targets_top)
  _targets_cache_choice(_targets_choice)
  set(_targets_forget _targets_cache_program)
  foreach(language C CXX)
    _targets_owns_launcher(ours "${CMAKE_${language}_COMPILER_LAUNCHER}")
    if(ours)
      list(APPEND _targets_forget CMAKE_${language}_COMPILER_LAUNCHER)
    endif()
  endforeach()
  if(_targets_choice STREQUAL "")
    list(APPEND _targets_forget TARGETS_COMPILER_CACHE)
  else()
    set(TARGETS_COMPILER_CACHE "")  # Hides the mode in the cache.
  endif()
  foreach(variable IN LISTS _targets_forget)
    if(_targets_top)
      unset(${variable})
      unset(${variable} CACHE)
    elseif(DEFINED ${variable})
      set(${variable} "")
    endif()
  endforeach()
endmacro()

# Remove a launcher that an earlier configure step has left in the cache. A project that has given
# up its compiler cache does not call the rule any more. Up to 0.15, only the path was there.
function(_targets_forget_former_compiler_cache)
  if(DEFINED CACHE{_targets_cache_program} OR IS_ABSOLUTE "$CACHE{TARGETS_COMPILER_CACHE}")
    _targets_forget_compiler_cache()
  endif()
endfunction()

# Hand the launcher variables of a function on to its caller.
macro(_targets_return_compiler_cache)
  foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
      _targets_cache_program)
    if(DEFINED ${variable})
      set(${variable} "${${variable}}" PARENT_SCOPE)
    else()
      unset(${variable} PARENT_SCOPE)
    endif()
  endforeach()
endmacro()

# Report the directory below which ccache should write paths relative to the compile's working
# directory. It covers the source tree and the build tree, because generated headers put the
# build tree on the include path. A filesystem root would also cover the compiler and the system
# headers, so it does not qualify, and the build tree is then left out. The project can name another
# one, in either rule. REPRODUCIBLE needs to know that even if there is no cache.
function(_targets_cache_base_dir out)
  _targets_property(chosen GLOBAL PROPERTY _targets_cache_base_dir)
  if("${chosen}" STREQUAL "")
    set(chosen "${_targets_${CMAKE_BINARY_DIR}_CACHE_BASE_DIR}")
  endif()
  if(chosen)
    set(${out} "${chosen}" PARENT_SCOPE)
    return()
  endif()
  set(${out} "${CMAKE_SOURCE_DIR}" PARENT_SCOPE)
  set(dir "${CMAKE_SOURCE_DIR}")
  cmake_path(GET dir RELATIVE_PART below_root)
  while(below_root)
    cmake_path(IS_PREFIX dir "${CMAKE_BINARY_DIR}" NORMALIZE covers)
    if(covers)
      set(${out} "${dir}" PARENT_SCOPE)
      return()
    endif()
    cmake_path(GET dir PARENT_PATH dir)
    cmake_path(GET dir RELATIVE_PART below_root)
  endwhile()
endfunction()

# Add settings of ccache to a launcher, such as namespace=audio. From 4.8 on, they follow the program.
# Before that, and for other programs, the launcher begins with cmake -E env, and they are variables.
function(_targets_add_cache_settings LAUNCHER_VAR)
  set(launcher "${${LAUNCHER_VAR}}")
  foreach(setting IN LISTS ARGN)
    if("CCACHE_NOHASHDIR=1" IN_LIST launcher)
      string(FIND "${setting}" "=" length)
      string(SUBSTRING "${setting}" 0 ${length} name)
      string(SUBSTRING "${setting}" ${length} -1 value)
      string(TOUPPER "${name}" name)
      if(name STREQUAL "DEPEND_MODE")
        set(name DEPEND)
        set(value "=1")
      elseif(NOT name STREQUAL "MSVC_DEP_PREFIX")
        string(REPLACE "_" "" name "${name}")
      endif()
      list(POP_BACK launcher program)
      list(APPEND launcher "CCACHE_${name}${value}" "${program}")
    else()
      list(APPEND launcher "${setting}")
    endif()
  endforeach()
  set(${LAUNCHER_VAR} "${launcher}" PARENT_SCOPE)
endfunction()

# Report the namespace for entries of ccache that belong to TEXT. One that the user has chosen, in the
# environment or in ccache.conf, still separates them from others.
function(_targets_cache_namespace out program text)
  _targets_property(own GLOBAL PROPERTY _targets_own_cache_namespace)
  if("${own}" STREQUAL "")
    execute_process(COMMAND "${program}" --get-config namespace RESULT_VARIABLE result
      OUTPUT_VARIABLE own ERROR_QUIET OUTPUT_STRIP_TRAILING_WHITESPACE)
    if(NOT result EQUAL 0)
      set(own "")  # Before 4.5, there were no namespaces.
    endif()
    set(own "=${own}")
    set_property(GLOBAL PROPERTY _targets_own_cache_namespace "${own}")
  endif()
  string(REGEX REPLACE "^=" "" own "${own}")
  if(NOT own STREQUAL "")
    string(APPEND own "/")
  endif()
  set(${out} "${own}${text}" PARENT_SCOPE)
endfunction()

# Keep the objects of a REPRODUCIBLE target apart from those of checkouts with another layout. The
# options that map paths name the directories that they take out of the result, so they must not tell
# two checkouts apart. ccache never looks at those of GCC and Clang, and has to be told for MSVC. An
# option of the project itself is spelled /pathmap: and counts. sccache keeps all checkouts apart.
#
# But the names that the options give do count. They depend on where the build tree is, seen from the
# sources: a library can be built by itself and as a part of something bigger.
function(_targets_separate_cache_entries TARGET)
  get_filename_component(program_name "${_targets_cache_program}" NAME_WE)
  foreach(language C CXX)
    _targets_property(launcher TARGET ${TARGET} PROPERTY ${language}_COMPILER_LAUNCHER)
    _targets_owns_launcher(ours "${launcher}")
    if(NOT ours OR program_name MATCHES "^sccache")
      continue()
    endif()
    set(settings "")
    if(MSVC)
      set(settings "ignore_options=-pathmap:*")
    endif()
    if(NOT launcher MATCHES "(NAMESPACE|;namespace)=")
      _targets_path_names(names "${CMAKE_BINARY_DIR}")
      list(FILTER names EXCLUDE REGEX "^(/|[A-Za-z]:|//)")
      string(MD5 names "${names}")
      _targets_cache_namespace(namespace "${_targets_cache_program}" "${names}")
      list(APPEND settings "namespace=${namespace}")
    endif()
    _targets_add_cache_settings(launcher ${settings})
    set_property(TARGET ${TARGET} PROPERTY ${language}_COMPILER_LAUNCHER "${launcher}")
  endforeach()
endfunction()

# Take the launcher of this rule away from what uses C++ modules. ccache does not see which modules a
# file imports, so it would give an object that was compiled from an older one. This runs at the end
# of the build, because a target gets its modules after the call that makes it.
function(_targets_compile_modules_directly)
  _targets_property(offering GLOBAL PROPERTY _targets_imported_modules)
  _targets_compile_directly(CXX CXX_MODULE_SETS INTERFACE_CXX_MODULE_SETS
    "are not cached, because they use C++ modules" ${offering})
endfunction()

# The same for precompiled headers, with the compilers that MESSAGE is about.
function(_targets_compile_precompiled_directly MESSAGE)
  _targets_compile_directly("C;CXX" "PRECOMPILE_HEADERS;PRECOMPILE_HEADERS_REUSE_FROM"
    INTERFACE_PRECOMPILE_HEADERS "${MESSAGE}")
endfunction()

# Compile targets without the cache that have one of the properties OWN, or get the property OFFERED
# from what they link, and say so. More arguments are imported targets that offer it.
function(_targets_compile_directly LANGUAGES OWN OFFERED MESSAGE)
  set(offering "${ARGN}")
  set(using "")
  _targets_all_targets(items)
  foreach(item IN LISTS items)
    foreach(property IN LISTS OWN)
      _targets_property(own TARGET "${item}" PROPERTY ${property})
      if(NOT "${own}" STREQUAL "")
        list(APPEND using "${item}")
      endif()
    endforeach()
    _targets_property(offered TARGET "${item}" PROPERTY ${OFFERED})
    if(NOT "${offered}" STREQUAL "")
      list(APPEND offering "${item}")
    endif()
  endforeach()
  if(offering STREQUAL "" AND using STREQUAL "")
    return()
  endif()
  foreach(item IN LISTS items)
    foreach(key LINK_LIBRARIES INTERFACE_LINK_LIBRARIES)
      _targets_property(links TARGET "${item}" PROPERTY ${key})
      list(FILTER links EXCLUDE REGEX "^[$]<LINK_ONLY:")
      _targets_linked_targets("${key} ${item}" uncertain ${links})
    endforeach()
  endforeach()

  # A library hands on what it gets from public dependencies.
  list(LENGTH offering count)
  set(previous 0)
  while(NOT count EQUAL previous)
    set(previous ${count})
    foreach(item IN LISTS items)
      foreach(link IN LISTS "INTERFACE_LINK_LIBRARIES ${item}")
        if(link IN_LIST offering AND NOT item IN_LIST offering)
          list(APPEND offering "${item}")
        endif()
      endforeach()
    endforeach()
    list(LENGTH offering count)
  endwhile()

  set(names "")
  foreach(item IN LISTS items)
    set(uses FALSE)
    if(item IN_LIST using OR item IN_LIST offering)
      set(uses TRUE)
    endif()
    foreach(link IN LISTS "LINK_LIBRARIES ${item}")
      if(link IN_LIST offering)
        set(uses TRUE)
      endif()
    endforeach()
    if(NOT uses)
      continue()
    endif()
    foreach(language IN LISTS LANGUAGES)
      _targets_property(launcher TARGET "${item}" PROPERTY ${language}_COMPILER_LAUNCHER)
      _targets_owns_launcher(ours "${launcher}")
      if(ours)
        # Whatever is in front, such as the include checks, stays.
        string(REGEX REPLACE "(^|;)[^;]*;-E;env;CCACHE_BASEDIR=.*" "" launcher "${launcher}")
        string(REGEX REPLACE "(^|;)[^;]*;(base_dir=[^;]*;)?hash_dir=false(;.*|$)" "" launcher
          "${launcher}")
        set_property(TARGET "${item}" PROPERTY ${language}_COMPILER_LAUNCHER "${launcher}")
        list(APPEND names "${item}")
      endif()
    endforeach()
  endforeach()
  if(names)
    list(REMOVE_DUPLICATES names)
    list(JOIN names ", " names)
    message(STATUS "targets_enable_compiler_cache: compiles of ${names} ${MESSAGE}")
  endif()
endfunction()

# Route C and C++ compiles through a compiler cache.
#
# Finds a cache program and puts it in CMAKE_C_COMPILER_LAUNCHER and CMAKE_CXX_COMPILER_LAUNCHER
# together with its settings, so that a checkout caches correctly without any setup of its own.
# CMake copies these variables to a target when the target is created. Call this before the
# rules it should apply to, normally from the top-level CMakeLists.
#
# Arguments:
#   PROGRAM: Name or absolute path of the cache program (default: ccache, then sccache).
#   BASE_DIR: Directory below which the cache treats paths as relative, which is what lets two
#             checkouts share entries (default: the closest directory that holds both the
#             source and the build tree). A relative path starts at CMAKE_CURRENT_SOURCE_DIR.
#   REQUIRED: Fail when no cache program is found, instead of warning.
#
# On success TARGETS_COMPILER_CACHE is the path of the program. It is empty or undefined when
# compiles are not cached, which always comes with a warning: a build that caches nothing looks
# exactly like one that does.
#
# cmake -DTARGETS_COMPILER_CACHE=<AUTO|REQUIRED|OFF> decides for a build tree whether to look for a
# program and whether to fail without one.
#
# A launcher that the user or the project set is left alone. A launcher that an earlier configure
# got from this rule is brought up to date, or removed when caching is no longer possible.
#
# Example:
#   targets_enable_compiler_cache(REQUIRED)
function(targets_enable_compiler_cache)
  set(options REQUIRED)
  set(one_value_args PROGRAM BASE_DIR)
  set(multi_value_args "")

  cmake_parse_arguments(
    PARSE_ARGV 0
    args
    "${options}"
    "${one_value_args}"
    "${multi_value_args}")

  _targets_check_args("targets_enable_compiler_cache"
    "${args_UNPARSED_ARGUMENTS}"
    "${args_KEYWORDS_MISSING_VALUES}"
    ${options} ${one_value_args} ${multi_value_args})

  _targets_forget_compiler_cache()
  if(args_BASE_DIR)
    # ccache compares paths byte for byte. ABSOLUTE spells the part of the path that exists the
    # way the filesystem does, which matters on Windows, where any letter case opens the file.
    get_filename_component(args_BASE_DIR "${args_BASE_DIR}" ABSOLUTE)
  endif()
  if(_targets_top)
    set_property(GLOBAL PROPERTY _targets_cache_base_dir "${args_BASE_DIR}")
  endif()
  if(_targets_choice STREQUAL "OFF")
    message(STATUS "targets_enable_compiler_cache: off, because of TARGETS_COMPILER_CACHE")
    _targets_return_compiler_cache()
    return()
  elseif(NOT _targets_choice STREQUAL "")
    set(args_REQUIRED FALSE)
    if(_targets_choice STREQUAL "REQUIRED")
      set(args_REQUIRED TRUE)
    endif()
  endif()
  set(languages "")
  foreach(language C CXX)
    if(CMAKE_${language}_COMPILER_LAUNCHER)
      string(REPLACE ";" " " launcher "${CMAKE_${language}_COMPILER_LAUNCHER}")
      message(STATUS "targets_enable_compiler_cache: keeping the compiler launcher already set "
        "for ${language}: ${launcher}")
    else()
      list(APPEND languages ${language})
    endif()
  endforeach()
  if(NOT languages)
    _targets_return_compiler_cache()
    return()
  endif()

  if(args_PROGRAM)
    set(search_names "${args_PROGRAM}")
  else()
    set(search_names ccache sccache)
  endif()

  # find_program() keeps what it found in a cache entry. One entry per search keeps a failed
  # lookup from answering for another program. A program that has since been removed must not
  # answer at all, and sccache only until there is a ccache. Its folder comes first, because a
  # later configure can have another PATH.
  string(MAKE_C_IDENTIFIER "_targets_compiler_cache_${search_names}" found_var)
  set(former "${${found_var}}")
  if(NOT EXISTS "${former}" OR former MATCHES "/sccache[^/]*$")
    unset(${found_var} CACHE)
  endif()
  get_filename_component(former "${former}" DIRECTORY)
  find_program(${found_var} NAMES ${search_names} HINTS ${former}
    DOC "Compiler cache binary located by targets_enable_compiler_cache()")
  set(program "${${found_var}}")

  if(NOT program)
    string(REPLACE ";" ", " searched "${search_names}")
    if(args_REQUIRED)
      message(FATAL_ERROR
        "targets_enable_compiler_cache: REQUIRED, but no compiler cache was found on PATH "
        "(searched for: ${searched}).")
    endif()
    message(WARNING
      "targets_enable_compiler_cache: no compiler cache was found on PATH (searched for: "
      "${searched}), so this build tree compiles without one. Install one of those programs, "
      "or add it to PATH, and configure again. A shell opened before the install still has the "
      "old PATH.")
    _targets_return_compiler_cache()
    return()
  endif()

  # Every other generator accepts the launcher variables and ignores them.
  if(NOT CMAKE_GENERATOR MATCHES "Makefiles|Ninja")
    message(WARNING
      "targets_enable_compiler_cache: the '${CMAKE_GENERATOR}' generator ignores compiler "
      "launchers, so this build tree compiles without a cache. Configure with Ninja or a "
      "Makefile generator to use ${program}.")
    _targets_return_compiler_cache()
    return()
  endif()

  set(compilers "${CMAKE_C_COMPILER_ID}" "${CMAKE_CXX_COMPILER_ID}")
  if(CMAKE_HOST_WIN32 AND compilers STREQUAL ";")
    message(WARNING
      "targets_enable_compiler_cache: this comes before a project() with C or C++, and the settings "
      "of the cache depend on the compiler, so this build tree compiles without a cache. Call it "
      "later.")
    _targets_return_compiler_cache()
    return()
  endif()

  if(args_BASE_DIR)
    set(base_dir "${args_BASE_DIR}")
    cmake_path(IS_PREFIX base_dir "${CMAKE_SOURCE_DIR}" NORMALIZE covers_sources)
    if(NOT covers_sources)
      message(WARNING
        "targets_enable_compiler_cache: BASE_DIR '${base_dir}' is not a prefix of the source "
        "tree '${CMAKE_SOURCE_DIR}', so checkouts will not share cache entries.")
    endif()
  else()
    _targets_cache_base_dir(base_dir)
  endif()

  execute_process(COMMAND "${program}" --version
    OUTPUT_VARIABLE version_text ERROR_QUIET RESULT_VARIABLE version_result)
  set(version "")
  if(version_text MATCHES "^ccache version ([0-9]+([.][0-9]+)*)")
    set(version "${CMAKE_MATCH_1}")
  endif()
  # cl prints paths in the code page of the console. ccache stops at letters beyond ASCII in there
  # when it needs the paths: with a base directory, and in the depend mode.
  set(unreadable FALSE)
  if("MSVC" IN_LIST compilers
     AND "${CMAKE_SOURCE_DIR}${CMAKE_BINARY_DIR}${CMAKE_PREFIX_PATH}" MATCHES "[^ -~]")
    set(unreadable TRUE)
  endif()
  if(MSVC)
    list(APPEND compilers MSVC)  # clang-cl calls itself Clang, and works like cl here.
  endif()

  # ccache before 4.8 takes settings from the environment only. Another program can be a wrapper of it.
  set(environment "CCACHE_BASEDIR=${base_dir}" "CCACHE_NOHASHDIR=1")
  get_filename_component(program_name "${program}" NAME_WE)
  if(program_name MATCHES "^sccache")
    # Before these versions, it gives the dependency file of another source or none, or the messages of cl
    # and clang-cl about the headers of another source. So an edit of a header goes unnoticed.
    set(needed 0.11)
    if(MSVC)
      set(needed 0.20)
    endif()
    if(version_text MATCHES "^sccache ([0-9]+([.][0-9]+)*)" AND CMAKE_MATCH_1 VERSION_LESS needed)
      message(WARNING
        "targets_enable_compiler_cache: sccache ${CMAKE_MATCH_1} can miss edits of headers, so this build "
        "tree compiles without a cache. Install sccache ${needed} or later, or ccache.")
      unset(${found_var} CACHE)  # The next configure looks for what is installed then.
      _targets_return_compiler_cache()
      return()
    endif()
    # It ignores these. Its own SCCACHE_BASEDIRS also takes the folder out of string literals, so a checkout
    # could get an object with the paths of another one, such as that of its test data.
    message(STATUS
      "targets_enable_compiler_cache: checkouts share no entries of sccache. ccache can do that.")
    if("${CMAKE_C_COMPILER_ID};${CMAKE_CXX_COMPILER_ID}" MATCHES "MSVC")
      # Its direct mode misses headers whose #include stands behind blanks, as ccache does below. That is
      # not so with clang-cl. Without this mode, it looks at a text of cl that has no paths, so
      # checkouts need another way to stay apart. This one keeps what the user has set.
      list(APPEND environment "SCCACHE_DIRECT=false"
        "SCCACHE_C_CUSTOM_CACHE_BUSTER=$ENV{SCCACHE_C_CUSTOM_CACHE_BUSTER}${CMAKE_SOURCE_DIR}")
    endif()
    if("GNU" IN_LIST compilers OR compilers STREQUAL ";")
      # It looks at the text behind the preprocessor, which does not show an edit of a macro.
      cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _targets_compile_precompiled_directly
        "are not cached, because sccache misses changes of their precompiled headers")
    endif()
  elseif(MSVC AND "Clang" IN_LIST compilers)
    # Clang writes the times of files into a precompiled header, and stops when they are others, as in a
    # build tree that is made again.
    cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _targets_compile_precompiled_directly
      "are not cached, because clang-cl refuses precompiled headers of an earlier build")
  endif()

  # Up to 4.14.3, ccache asks the preprocessor of MSVC for the headers. It misses each one whose
  # #include stands behind blanks, and gives an old object after an edit of that header, or of one in
  # a precompiled header. The depend mode reads what cl itself reports.
  set(depend "")
  if("MSVC" IN_LIST compilers AND version AND version VERSION_LESS 4.14.4)
    set(depend "depend_mode=true")
    set(problem "")
    if(unreadable)
      set(problem "the paths of this build have letters beyond ASCII")
    endif()
    foreach(language C CXX)
      string(STRIP "${CMAKE_${language}_CL_SHOWINCLUDES_PREFIX}" prefix)
      if(prefix MATCHES "[^ -~]")
        set(problem "the messages of the compiler are not in English")
      elseif(prefix AND NOT prefix STREQUAL "Note: including file:")
        set(depend "depend_mode=true" "msvc_dep_prefix=${prefix}")
      endif()
    endforeach()
    if(problem)
      message(WARNING
        "targets_enable_compiler_cache: ${problem}, and ccache ${version} does not understand them, "
        "so this build tree compiles without a cache. Install ccache 4.14.4 or later.")
      unset(${found_var} CACHE)
      _targets_return_compiler_cache()
      return()
    endif()
  endif()

  # hash_dir keeps the working directory out of the hash. ccache otherwise adds it whenever a
  # compile writes debug information, and no two checkouts have the same one.
  set(shared TRUE)
  if(unreadable AND version)
    set(shared FALSE)
    message(STATUS
      "targets_enable_compiler_cache: the paths of this build have letters beyond ASCII, so it "
      "shares its entries with no other checkout")
  elseif(MSVC AND version VERSION_GREATER_EQUAL 4.12.2 AND version VERSION_LESS 4.14)
    # These versions record the absolute path that cl reports for a header beside its includer.
    # With a base directory, a second checkout then checks the first one's header and gets an
    # object compiled from it.
    set(shared FALSE)
    message(WARNING
      "targets_enable_compiler_cache: ccache ${version} can give a checkout an object that was "
      "compiled from the headers of another, so this build tree shares its entries with no "
      "other. Install ccache 4.14 or later to share them.")
  endif()
  if(NOT shared AND version VERSION_GREATER_EQUAL 4.8)
    # A namespace keeps the entries of build trees apart.
    _targets_cache_namespace(namespace "${program}" "${CMAKE_BINARY_DIR}")
    set(launcher "${program}" "hash_dir=false" "namespace=${namespace}")
  elseif(version VERSION_GREATER_EQUAL 4.8)
    set(launcher "${program}" "base_dir=${base_dir}" "hash_dir=false")
  else()
    set(launcher "${CMAKE_COMMAND}" -E env ${environment} "${program}")
  endif()
  _targets_add_cache_settings(launcher ${depend})

  # The cache entries show what is in use, and tell a later configure what to replace. An embedded
  # project does not decide that for the whole build tree.
  set(TARGETS_COMPILER_CACHE "${program}")
  set(_targets_cache_program "${program}")
  _targets_property(planned GLOBAL PROPERTY _targets_cache_programs)
  set_property(GLOBAL APPEND PROPERTY _targets_cache_programs "${program}")
  if(NOT planned AND CMAKE_GENERATOR MATCHES "Ninja" AND CMAKE_VERSION VERSION_GREATER_EQUAL 3.28)
    cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _targets_compile_modules_directly)
  endif()
  set(entries _targets_cache_program)
  if(_targets_choice STREQUAL "")
    list(APPEND entries TARGETS_COMPILER_CACHE)
  endif()
  foreach(language IN LISTS languages)
    set(CMAKE_${language}_COMPILER_LAUNCHER "${launcher}")
    list(APPEND entries CMAKE_${language}_COMPILER_LAUNCHER)
  endforeach()
  if(_targets_top)
    foreach(variable IN LISTS entries)
      set(value "${${variable}}")
      set(${variable} "${value}" CACHE STRING "Set by targets_enable_compiler_cache()" FORCE)
      set(${variable} "${value}")
    endforeach()
    mark_as_advanced(_targets_cache_program)
  endif()
  _targets_return_compiler_cache()
  string(REPLACE ";" " " launcher "${launcher}")
  message(STATUS "targets_enable_compiler_cache: ${launcher}")
endfunction()

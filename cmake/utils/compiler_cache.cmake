# targets_enable_compiler_cache(): route C and C++ compiles through ccache or sccache.

include_guard(GLOBAL)

# For the shared _targets_check_args() argument validator.
get_filename_component(_TARGETS_UTILS_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
get_filename_component(_TARGETS_ROOT_DIR "${_TARGETS_UTILS_DIR}" PATH)
include("${_TARGETS_ROOT_DIR}/core/cpp_target.cmake")

# Report whether this rule installed a compiler launcher, in this configure or an earlier one of
# the same build tree. The launcher then runs the program that the rule recorded, with a setting
# that nobody would pass by accident.
function(_targets_owns_launcher out launcher)
  set(${out} FALSE PARENT_SCOPE)
  if(TARGETS_COMPILER_CACHE AND TARGETS_COMPILER_CACHE IN_LIST launcher
     AND launcher MATCHES "(CCACHE_NOHASHDIR=1|hash_dir=false)")
    set(${out} TRUE PARENT_SCOPE)
  endif()
endfunction()

# Remove the launchers that this rule installed. They are cache entries, so otherwise they stay
# in the build tree when the project stops asking for them. Any other launcher is left alone.
# This is a macro because a normal variable in the calling scope hides a cache entry. That is
# also how an embedded project does without the launcher of its parent.
macro(_targets_forget_compiler_cache)
  _targets_is_top_level(_targets_top)
  set(_targets_forget TARGETS_COMPILER_CACHE)
  foreach(language C CXX)
    _targets_owns_launcher(ours "${CMAKE_${language}_COMPILER_LAUNCHER}")
    if(ours)
      list(APPEND _targets_forget CMAKE_${language}_COMPILER_LAUNCHER)
    endif()
  endforeach()
  foreach(variable IN LISTS _targets_forget)
    if(_targets_top)
      unset(${variable})
      unset(${variable} CACHE)
    elseif(DEFINED ${variable})
      set(${variable} "")
    endif()
  endforeach()
endmacro()

# Hand the launcher variables of a function on to its caller.
macro(_targets_return_compiler_cache)
  foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER)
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
# headers, so it does not qualify, and the build tree is then left out.
function(_targets_cache_base_dir out)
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

# Route C and C++ compiles through a compiler cache.
#
# Finds a cache program and puts it in CMAKE_C_COMPILER_LAUNCHER and CMAKE_CXX_COMPILER_LAUNCHER
# together with its settings, so that a checkout caches correctly without any setup of its own.
# CMake copies these variables to a target when the target is created. Call this before the
# rules it should apply to, normally from the top-level CMakeLists.
#
# Arguments:
#   PROGRAM: Name or absolute path of the cache program (default: ccache, then sccache).
#   BASE_DIR: Directory below which ccache treats paths as relative, which is what lets two
#             checkouts share entries (default: the closest directory that holds both the
#             source and the build tree). A relative path starts at CMAKE_CURRENT_SOURCE_DIR.
#   REQUIRED: Fail when no cache program is found, instead of warning.
#
# On success TARGETS_COMPILER_CACHE is the path of the program. It is undefined when compiles
# are not cached, which always comes with a warning: a build that caches nothing looks exactly
# like one that does.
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
  if(CMAKE_C_COMPILER_LAUNCHER OR CMAKE_CXX_COMPILER_LAUNCHER)
    message(STATUS "targets_enable_compiler_cache: keeping the compiler launcher already set "
      "(${CMAKE_CXX_COMPILER_LAUNCHER})")
    _targets_return_compiler_cache()
    return()
  endif()

  if(args_PROGRAM)
    set(search_names "${args_PROGRAM}")
  else()
    set(search_names ccache sccache)
  endif()

  # find_program() keeps what it found in a cache entry. One entry per search keeps a failed
  # lookup from answering for another program, and a program that has since been removed must
  # not answer at all.
  string(MAKE_C_IDENTIFIER "_targets_compiler_cache_${search_names}" found_var)
  if(NOT EXISTS "${${found_var}}")
    unset(${found_var} CACHE)
  endif()
  find_program(${found_var} NAMES ${search_names}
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

  if(args_BASE_DIR)
    # ccache compares paths byte for byte. ABSOLUTE spells the part of the path that exists the
    # way the filesystem does, which matters on Windows, where any letter case opens the file.
    get_filename_component(base_dir "${args_BASE_DIR}" ABSOLUTE)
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
  get_filename_component(program_name "${program}" NAME_WE)
  if(program_name MATCHES "^sccache")
    message(WARNING
      "targets_enable_compiler_cache: ${program} has no base directory setting, so checkouts do "
      "not share cache entries. Pass PROGRAM ccache to share them.")
  endif()

  # The options that map paths for REPRODUCIBLE name the directories that they take out of the
  # result, so they must not tell two checkouts apart.
  _targets_setting(reproducible REPRODUCIBLE OFF)
  set(ignored "")
  if(reproducible)
    set(ignored "-ffile-prefix-map=*")
    if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
      set(ignored "/pathmap:*")
    endif()
  endif()

  # hash_dir keeps the working directory out of the hash. ccache otherwise adds it whenever a
  # compile writes debug information, and no two checkouts have the same one.
  if(MSVC AND version VERSION_GREATER_EQUAL 4.12.2 AND version VERSION_LESS 4.14)
    # These versions record the absolute path that cl reports for a header beside its includer.
    # With a base directory, a second checkout then checks the first one's header and gets an
    # object compiled from it. A namespace keeps the entries of build trees apart.
    message(WARNING
      "targets_enable_compiler_cache: ccache ${version} can give a checkout an object that was "
      "compiled from the headers of another, so this build tree shares its entries with no "
      "other. Install ccache 4.14 or later to share them.")
    set(launcher "${program}" "namespace=${CMAKE_BINARY_DIR}" "hash_dir=false")
  elseif(version VERSION_GREATER_EQUAL 4.8)
    set(launcher "${program}" "base_dir=${base_dir}" "hash_dir=false")
  else()
    # Older versions and other programs take settings from the environment only.
    set(launcher "${CMAKE_COMMAND}" -E env "CCACHE_BASEDIR=${base_dir}" "CCACHE_NOHASHDIR=1")
    if(ignored)
      list(APPEND launcher "CCACHE_IGNOREOPTIONS=${ignored}")
    endif()
    list(APPEND launcher "${program}")
  endif()
  if(ignored AND version VERSION_GREATER_EQUAL 4.8)
    list(APPEND launcher "ignore_options=${ignored}")
  endif()

  # The cache entries show what is in use. An embedded project does not decide that for the
  # whole build tree.
  set(TARGETS_COMPILER_CACHE "${program}")
  foreach(language C CXX)
    set(CMAKE_${language}_COMPILER_LAUNCHER "${launcher}")
  endforeach()
  if(_targets_top)
    foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER)
      set(value "${${variable}}")
      set(${variable} "${value}" CACHE STRING "Set by targets_enable_compiler_cache()" FORCE)
      set(${variable} "${value}")
    endforeach()
  endif()
  _targets_return_compiler_cache()
  string(REPLACE ";" " " launcher "${launcher}")
  message(STATUS "targets_enable_compiler_cache: ${launcher}")
endfunction()

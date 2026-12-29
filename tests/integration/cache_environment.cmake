# What the tests share that compile with a real ccache or sccache.

# CTest turns this marker into a skipped result through SKIP_REGULAR_EXPRESSION. A missing
# prerequisite must not report a pass, which would claim a property that nothing checked.
#
# It must stay a macro. return() has to leave the script; from a function it would leave only
# the helper and let the run continue past the missing prerequisite.
macro(skip_test REASON)
  message(STATUS "TARGETS_TEST_SKIP: ${REASON}")
  return()
endmacro()

# Find what such a test needs, or skip it: a build tool, the program NAME with a cache of its own in
# WORK_DIR, and a compiler. This erases WORK_DIR. It is a macro for the same reason.
macro(prepare_cache_test NAME)
  # Only Makefiles and Ninja run a compiler launcher, so the harness passes the build tool for
  # one of them; with none installed there is nothing such a test can measure.
  if(NOT EXISTS "${TEST_MAKE_PROGRAM}")
    skip_test("no build tool for the '${TEST_GENERATOR}' generator")
  endif()

  find_program(cache_program NAMES ${NAME})
  if(NOT cache_program)
    skip_test("no ${NAME} on PATH; nothing here can observe a cache hit")
  endif()

  # The counters that a test compares are global to a CCACHE_DIR, so it uses one of its own and
  # starts it empty. Every inherited setting goes first: the launcher
  # targets_enable_compiler_cache() writes has to be the only thing configuring the cache, or a
  # developer who exports CCACHE_BASEDIR gets a verdict the build rules did not earn. The whole
  # namespace is cleared rather than a list of names, because the settings that would quietly
  # invalidate the measurement are not a closed set.
  execute_process(
    COMMAND "${CMAKE_COMMAND}" -E environment
    OUTPUT_VARIABLE ambient_environment
    OUTPUT_STRIP_TRAILING_WHITESPACE)
  string(REGEX MATCHALL "(^|\n)S?CCACHE_[A-Za-z0-9_]+=" inherited_settings "${ambient_environment}")
  foreach(setting IN LISTS inherited_settings)
    string(REGEX REPLACE "^\n" "" setting "${setting}")
    string(REGEX REPLACE "=$" "" setting "${setting}")
    unset(ENV{${setting}})
  endforeach()

  set(cache_dir "${WORK_DIR}/ccache")
  set(ENV{CCACHE_DIR} "${cache_dir}")
  # sccache has a server, which runs until it gets no more requests. This test has one for itself.
  string(RANDOM LENGTH 4 ALPHABET 0123456789 port)
  set(ENV{SCCACHE_DIR} "${cache_dir}")
  set(ENV{SCCACHE_SERVER_PORT} "4${port}")
  set(ENV{SCCACHE_IDLE_TIMEOUT} 60)
  file(REMOVE_RECURSE "${WORK_DIR}")
  file(MAKE_DIRECTORY "${cache_dir}")

  # cl.exe reads INCLUDE and LIB from the environment, so `cmake -G Ninja` cannot even identify
  # it outside a developer command prompt. The generator that arranges that environment itself
  # is Visual Studio, which is one of the generators that drops a compiler launcher, so a
  # test cannot fall back to it.
  if(WIN32 AND NOT DEFINED ENV{VCINSTALLDIR})
    # vswhere.exe is installed under %ProgramFiles(x86)% whatever the rest of Windows is
    # localized to, and it is not on PATH. A parenthesis is not legal in a variable name written
    # literally inside $ENV{}, so the name is expanded indirectly.
    set(installer_root "ProgramFiles(x86)")
    find_program(vswhere
      NAMES vswhere
      HINTS "$ENV{${installer_root}}/Microsoft Visual Studio/Installer")
    if(NOT vswhere)
      skip_test("no developer environment: vswhere.exe was not found")
    endif()

    execute_process(
      COMMAND "${vswhere}"
        -latest
        -products *
        -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64
        -property installationPath
      OUTPUT_VARIABLE visual_studio_dir
      RESULT_VARIABLE vswhere_result
      OUTPUT_STRIP_TRAILING_WHITESPACE)
    if(NOT vswhere_result EQUAL 0 OR NOT visual_studio_dir)
      skip_test("no developer environment: vswhere.exe found no C++ toolset")
    endif()

    set(dev_env_script "${visual_studio_dir}/VC/Auxiliary/Build/vcvarsall.bat")
    if(NOT EXISTS "${dev_env_script}")
      skip_test("no developer environment: '${dev_env_script}' does not exist")
    endif()

    # vcvarsall.bat takes the target architecture first. The tests build for the host.
    set(dev_env_arch x64)
    if("$ENV{PROCESSOR_ARCHITECTURE}" STREQUAL "ARM64")
      set(dev_env_arch arm64)
    endif()

    # The script takes seconds, so run it once and keep what it set. It goes into a batch file
    # because cmd parses the quotes of its command line again, and these paths contain spaces.
    file(WRITE "${WORK_DIR}/environment.bat"
      "@echo off\n"
      "call \"${dev_env_script}\" ${dev_env_arch} >NUL\n"
      "if errorlevel 1 exit /b 1\n"
      "\"${CMAKE_COMMAND}\" -E environment\n")
    execute_process(COMMAND cmd /c "${WORK_DIR}/environment.bat"
      OUTPUT_VARIABLE dev_environment RESULT_VARIABLE dev_env_result)
    if(NOT dev_env_result EQUAL 0)
      skip_test("no developer environment: '${dev_env_script}' failed")
    endif()
    foreach(name PATH INCLUDE LIB LIBPATH)
      string(REGEX MATCH "(^|\n)${name}=([^\n]*)" found "${dev_environment}")
      if(name STREQUAL "PATH")
        string(REGEX MATCH "(^|\n)[Pp][Aa][Tt][Hh]=([^\n]*)" found "${dev_environment}")
      endif()
      set(ENV{${name}} "${CMAKE_MATCH_2}")
    endforeach()
  endif()
endmacro()

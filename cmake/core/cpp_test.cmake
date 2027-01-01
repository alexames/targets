# cpp_test(): a cpp_binary that links Google Test and registers its cases with CTest,
# together with the lazy acquisition of Google Test itself.

include_guard(GLOBAL)

get_filename_component(_TARGETS_CORE_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
include("${_TARGETS_CORE_DIR}/cpp_target.cmake")

# Tests keep their empty arguments.
if(POLICY CMP0178)
  cmake_policy(SET CMP0178 NEW)
endif()

# Find a provisioned Google Test package on the first use.
function(_targets_acquire_gtest)
  _targets_property(_targets_gtest_acquired GLOBAL PROPERTY _TARGETS_GTEST_ACQUIRED)
  if(_targets_gtest_acquired)
    return()
  endif()

  if(NOT TARGET GTest::gtest AND NOT TARGET gtest)
    # find_package(GTest) creates directory-scoped IMPORTED targets, visible only in the
    # directory that runs it and its subdirectories. Acquisition runs at most once per
    # configure, so every other directory hits the run-once guard, skips acquisition, and
    # cannot see GTest::gtest_main -- its target_link_libraries(... GTest::gtest_main) then
    # fails at generate time. GLOBAL promotes the imported targets, and a project whose tests span
    # sibling directories links them all.
    find_package(GTest QUIET GLOBAL)

    if(NOT GTest_FOUND)
      message(FATAL_ERROR "cpp_test requires a provisioned GTest package. Targets never downloads test frameworks. Install GTest or select FRAMEWORK none.")
    endif()
  endif()

  # Provides gtest_discover_tests(). Before CMake 3.29, that reads the path of a script from a
  # variable, which ends with this function.
  include(GoogleTest)
  set_property(GLOBAL PROPERTY _targets_gtest_script "${_GOOGLETEST_DISCOVER_TESTS_SCRIPT}")
  if(CMAKE_VERSION VERSION_EQUAL 3.31.0)
    # This version writes a long list of tests in parts, but forgets inside of a block() that it
    # has written one, and registers those tests again. Let it run a corrected copy.
    file(READ "${CMAKE_ROOT}/Modules/GoogleTestAddTests.cmake" script)
    string(REPLACE "block(SCOPE_FOR VARIABLES)" "block(SCOPE_FOR VARIABLES PROPAGATE script)"
      script "${script}")
    _targets_write_if_different("${CMAKE_BINARY_DIR}/_targets/cmake/Modules/GoogleTestAddTests.cmake"
      "${script}")
  endif()

  set_property(GLOBAL PROPERTY _TARGETS_GTEST_ACQUIRED TRUE)
endfunction()

# Call gtest_discover_tests() with the script that _targets_acquire_gtest() found for it. The tests run
# in folder, with the arguments args_ARGS of the caller.
function(_targets_discover_gtest target folder)
  _targets_property(_GOOGLETEST_DISCOVER_TESTS_SCRIPT GLOBAL PROPERTY _targets_gtest_script)
  if(CMAKE_VERSION VERSION_EQUAL 3.31.0)
    set(CMAKE_ROOT "${CMAKE_BINARY_DIR}/_targets/cmake")
  endif()
  if(CMAKE_VERSION VERSION_LESS 3.31 AND "${args_ARGS}" MATCHES "^;|;;|;$|[\\];")
    message(WARNING
      "cpp_test: '${target}' has ARGS with an empty argument or a semicolon. For Google Test, that "
      "needs CMake 3.31. This version drops empty arguments and splits the others.")
  endif()
  # In this way, an argument can be empty, or a keyword of gtest_discover_tests().
  set(arguments "")
  foreach(word IN LISTS args_ARGS)
    string(REGEX REPLACE "[$]<JOIN:[^<>]*>" "" text "${word}")  # The list in this one becomes a single text.
    if("${text}" MATCHES "(^|[:,])--gtest_[^;]*;|;--gtest_")
      # Google Test prints its help for a flag that it does not know, and then reports success.
      message(FATAL_ERROR
        "cpp_test: '${target}' has the argument '${word}' under ARGS. A list in quotes is a single "
        "argument. Leave out the quotes, so that the program gets each flag by itself.")
    endif()
    if("${word}" MATCHES "^[A-Z_]+$")
      set(word "$<1:${word}>")
    endif()
    string(APPEND arguments " [==[${word}]==]")
  endforeach()
  if(NOT "${arguments}" STREQUAL "")
    string(PREPEND arguments " EXTRA_ARGS")
  endif()
  if(CMAKE_GENERATOR MATCHES "Visual Studio" AND "${args_ARGS}" MATCHES "[\\];")
    # A semicolon would break the command that asks the program for its tests after the build.
    set(arguments " DISCOVERY_MODE PRE_TEST${arguments}")
  endif()
  cmake_language(EVAL CODE "gtest_discover_tests([==[${target}]==] TEST_LIST [==[${target}_TESTS]==]
    WORKING_DIRECTORY [==[${folder}]==]${arguments})")

  # With PRE_TEST, ctest itself writes the list of tests when it starts, before any RESOURCE_LOCK
  # counts. Two that start at the same time would write it together, and register tests twice.
  if("${CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE}" STREQUAL "PRE_TEST"
      OR arguments MATCHES "^ DISCOVERY_MODE PRE_TEST")
    _targets_property(files DIRECTORY PROPERTY TEST_INCLUDE_FILES)
    list(POP_BACK files file)
    set(base "${CMAKE_CURRENT_BINARY_DIR}/${target}_discovery")
    # Without a lock, such as in a folder that is read-only, this works as it does in CMake.
    # CMake writes the list in parts, and the line that sets ${target}_TESTS last. A ctest that
    # died in between left a list that is newer than the program, so CMake would keep it. Under
    # the lock, no other ctest is writing it, and one without that line is made again. The list
    # is the file that the include of CMake, or the one for the configuration it names, includes
    # before it registers the placeholder of a program that is not built.
    set(lock "${base}.lock")
    string(CONFIGURE [==[file(LOCK [=[@lock@]=] RESULT_VARIABLE _targets_locked)
if(_targets_locked EQUAL 0)
  block()
    set(include [=[@file@]=])
    foreach(step RANGE 2)
      if(NOT EXISTS "${include}")
        break()
      endif()
      file(READ "${include}" text)
      if(text MATCHES "include\\(\"([^\"]+)\"\\)\nelse\\(\\)\n  add_test\\(")
        set(tests "${CMAKE_MATCH_1}")
        if(EXISTS "${tests}")
          file(READ "${tests}" text)
          set(last "")
          if(text MATCHES "(^|\n)([^\n]*)\n$")
            set(last "${CMAKE_MATCH_2}")
          endif()
          # Older versions of CMake write set(  <list> <names>), and set(  <list>) without names.
          string(REGEX REPLACE "^set\\( +" "set(" last "${last}")
          string(REGEX REPLACE "\\)$" " )" last "${last}")
          string(FIND "${last}" [=[set(@target@_TESTS ]=] at)
          if(NOT at EQUAL 0 OR NOT last MATCHES " \\)$")
            file(REMOVE "${tests}")
          endif()
        endif()
        break()
      elseif(text MATCHES "include\\(\"([^\"]+)\"\\)")
        string(REPLACE "\${CTEST_CONFIGURATION_TYPE}" "${CTEST_CONFIGURATION_TYPE}" include
          "${CMAKE_MATCH_1}")
      else()
        break()
      endif()
    endforeach()
  endblock()
endif()
include([=[@file@]=])
if(_targets_locked EQUAL 0)
  file(LOCK [=[@lock@]=] RELEASE)
endif()
]==] wrapper @ONLY)
    _targets_write_if_different("${base}.cmake" "${wrapper}")
    set_property(DIRECTORY PROPERTY TEST_INCLUDE_FILES ${files} "${base}.cmake")
    return()
  endif()

  # Up to CMake 4.4, every build writes the same list of tests, whatever its configuration is, so
  # that ctest -C Debug runs the program that was built last. Give each configuration its list. With
  # CMAKE_CROSS_CONFIGS, several write it at the same time, which leaves nothing to rely on.
  _targets_property(several GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
  _targets_property(files DIRECTORY PROPERTY TEST_INCLUDE_FILES)
  list(POP_BACK files file)
  if(NOT several OR NOT "${CMAKE_CROSS_CONFIGS}" STREQUAL "" OR NOT EXISTS "${file}")
    return()
  endif()
  file(READ "${file}" text)
  if(text MATCHES "^if[(]EXISTS \"([^\"$]+_tests)[.]cmake\"[)]")
    set(tests "${CMAKE_MATCH_1}")
    add_custom_command(TARGET "${target}" POST_BUILD
      COMMAND "${CMAKE_COMMAND}" -E copy "${tests}.cmake" "${tests}-$<LOWER_CASE:$<CONFIG>>.cmake"
      BYPRODUCTS "${tests}-$<LOWER_CASE:$<CONFIG>>.cmake" VERBATIM)
    string(REPLACE "\"${tests}.cmake\"" "\"\${tests}\"" text "${text}")
    file(WRITE "${file}"
      "string(TOLOWER \"\${CTEST_CONFIGURATION_TYPE}\" configuration)\n"
      "set(tests \"${tests}-\${configuration}.cmake\")\n"
      "if(\"\${configuration}\" STREQUAL \"\")\n"
      "  set(tests \"${tests}.cmake\")\n"
      "endif()\n${text}")
  endif()
endfunction()

# Map a Bazel-style test SIZE to a default CTest TIMEOUT (in seconds), returned in OUT_VAR.
# The mapping mirrors Bazel's default per-size test timeout (small=60, medium=300, large=900,
# enormous=3600). An explicit TIMEOUT on cpp_test always overrides this size-derived default.
# An unknown size is a FATAL_ERROR naming the four sizes that exist.
function(_targets_test_size_timeout SIZE OUT_VAR)
  string(TOLOWER "${SIZE}" _size)
  if(_size STREQUAL "small")
    set(${OUT_VAR} 60 PARENT_SCOPE)
  elseif(_size STREQUAL "medium")
    set(${OUT_VAR} 300 PARENT_SCOPE)
  elseif(_size STREQUAL "large")
    set(${OUT_VAR} 900 PARENT_SCOPE)
  elseif(_size STREQUAL "enormous")
    set(${OUT_VAR} 3600 PARENT_SCOPE)
  else()
    message(FATAL_ERROR
      "cpp_test: SIZE '${SIZE}' is not a valid size. Choose one of: small, medium, large, "
      "enormous.")
  endif()
endfunction()

# Warn if ctest will not run the tests of the calling directory. enable_testing() reports itself
# with this variable. Without it a test still builds, but ctest never hears of it.
function(_targets_check_testing)
  _targets_property(warned GLOBAL PROPERTY _targets_testing_warned)
  if(NOT CMAKE_TESTING_ENABLED AND NOT warned)
    set_property(GLOBAL PROPERTY _targets_testing_warned TRUE)
    message(WARNING
      "cpp_test: testing is not enabled in ${CMAKE_CURRENT_SOURCE_DIR}, so ctest will not run the "
      "tests there. Call targets_configure(TESTING) or include(CTest) in the top-level "
      "CMakeLists.txt, before the directories that declare tests.")
  endif()
endfunction()

# Define a C++ test target: a cpp_binary that links the Google Test entry point and registers
# its cases with CTest.
#
# Takes the whole cpp_binary() argument surface, plain lists included, plus five test-only
# arguments:
#   SIZE <small|medium|large|enormous>  a Bazel test size, mapped to a default CTest TIMEOUT
#   TIMEOUT <seconds>                   an explicit CTest timeout, which overrides SIZE
#   LABELS <label>...                   CTest labels set on every discovered test
#   ARGS <arg>...                       arguments passed to the binary when CTest runs it
#   ALLOW_NO_TESTS                      opt out of the empty-suite guard below
# With neither SIZE nor TIMEOUT no timeout is set. FOLDER defaults to "Tests" here rather
# than to the directory-derived folder cpp_target would otherwise choose.
#
# A test binary that registers zero Google Test cases fails CTest, through a generated
# always-failing test, instead of passing while testing nothing. ALLOW_NO_TESTS suppresses
# that for a deliberately empty binary.
#
# Testing must be enabled at the CONSUMER'S TOP LEVEL: call include(CTest) (which also
# defines the standard BUILD_TESTING option) or enable_testing() in the top-level
# CMakeLists.txt. This module deliberately does NOT call enable_testing() at include
# time. enable_testing() only takes effect for the directory scope in which it runs, and
# this file is include-guarded, so enabling testing from whatever subdirectory happens to
# include Targets first would silently drop tests registered in sibling and parent scopes
# from CTest.
#
# Creates nothing and returns when BUILD_TESTING is defined and false. FATAL_ERROR when SIZE
# names a size that does not exist, TIMEOUT is not a non-negative integer, or cpp_target would
# reject an argument.
function(cpp_test)
  # Honor the standard CTest opt-out. When BUILD_TESTING is explicitly OFF (typically set
  # by include(CTest)), create no test target and acquire no test framework. Left
  # undefined, tests are still created -- matching CTest's own default-on behavior.
  if(DEFINED BUILD_TESTING AND NOT BUILD_TESTING)
    # targets_resources() leaves such a target out, too.
    cmake_parse_arguments(PARSE_ARGV 0 args "" "TARGET" "")
    set_property(GLOBAL PROPERTY "_targets_skipped_${args_TARGET}" TRUE)
    return()
  endif()

  # Parse the keywords of a test together with those that every rule has. LABELS and ARGS would
  # otherwise take in a keyword behind them.
  _targets_parse_cpp_rule(0 EXECUTABLE "ALLOW_NO_TESTS;NO_MAIN" "SIZE;TIMEOUT;FRAMEWORK" "LABELS;ARGS")

  # CMake reads whether testing is enabled at the end of the directory. A project that another one
  # embeds leaves that to its parent.
  _targets_is_top_level(top)
  _targets_property(checked DIRECTORY PROPERTY _targets_checks_testing)
  if(top AND NOT checked)
    set_property(DIRECTORY PROPERTY _targets_checks_testing TRUE)
    cmake_language(DEFER CALL _targets_check_testing)
  endif()

  # Resolve the effective CTest TIMEOUT up front so a bad SIZE fails fast. An explicit TIMEOUT
  # wins; otherwise SIZE maps to a default (documented in _targets_test_size_timeout); with
  # neither, no timeout is set. A numeric TIMEOUT is required -- CTest expects seconds.
  set(_effective_timeout "")
  if(DEFINED args_TIMEOUT)
    if(NOT "${args_TIMEOUT}" MATCHES "^[0-9]+$")
      message(FATAL_ERROR
        "cpp_test: TIMEOUT '${args_TIMEOUT}' must be a non-negative integer number of seconds.")
    endif()
    set(_effective_timeout "${args_TIMEOUT}")
  elseif(DEFINED args_SIZE)
    _targets_test_size_timeout("${args_SIZE}" _effective_timeout)
  endif()

  # Default the IDE folder to "Tests" unless the caller set one explicitly. Detect presence
  # with DEFINED rather than truthiness so a falsey-but-valid folder name (e.g. a folder
  # literally named "0" or "OFF") is honored instead of silently triggering the default.
  if(NOT DEFINED args_FOLDER)
    set(args_FOLDER "Tests")
  endif()
  # Keep runtime dependencies and fixtures separate even for tests declared together. The
  # caller's own PROPERTIES come later and win.
  list(PREPEND args_PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/_tests/${args_TARGET}/$<CONFIG>")

  # Create the test executable. This validates all arguments, applies FOLDER and PROPERTIES, and
  # stages any DATA next to the test binary.
  _targets_add_cpp_target(cpp_test)

  # Link the GTest entry point -- every test needs it -- and register the tests with CTest.
  set_property(TARGET "${args_TARGET}" PROPERTY TARGETS_RULE TEST)
  # Explicit working directories are treated as declared inputs.
  set(workdir "$<TARGET_FILE_DIR:${args_TARGET}>")
  if(DEFINED args_WORKING_DIRECTORY)
    _targets_working_folder(workdir "${args_WORKING_DIRECTORY}")
  endif()
  if(NOT DEFINED args_FRAMEWORK)
    _targets_setting(args_FRAMEWORK TEST_FRAMEWORK)
  endif()
  if(NOT args_FRAMEWORK)
    set(args_FRAMEWORK gtest)
  endif()
  if(args_FRAMEWORK STREQUAL "gtest")
    _targets_acquire_gtest()
    if(args_NO_MAIN)
      target_link_libraries(${args_TARGET} PRIVATE GTest::gtest)
    else()
      target_link_libraries(${args_TARGET} PRIVATE GTest::gtest_main)
    endif()
  else()
    if(args_FRAMEWORK STREQUAL "catch2")
      if(NOT TARGET Catch2::Catch2)
        find_package(Catch2 CONFIG REQUIRED)
      endif()
      if(args_NO_MAIN)
        target_link_libraries(${args_TARGET} PRIVATE Catch2::Catch2)
      else()
        target_link_libraries(${args_TARGET} PRIVATE Catch2::Catch2WithMain)
      endif()
    elseif(args_FRAMEWORK STREQUAL "doctest")
      if(NOT TARGET doctest::doctest)
        find_package(doctest CONFIG REQUIRED)
      endif()
      target_link_libraries(${args_TARGET} PRIVATE doctest::doctest)
      if(NOT args_NO_MAIN)
        set(main "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}_doctest.cpp")
        _targets_write_if_different("${main}"
          "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN\n#include <doctest/doctest.h>\n")
        target_sources(${args_TARGET} PRIVATE "${main}")
      endif()
    elseif(NOT args_FRAMEWORK STREQUAL "none")
      message(FATAL_ERROR
        "cpp_test: '${args_TARGET}' has the FRAMEWORK ${args_FRAMEWORK}. Use one of: gtest, catch2, "
        "doctest, none.")
    endif()
    _targets_new_test()
    set(t_NAME "${args_TARGET}")
    set(t_COMMAND "${args_TARGET}")
    if(NOT "${args_ARGS}" STREQUAL "")
      string(APPEND t_COMMAND ";${args_ARGS}")
    endif()
    set(t_WORKING_DIRECTORY "${workdir}")
    if(NOT "${args_LABELS}" STREQUAL "")
      set(t_LABELS "${args_LABELS}")
    endif()
    if(NOT "${_effective_timeout}" STREQUAL "")
      set(t_TIMEOUT "${_effective_timeout}")
    endif()
    _targets_add_test()
    return()
  endif()

  _targets_discover_gtest("${args_TARGET}" "${workdir}")

  # The rest is up to a file that CTest reads after the list of the tests, because the build makes
  # this list. gtest_discover_tests(PROPERTIES) would keep only the first of several LABELS.
  set(properties "")
  if(NOT "${_effective_timeout}" STREQUAL "")
    string(APPEND properties " TIMEOUT ${_effective_timeout}")
  endif()
  if(NOT "${args_LABELS}" STREQUAL "")
    string(REPLACE "\\;" ";" labels "${args_LABELS}")  # A quoted list has several of them, too.
    string(APPEND properties " LABELS \"${labels}\"")
  endif()
  # What two programs have to agree on if they have a test of the same name.
  set(shared "${properties}")
  if(NOT "${args_DATA}" STREQUAL "" OR DEFINED args_WORKING_DIRECTORY)
    string(APPEND shared " in ${workdir}")
  endif()
  string(REGEX REPLACE "[$<>\";\\]" "_" shared "${shared}")
  set(content "# Generated by cpp_test()\nif(${args_TARGET}_TESTS)\n")
  if(properties)
    string(APPEND content
      "  set_tests_properties(\${${args_TARGET}_TESTS} PROPERTIES${properties})\n")
  endif()
  string(CONFIGURE [[
  foreach(test IN LISTS @args_TARGET@_TESTS)
    set(program "${_targets_program_${test}}")
    if(program AND NOT "${_targets_shared_${test}}" STREQUAL "@shared@"
       AND NOT _targets_told_${program}_@args_TARGET@)
      set(_targets_told_${program}_@args_TARGET@ TRUE)
      message(WARNING
        "The programs ${program} and @args_TARGET@ both have a test called ${test}. CTest gives both "
        "of these tests the working directory, labels and timeout of the second one. Rename one.")
    endif()
    set("_targets_program_${test}" "@args_TARGET@")
    set("_targets_shared_${test}" "@shared@")
  endforeach()
]] names @ONLY)
  string(APPEND content "${names}")
  if(NOT args_ALLOW_NO_TESTS)
    # A program without a case would pass although it tests nothing. This test fails for it. It has
    # the LABELS, so that ctest -L does not miss it.
    set(probe "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}_no_tests_probe.cmake")
    file(WRITE "${probe}"
      "message(FATAL_ERROR\n"
      "  \"cpp_test: test target '${args_TARGET}' registered zero GoogleTest cases. Its binary \"\n"
      "  \"defines no TEST()/TEST_F() (or a --gtest_filter matched nothing, or a mislink \"\n"
      "  \"dropped the test-registration translation unit), so CTest would otherwise report \"\n"
      "  \"success while testing nothing. Add the missing tests, or pass ALLOW_NO_TESTS to \"\n"
      "  \"cpp_test() if this target is intentionally empty.\")\n")
    # CTest does not know add_test(NAME ... COMMAND ...), nor CMAKE_COMMAND.
    string(APPEND content
      "else()\n"
      "  add_test(${args_TARGET}_no_tests_registered\n"
      "    \"${CMAKE_COMMAND}\" -P \"${probe}\")\n")
    if(properties)
      string(APPEND content
        "  set_tests_properties(${args_TARGET}_no_tests_registered PROPERTIES${properties})\n")
    endif()
  endif()
  set(file "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}_cpp_test_props.cmake")
  file(WRITE "${file}" "${content}endif()\n")
  set_property(DIRECTORY APPEND PROPERTY TEST_INCLUDE_FILES "${file}")
endfunction()

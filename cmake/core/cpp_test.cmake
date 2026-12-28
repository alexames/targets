# cpp_test(): a cpp_binary that links Google Test and registers its cases with CTest,
# together with the lazy acquisition of Google Test itself.

include_guard(GLOBAL)

get_filename_component(_TARGETS_CORE_DIR "${CMAKE_CURRENT_LIST_FILE}" PATH)
include("${_TARGETS_CORE_DIR}/cpp_target.cmake")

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
    # fails at generate time. The imported targets are therefore promoted to global scope, and
    # a project whose tests span sibling directories links them all.
    #
    # find_package's GLOBAL keyword (CMake >= 3.24) does the promotion. On older CMake each
    # imported target is promoted explicitly via IMPORTED_GLOBAL, which is only settable from
    # the directory that created the target -- here, this very directory, where find_package
    # just created them (guarding the already-global case, which cannot be re-set).
    if(CMAKE_VERSION VERSION_GREATER_EQUAL "3.24")
      find_package(GTest QUIET GLOBAL)
    else()
      find_package(GTest QUIET)
      if(GTest_FOUND)
        foreach(_targets_gtest_target
            GTest::gtest GTest::gtest_main GTest::gmock GTest::gmock_main)
          if(TARGET ${_targets_gtest_target})
            get_target_property(_targets_gtest_is_global
              ${_targets_gtest_target} IMPORTED_GLOBAL)
            if(NOT _targets_gtest_is_global)
              set_target_properties(${_targets_gtest_target}
                PROPERTIES IMPORTED_GLOBAL TRUE)
            endif()
          endif()
        endforeach()
      endif()
    endif()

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

# Call gtest_discover_tests() with the script that _targets_acquire_gtest() found for it.
function(_targets_discover_gtest)
  _targets_property(_GOOGLETEST_DISCOVER_TESTS_SCRIPT GLOBAL PROPERTY _targets_gtest_script)
  if(CMAKE_VERSION VERSION_EQUAL 3.31.0)
    set(CMAKE_ROOT "${CMAKE_BINARY_DIR}/_targets/cmake")
  endif()
  gtest_discover_tests(${ARGN})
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
  set(test_options ALLOW_NO_TESTS)
  set(test_values SIZE TIMEOUT)
  if(NOT TARGETS_LEGACY_KEYWORDS)
    list(APPEND test_options NO_MAIN)
    list(APPEND test_values FRAMEWORK)
  endif()
  _targets_parse_cpp_rule(0 EXECUTABLE "${test_options}" "${test_values}" "LABELS;ARGS")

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
    set(workdir "${args_WORKING_DIRECTORY}")
  endif()
  set_property(TARGET "${args_TARGET}" PROPERTY TARGETS_TEST_WORKING_DIRECTORY "${workdir}")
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
      message(FATAL_ERROR "cpp_test: unknown FRAMEWORK ${args_FRAMEWORK}")
    endif()
    set(extra "")
    if(args_LABELS)
      list(APPEND extra LABELS ${args_LABELS})
    endif()
    if(NOT "${_effective_timeout}" STREQUAL "")
      list(APPEND extra TIMEOUT "${_effective_timeout}")
    endif()
    targets_test(NAME "${args_TARGET}" COMMAND "${args_TARGET}" ${args_ARGS}
      WORKING_DIRECTORY "${workdir}" ${extra})
    return()
  endif()

  # Register the tests with CTest. WORKING_DIRECTORY and EXTRA_ARGS pass safely through
  # gtest_discover_tests:
  #   - WORKING_DIRECTORY: an explicit value wins; otherwise, when DATA was staged next to the
  #     binary, default to the binary's directory ($<TARGET_FILE_DIR:...>) so the test finds
  #     its data via a relative path. With neither, gtest_discover_tests uses its own default.
  #   - EXTRA_ARGS (from ARGS): passed to the test executable when CTest RUNS it. This is
  #     distinct from cpp_target's COMMAND_ARGUMENTS, which only sets the Visual Studio
  #     debugger's F5 arguments (VS_DEBUGGER_COMMAND_ARGUMENTS) and does not affect ctest.
  # TEST_LIST captures the names of the discovered tests so the remaining per-test properties
  # can be applied below.
  set(_discover_args ${args_TARGET} TEST_LIST ${args_TARGET}_TESTS)
  list(APPEND _discover_args WORKING_DIRECTORY "${workdir}")
  if(args_ARGS)
    list(APPEND _discover_args EXTRA_ARGS ${args_ARGS})
  endif()
  _targets_discover_gtest(${_discover_args})

  # Apply the TIMEOUT (from TIMEOUT/SIZE) and LABELS attributes to every discovered test, and --
  # unless ALLOW_NO_TESTS was given -- guard against a test binary that registered ZERO GoogleTest
  # cases. gtest_discover_tests discovers tests at BUILD time, so the individual CTest
  # tests do not exist at configure time and can be neither given properties nor counted directly
  # here. Both concerns are handled from ONE generated CTest include file that CTest processes at
  # test time, AFTER gtest's own discovery output has populated ${args_TARGET}_TESTS (this append
  # follows gtest_discover_tests' own TEST_INCLUDE_FILES append). In that file:
  #   - a non-empty ${args_TARGET}_TESTS gets the SIZE/TIMEOUT/LABELS properties.
  #     gtest_discover_tests' own PROPERTIES option is unusable for LABELS: it forwards each token
  #     verbatim to set_tests_properties, so a multi-valued LABELS list ('unit;fast') loses every
  #     label but the first, and the ';' is mangled into a broken command line on the Visual
  #     Studio generator. A plain quoted string in a script file has no such escaping to mangle.
  #   - an EMPTY ${args_TARGET}_TESTS registers an always-failing CTest test, so `ctest` goes red
  #     instead of silently reporting success for a suite that tested nothing. Zero cases is a
  #     clean (empty) discovery -- no TEST()/TEST_F(), a --gtest_filter that matched nothing, or a
  #     mislink that dropped the registration TU -- which CTest would otherwise pass over in
  #     silence. The failure runs a generated probe script whose message(FATAL_ERROR ...) names
  #     the target and points at the ALLOW_NO_TESTS opt-out.
  set(_prop_pairs "")
  if(NOT "${_effective_timeout}" STREQUAL "")
    string(APPEND _prop_pairs " TIMEOUT ${_effective_timeout}")
  endif()
  if(args_LABELS)
    string(APPEND _prop_pairs " LABELS \"${args_LABELS}\"")
  endif()

  # The empty-suite guard is on by default; ALLOW_NO_TESTS opts a deliberately test-free binary
  # out of it.
  set(_guard_empty TRUE)
  if(args_ALLOW_NO_TESTS)
    set(_guard_empty FALSE)
  endif()

  # Emit the include file when there are per-test properties to apply OR the empty-suite guard is
  # active; if neither applies (ALLOW_NO_TESTS with no SIZE/TIMEOUT/LABELS) there is nothing to do.
  if(NOT "${_prop_pairs}" STREQUAL "" OR _guard_empty)
    set(_prop_include "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}_cpp_test_props.cmake")

    if(_guard_empty)
      # A standalone probe script the failing CTest test runs; message(FATAL_ERROR ...) in
      # `cmake -P` mode prints the message and exits non-zero, so the test fails loudly.
      set(_probe "${CMAKE_CURRENT_BINARY_DIR}/${args_TARGET}_no_tests_probe.cmake")
      file(WRITE "${_probe}"
        "# Generated by cpp_test(): run as an always-failing CTest test when the\n"
        "# '${args_TARGET}' test binary registered zero GoogleTest cases.\n"
        "message(FATAL_ERROR\n"
        "  \"cpp_test: test target '${args_TARGET}' registered zero GoogleTest cases. Its binary \"\n"
        "  \"defines no TEST()/TEST_F() (or a --gtest_filter matched nothing, or a mislink \"\n"
        "  \"dropped the test-registration translation unit), so CTest would otherwise report \"\n"
        "  \"success while testing nothing. Add the missing tests, or pass ALLOW_NO_TESTS to \"\n"
        "  \"cpp_test() if this target is intentionally empty.\")\n")
    endif()

    # Assemble the include file body. ${args_TARGET} expands now (to the target name); the escaped
    # \${...} and the baked-in ${CMAKE_COMMAND} are left as literals to be resolved at test time
    # (CMAKE_COMMAND is NOT defined in CTest's script scope, so its path is embedded here). Both
    # paths are quoted to tolerate spaces.
    set(_content "")
    string(APPEND _content
      "# Generated by cpp_test(): apply per-test properties to the discovered\n")
    string(APPEND _content
      "# tests, and fail loudly when the binary registered zero GoogleTest cases (unless\n")
    string(APPEND _content
      "# ALLOW_NO_TESTS). CTest processes this at test time, after gtest populated the test list.\n")
    string(APPEND _content
      "if(${args_TARGET}_TESTS)\n")
    if(NOT "${_prop_pairs}" STREQUAL "")
      string(APPEND _content
        "  set_tests_properties(\${${args_TARGET}_TESTS} PROPERTIES${_prop_pairs})\n")
    endif()
    if(_guard_empty)
      string(APPEND _content
        "else()\n")
      # CTest processes this include file in its script scope, where add_test only accepts the
      # classic positional signature add_test(<name> <command> [args...]) -- the NAME/COMMAND
      # keyword form is a CMakeLists-only spelling and is silently misparsed here (the very form
      # gtest_discover_tests itself emits into its generated include). Name first, then the
      # command and its args.
      string(APPEND _content
        "  add_test(${args_TARGET}_no_tests_registered\n")
      string(APPEND _content
        "    \"${CMAKE_COMMAND}\" -P \"${_probe}\")\n")
      if(NOT "${_prop_pairs}" STREQUAL "")
        # Carry LABELS onto the guard test too, so a label-filtered `ctest -L <label>` still
        # surfaces the empty suite instead of silently running nothing.
        string(APPEND _content
          "  set_tests_properties(${args_TARGET}_no_tests_registered PROPERTIES${_prop_pairs})\n")
      endif()
    endif()
    string(APPEND _content
      "endif()\n")

    file(WRITE "${_prop_include}" "${_content}")
    set_property(DIRECTORY APPEND PROPERTY TEST_INCLUDE_FILES "${_prop_include}")
  endif()
endfunction()

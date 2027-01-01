# Migration

- [From plain CMake](#from-plain-cmake)
- [From Bazel](#from-bazel)

## From plain CMake

You can convert one target at a time. Rules make ordinary targets, so converted ones and others can
link each other.

```cmake
# Before
add_library(Parser src/parser.cpp src/tokens.cpp)
target_include_directories(Parser
    PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:include>
    PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_compile_definitions(Parser PUBLIC PARSER_VERSION=2)
target_link_libraries(Parser PUBLIC fmt::fmt PRIVATE spdlog::spdlog)
if(WIN32)
    target_sources(Parser PRIVATE src/files_win32.cpp)
    target_link_libraries(Parser PRIVATE shlwapi)
else()
    target_sources(Parser PRIVATE src/files_posix.cpp)
endif()
set_target_properties(Parser PROPERTIES CXX_STANDARD 20 FOLDER Libraries)

add_executable(ParserTest test/parser_test.cpp)
target_link_libraries(ParserTest PRIVATE Parser GTest::gtest_main)
gtest_discover_tests(ParserTest)
```

```cmake
# After
cpp_library(
    TARGET Parser
    HEADER_DIR include
    SOURCE_DIR src
    SOURCES
        PUBLIC
            parser/parser.h
        PRIVATE
            parser.cpp
            tokens.cpp
            tokens.h
            WINDOWS
                files_win32.cpp
            DEFAULT
                files_posix.cpp
    DEFINITIONS
        PUBLIC
            PARSER_VERSION=2
    DEPENDENCIES
        PUBLIC
            fmt::fmt
        PRIVATE
            spdlog::spdlog
            WINDOWS
                shlwapi
    CXX_STANDARD 20
    FOLDER Libraries
)

cpp_test(
    TARGET ParserTest
    SOURCES
        test/parser_test.cpp
    DEPENDENCIES
        Parser
)
```

1. Load Targets after `project()`, and move settings of the whole project into
   [`targets_configure()`](API.md#project-settings).
2. Convert libraries. List all headers, the private ones too. The include directories follow from
   `HEADER_DIR` and `SOURCE_DIR`.
3. Convert programs and tests. Their lists have no `PUBLIC` and `PRIVATE`.
4. Replace `if(WIN32)` around parts of a target with
   [platform keywords](API.md#platform-conditional-entries). For an option of the project, fill a
   variable before the call: `DEPENDENCIES PUBLIC fmt::fmt ${optional}`.
5. Replace `add_custom_command()` with [`genrule()`](GENERATED_FILES.md#coming-from-bazel-or-from-add_custom_command).
6. Replace `add_subdirectory()` calls with [`targets_import_all()`](API.md#labels-and-directories), and
   use labels such as `MyProject::Core::Parser` between directories.
7. Replace `install()`, the config files and CPack with [`targets_package()`](API.md#targets_package).

A build that worked before may now report includes. Usually a dependency was missing, and the build
worked because another target brought the headers along. `targets_configure(INCLUDE_CHECKS OFF)` puts
this off.

The rules differ from the commands of CMake in these points:

- Each target has a C++ standard, 23 unless the project chooses another one, and does without the extensions
  of the compiler. `set(CMAKE_CXX_EXTENSIONS ON)` ahead of the rules allows them.
- A library is static unless it says `SHARED`. `BUILD_SHARED_LIBS` has no effect. For an option of the
  project, put the word into a variable: `cpp_library(TARGET Parser ${kind} ...)`.
- For the include checks, a header that `configure_file()` writes is a file like any other. List it with its
  full path, and its folder as an include directory:

  ```cmake
  configure_file(config.h.in config.h)
  cpp_library(
      TARGET Parser
      SOURCES
          PUBLIC
              parser/parser.h
              "${CMAKE_CURRENT_BINARY_DIR}/config.h"
          PRIVATE
              parser.cpp
      INCLUDES
          PUBLIC
              "${CMAKE_CURRENT_BINARY_DIR}"
  )
  ```

- In a package, a library has the name of its label, such as `MyProject::Core::Parser`. If other projects
  know it as `MyProject::Parser`, keep that name with `PROPERTIES EXPORT_NAME Parser`.

## From Bazel

| Bazel | Targets |
| --- | --- |
| `cc_library`, `cc_binary`, `cc_test` | `cpp_library()`, `cpp_binary()`, `cpp_test()` |
| `name` | `TARGET` |
| `hdrs`, `srcs` | `SOURCES PUBLIC`, `SOURCES PRIVATE` |
| `deps`, `implementation_deps` | `DEPENDENCIES PUBLIC`, `DEPENDENCIES PRIVATE` |
| `includes`, `strip_include_prefix` | `HEADER_DIR`, or `INCLUDES PUBLIC` for another directory |
| `defines`, `local_defines` | `DEFINITIONS PUBLIC`, `DEFINITIONS PRIVATE` |
| `copts` | `COPTS` |
| `linkopts` | `LINKOPTS`. For a library, `LINKOPTS PUBLIC` reaches the programs that link it. |
| `data` | `DATA` of the program or test. That of a library does not reach them. |
| `size`, `timeout`, `tags`, `args` of tests | `SIZE`, `TIMEOUT` in seconds, `LABELS`, `ARGS` |
| `select()` | [Platform keywords](API.md#platform-conditional-entries) |
| `genrule` | [`genrule()`](GENERATED_FILES.md#coming-from-bazel-or-from-add_custom_command) |
| `cc_proto_library`, `cc_grpc_library` | `protobuf_cpp_library()`, `grpc_cpp_library()` |
| `pkg_tar`, `pkg_zip` | [`targets_package()`](API.md#targets_package) |
| `//audio:mixer` | `Engine::Audio::Mixer` for the target `Mixer` in `Source/Audio` of the project `Engine` |
| `.bazelrc`, `MODULE.bazel` | [`targets_configure()`](API.md#project-settings), and vcpkg for the packages |
| `BUILD` | `CMakeLists.txt` |
| `bazel build //...`, `bazel test //...` | `cmake --build build`, `ctest --test-dir build` |
| `--disk_cache`, `--remote_cache` | [ccache or sccache](API.md#targets_enable_compiler_cache), and [`genrule(CACHEABLE)`](GENERATED_FILES.md#sharing-results-between-checkouts) |

- Includes start at the top of the workspace in Bazel, and at the `HEADER_DIR` of a library in Targets. To
  keep the lines `#include "audio/mixer.h"` and the directories as they are, write
  `targets_configure(SOURCE_ROOT . HEADER_DIR "${CMAKE_CURRENT_SOURCE_DIR}")` in the top-level file, and name
  the headers from there: `SOURCES PUBLIC audio/mixer.h PRIVATE mixer.cpp` in `audio/CMakeLists.txt`.
  Generated ones need the folder, too: `OUTPUTS audio/version.h` for a `genrule()`, and
  `PROTO_ROOT_DIR ..` for the schemas of a folder.
- `data` keeps its folders in Bazel. `DATA testdata/a.txt` puts `a.txt` beside the program. For another folder,
  use [`targets_resources(DESTINATION audio/testdata)`](API.md#targets_resources).
- The name of a target is unique in the whole build, not only in its directory.
- `visibility` has no counterpart. Every target can depend on every other.
- A target can include the headers of its direct dependencies only, as with `layering_check`.
- Tools run in a private folder, not in a sandbox. Tests run in a folder with their `DATA`.
- Two directories should not depend on each other, even if their targets form no circle. Move one of the
  targets.

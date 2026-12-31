# Migration

- [Upgrading from 0.15](#upgrading-from-015)
- [Upgrading from 0.13.0](#upgrading-from-0130)
- [Upgrading from 0.12](#upgrading-from-012)
- [From plain CMake](#from-plain-cmake)
- [From Bazel](#from-bazel)

## Upgrading from 0.15

### What to change

| If your project | then |
| --- | --- |
| uses something that is new in 0.16 | ask for that version: `find_package(Targets 0.16 CONFIG REQUIRED)`. A request for 0.15 finds it, too. |
| has `PRIVATE` in a `cpp_binary()` or `cpp_test()` | delete the word. These lists are [plain](API.md#public-and-private). This works with 0.15.0, too. |
| sets `CMAKE_CXX_STANDARD` | check that it is the one you want. The rules used to ignore it and to compile as C++23. |
| installs data or shared libraries of a program itself | remove those `install()` rules if the program has `INSTALL`. See [packages](#packages). |
| installs the component `Unspecified` | install `Runtime` and `Development` instead, or set `CMAKE_INSTALL_DEFAULT_COMPONENT_NAME`. |
| uses targets named `_headers_...`, or a folder of that name | use the headers themselves. They are no longer copied into the build directory. |
| has a file next to its headers with the name of a standard header, such as `VERSION` | move one of them. The folder of the headers is on the include path now, and Windows and macOS ignore case. |
| calls `target_include_directories()` for a rule, and builds with Visual Studio | declare the headers that it includes from there. Only builds with Ninja and Makefiles used to report them. |
| builds with MSVC and ccache, and removes `/Zi` from the flags for Debug | add `/Z7` there if you want debug information. It is no longer added by itself, but replaces `/Zi`. |
| embeds another project that uses Targets | call `targets_configure()` in that project if it needs settings. It does not get yours. |
| calls `targets_configure()` after a rule | move the call in front of the first rule. A warning names the rules that miss its settings. |
| has mistakes that went unnoticed | correct them where CMake stops now: a file under `DATA` that does not exist, a word in a list that is almost the name of an argument, such as `DEPENDENCY`, a `SOURCE_ROOT` without a folder, unknown arguments of `find_targets()`, and a folder that this or `import_all()` cannot find. |
| has a relative `NAMESPACE_ROOT` | check the labels. It starts at the `CMakeLists.txt` now. It used to have no effect or to be an error. |
| has a test with a relative `WORKING_DIRECTORY` | write `${CMAKE_CURRENT_BINARY_DIR}/<folder>` for one in the build directory. If the `CMakeLists.txt` has a folder of that name beside it, the relative path means that one now. |
| has a `PUBLIC` header outside of `HEADER_DIR` in a library with `INSTALL` or `EXPORT` | move it, or add its folder to `INCLUDES PUBLIC`. The package used to lack this header without a word. |
| has `NO_DEFAULT_FLAGS` in a rule | check the C++ standard. It is that of the project now. The keyword used to drop it. |
| has `SOVERSION` without `VERSION` | remove it if the library should keep its name. It used to be ignored. |
| has a list in quotes under `ARGS` or `COMMAND`, as in `ARGS "${flags}"` | leave out the quotes. In quotes, it is a single argument now. |
| has a `project()` in a folder below `SOURCE_ROOT` | add the folders below it there. `targets_import_all()` leaves to each project what of it belongs to the build. |
| starts programs in the debugger of Visual Studio | set `WORKING_DIRECTORY` for those that need another folder than their own. |
| has a rule and a folder of the same name, and lists it under `DATA` or `FILES` | write `./<folder>` for the folder. The name alone stands for the files of the rule. |
| calls `targets_import_all()` with a folder | leave the folder out, or call `import_all(<folder>)`. It used to be ignored. |
| makes an alias for an `embed_binary()` or `flatbuffer_cpp_library()` | remove it if it is the [label](API.md#labels-and-directories) of the library, such as `Engine::Assets::Images`. The rules make that one themselves now. |
| calls `cmake_regenerate.py --include-dir <folder>` | add the target that has the folder: `--include-dir <folder>=<target>`. |
| calls `targets_split_visibility(EXECUTABLE ...)` with `PRIVATE` | leave out the word there, too. |
| calls `targets_deploy_claude_skills()` | call [`targets_deploy_skills()`](API.md#targets_deploy_skills), which knows more agents. |

This is all that most projects need. The sections below have the details for generated files and
packages. These calls and variables became simpler:

| Before | Now |
| --- | --- |
| `set(TARGETS_MSVC_EDIT_AND_CONTINUE OFF)`, `set(TARGETS_STAGE_RUNTIME_DLLS OFF)`, ... | [`targets_configure(EDIT_AND_CONTINUE OFF STAGE_RUNTIME_DLLS OFF)`](API.md#project-settings). The variables still work. |
| `HEADER_DIR` in each library | `targets_configure(HEADER_DIR ...)` |
| `HEADER_DIR include` together with `INCLUDES PUBLIC include/` | `HEADER_DIR include` |
| `find_package()` for each dependency | `targets_configure(DEPENDENCIES "fmt CONFIG" ...)` |
| `add_custom_command()` with `add_dependencies()` | [`genrule()`](GENERATED_FILES.md) |
| `install(DIRECTORY ...)`, `install(FILES ...)`, `include(CPack)` | [`targets_package()`](API.md#targets_package) |

### Generated files

`targets_codegen()` still works. [`genrule()`](GENERATED_FILES.md) is the new name, and does more.

- A script under `TOOL` runs as a copy, with the Python that builds use and without the packages of
  `pip install --user`. List the modules that it imports from its folder under `INPUTS`.
- The tool gets a relative path for each absolute one in `ARGUMENTS` and `ENVIRONMENT`. One that changes
  its working directory has to make them absolute first, for example with `os.path.abspath()`.
- A semicolon in an argument reaches the tool. Remove a backslash that you put in front of it.
- An argument that contains a generator expression is now split at semicolons, so
  `$<TARGET_PROPERTY:Core,COMPILE_DEFINITIONS>` gives the tool one argument for each definition. To pass
  a list as a single one, join it with another character: `$<JOIN:$<TARGET_PROPERTY:...>,|>`. An empty
  argument is left out.
- Words such as `<INPUT>` in `ARGUMENTS`, `OUTPUTS` and `ENVIRONMENT` are placeholders.
- An input that is a folder, or that neither exists nor is made by an earlier rule, is an error
  when CMake runs.
- The property `TARGETS_GENERATED_FILES` holds full paths.
- Results that 0.15 has put into the cache are not used again. They disappear after 30 days.

The schema rules and `embed_binary()` work the same way now:

- `flatc` and `protoc` find only the schemas that the rule and its `DEPENDENCIES` declare.
- `FLAGS` that make them write further files, such as `--descriptor_set_out`, are an error. Use a
  `genrule()` for these files.
- The C++ standard, definitions and options of the project apply to the libraries. Those of
  `protobuf_cpp_library()` used to be C++17 in any case, and now are at least that.
- `embed_binary()` makes the `.cpp` files during the build.

### Packages

- Before 1.0, a package satisfies only requests for the same minor version: 1.2 for 1.0, but not 0.2 for
  0.1. `COMPATIBILITY SameMajorVersion` in `targets_package()` keeps the former rule.
- `INSTALL` on a program also installs its `DATA` and the shared libraries that it needs. Programs with
  different files of one name cannot share `bin`. Remove `INSTALL` there, and give each a folder with
  `targets_package(BINARIES INTO <folder> <program> ...)`.
- A library with `INSTALL` or `EXPORT` cannot be in a `targets_package()` of another name as well. Remove
  the word from the rule.
- What `INSTALL` and `EXPORT` install has the components `Runtime` and `Development`, unless the project
  sets `CMAKE_INSTALL_DEFAULT_COMPONENT_NAME`.
- `targets_package()` stops if it cannot tell from which package a target comes that an exported library
  needs. Name the package under `DEPENDENCIES`, as in `"fmt CONFIG"`. With `INSTALL`, this is a warning.
- The config finds external packages by itself, so most projects need none of their own any more. A
  `<Project>Config.cmake` that your project makes in `PROJECT_BINARY_DIR` is still the one that the package
  has. To replace it, remove the code that makes it, delete the file, and move `find_dependency()` calls
  that ask for a version to `DEPENDENCIES`.
- A slash at the end of a folder counts: `targets_package_files(DIRECTORIES Templates/)` installs the files
  in it. Without the slash, it installs the folder.
- `targets_package_files()` stops if the package does not exist, or a file.
- Archives hold every component of their packages, also one that only `targets_package_files(COMPONENT)`
  names.
- `targets_distribution()` turns `CPACK_VERBATIM_VARIABLES` on. Write `\\\\` in the value of a `CPACK_*`
  variable as `\\`, or set it to `OFF` before the call.
- `EXPORT_NAME` is all that follows the name of the package, as in `Engine::mixer`. It used to replace the
  last part of the label. The former names still work.
- If `HEADER_DIR` is inside of another public include directory, headers are installed by their longer name:
  `include/audio/mixer.h` instead of `include/mixer.h`. Projects that use the config find both.
- `RUNTIME_DEPENDENCIES AUTO` takes the runtime library of Visual C++ from the folder that Visual Studio
  has for it, and nothing else from the folder of Windows.

## Upgrading from 0.13.0

Since 0.14.0, every build [checks the declared inputs](API.md#declared-build-inputs).

1. Install Python 3 on each computer that builds. A copy of Targets in your repository needs `tools/`
   next to `cmake/`. Provide Google Test as a package, or use `FRAMEWORK none`.
2. Configure a new build directory, and run `cmake --build build --target targets_audit --config Release`.
   It lists every include that breaks a rule.
3. For a header of the target itself, add it to `SOURCES`. For one of another target, add that target
   to `DEPENDENCIES`: under `PUBLIC` if a public header includes it, and else under `PRIVATE`. For a
   `PRIVATE` header of another target, use its public interface instead, or make the header `PUBLIC`.

   ```cmake
   cpp_library(
       TARGET Parser
       SOURCES
           PUBLIC
               parser.h         # includes a header of Tokens
           PRIVATE
               parser.cpp       # includes a header of Logging
               parser_impl.h
       DEPENDENCIES
           PUBLIC
               Tokens
           PRIVATE
               Logging
   )
   ```

4. Declare imported schemas, the scripts and data that a generator reads (`INPUTS`), and the environment
   variables that it needs (`ENVIRONMENT`).
5. Declare the files that a test reads with `DATA`. Each test runs in a folder of its own.
6. Install to an empty folder, and build a project that uses it. Only declared headers are installed.

`targets_configure(INCLUDE_CHECKS OFF)` lets you do the rest first.

## Upgrading from 0.12

| Before | Now |
| --- | --- |
| `INSTALL` installed whole include directories | It installs declared headers. List them under `SOURCES PUBLIC`, or add folders with [`targets_package_files()`](API.md#targets_package_files). |
| Installed targets had the name of the first directory | They have the name that they have in the build. The old name still works if it is unambiguous. |
| `TARGETS_SOURCE_DIR` | It still sets where imports start. `targets_configure(SOURCE_ROOT src)` also sets labels and IDE folders, so check the names that other projects use. |
| `HEADERS`, and `SOURCES` of a library without a keyword | They still work. Use `SOURCES PUBLIC` and `SOURCES PRIVATE`. |

Some words are arguments now: `OBJECT`, `COMPILE_FEATURES`, `NO_DEFAULT_FLAGS`, `NO_WERROR`,
`NO_LTO`, `NO_PIC`, `NO_MAIN` and `FRAMEWORK`. If a project has one of them as a value, for example as a
definition, turn the new arguments off for a directory:

```cmake
set(TARGETS_LEGACY_KEYWORDS ON)
add_subdirectory(legacy)
unset(TARGETS_LEGACY_KEYWORDS)
```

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

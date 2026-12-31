# Configuration

The top-level `CMakeLists.txt` configures the project once, after `project()` and before any rule:

```cmake
# CMakeLists.txt
cmake_minimum_required(VERSION 3.20)
project(Engine VERSION 1.2.0 LANGUAGES CXX)
find_package(Targets CONFIG REQUIRED)

targets_configure(
    CXX_STANDARD 20
    WARNINGS strict
    DEFINITIONS
        WINDOWS
            NOMINMAX
    COMPILER_CACHE AUTO
    TESTING
    DEPENDENCIES
        "fmt CONFIG"
)
targets_import_all()
```

`targets_import_all()` adds each directory below `SOURCE_ROOT` that has a `CMakeLists.txt`.

If Targets is a folder of the repository, `add_subdirectory(third_party/targets)` and `include(Targets)` take
the place of `find_package(Targets)`. After `FetchContent_MakeAvailable(targets)`, it is
`include("${targets_SOURCE_DIR}/cmake/Targets.cmake")`.

## Settings

A switch stands alone, or takes `ON` or `OFF`. All are optional.

| Setting | Default | |
| --- | --- | --- |
| `SOURCE_ROOT <dir>` | `Source` | Where labels start |
| `HEADER_DIR <dir>` | `Include` | Where `SOURCES PUBLIC` are, relative to each `CMakeLists.txt`. `.` for headers beside the sources. |
| `DEPENDENCIES "<package> <arguments>"...` | | `find_package(... REQUIRED)` for each |
| `CXX_STANDARD <n>` | `CMAKE_CXX_STANDARD`, else 23 | |
| `DEFINITIONS`, `COPTS`, `LINKOPTS` | | For each target, as `PRIVATE` |
| `WARNINGS <off\|default\|strict>` | `default` | Those that the compiler always gives |
| `WERROR` | off | |
| `SANITIZERS <name>...`, `LTO` | off | |
| `REPRODUCIBLE` | off | Same sources, same bytes, in any folder |
| `COMPILER_CACHE <OFF\|AUTO\|REQUIRED>` | off | ccache or sccache. Needs Ninja or Makefiles. |
| `CODEGEN_CACHE <dir\|OFF>` | a folder of the user | For `genrule(CACHEABLE)` |
| `TESTING` | off | Needed for `cpp_test()`. `-DBUILD_TESTING=OFF` leaves out the tests. `TESTING ${PROJECT_IS_TOP_LEVEL}` leaves them out where another project embeds this one (from CMake 3.21 on). |
| `TEST_FRAMEWORK <gtest\|catch2\|doctest\|none>` | `gtest` | |
| `INCLUDE_CHECKS` | on | Leave it on |
| `STAGE_RUNTIME_DLLS`, `IDE_FOLDERS`, `EDIT_AND_CONTINUE` | on | |
| `COMPILE_COMMANDS`, `SCAN_FOR_MODULES`, `POSITION_INDEPENDENT_CODE` | off | |

- An argument of a rule overrides the setting: `CXX_STANDARD 17`, `NO_WERROR`, `NO_LTO`, `NO_PIC`,
  `WARNINGS default`, `SANITIZERS OFF`, or `NO_DEFAULT_FLAGS` for all options.
- `cmake -DTARGETS_<SETTING>=<value>` overrides it for one build directory, for example
  `-DTARGETS_SANITIZERS=address`. Prefer this to a change of the file for an experiment. It works for the
  compiling settings, `COMPILER_CACHE`, `CODEGEN_CACHE`, `HEADER_DIR`, `INCLUDE_CHECKS`,
  `STAGE_RUNTIME_DLLS` and `TEST_FRAMEWORK`. It is for the command line and presets. In a `CMakeLists.txt`,
  use `targets_configure()`.
- The call belongs into the `CMakeLists.txt`, not into a function, and in front of the first rule.
- A project that is embedded in another one keeps its own settings.
- All lists accept platform keywords, but not in the values of `-DTARGETS_<SETTING>`.

## Tests

`ctest --test-dir build -C Release` runs them, `-R <pattern>` or `-L <label>` some of them. Test frameworks come
from packages. Targets does not download them.

`targets_test()` registers any other command:

```cmake
targets_test(
    NAME player_help
    COMMAND Player --help
    TIMEOUT 10
    LABELS
        smoke
)
```

It also takes `DEPENDENCIES`, `WORKING_DIRECTORY`, `ENVIRONMENT`, `EXPECTED_FAILURE`, `RUN_SERIAL` and the fixture
properties of CTest.

## Checks for the whole project

After the last rule, `targets_validate(NO_TEST_DEPENDENCIES NO_UNRESOLVED_DEPENDENCIES)` stops if a library or
program depends on a test, or on a label that does not exist. `NO_CYCLES` and
`NO_ABSOLUTE_INSTALL_PATHS` are two more checks.

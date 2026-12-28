# Migration Guide

## Upgrading from 0.15

### Generated files

`targets_codegen()` still works. [`genrule()`](GENERATED_FILES.md) is the new name, and does more.

- An argument that contains a generator expression is split at semicolons, and left out if it is
  empty.
- Words such as `<INPUT>` in `ARGUMENTS`, `OUTPUTS` and `ENVIRONMENT` are placeholders.
- Paths in `ENVIRONMENT` lead to the private folder of the tool, as those in `ARGUMENTS` did
  already. They are relative there.
- An input that is a folder, or that neither exists nor is made by an earlier rule, is an error
  when CMake runs.
- The property `TARGETS_GENERATED_FILES` holds full paths.
- Results in the old cache folder are not used again. You can delete the folder.

The schema rules and `embed_binary()` work the same way now:

- `flatc` and `protoc` find only the schemas that the rule and its `DEPENDENCIES` declare.
- `FLAGS` that make them write further files, such as `--descriptor_set_out`, are an error. Use a
  `genrule()` for these files.
- The C++ standard, definitions and options of the project apply to the libraries. Those of
  `protobuf_cpp_library()` used to be C++17 in any case, and now are at least that.
- `embed_binary()` makes the `.cpp` files during the build.

### Packages

- Before 1.0, a version of Targets satisfies only requests for the same minor version. Ask for the
  version that you use, as in `find_package(Targets 0.16 CONFIG REQUIRED)`.
- The same now goes for the packages of your project. `COMPATIBILITY SameMajorVersion` in
  `targets_package()` keeps the former rule.
- `INSTALL` on a program also installs its `DATA` and the shared libraries that it needs. Remove
  `install()` rules that did this.
- What `INSTALL` and `EXPORT` install has the components `Runtime` and `Development`. It had none, so
  scripts that install the component `Unspecified` need a change.
- The config finds external packages by itself. Remove `find_dependency()` calls that you added, or
  keep them in `DEPENDENCIES` if they ask for a version.
- `targets_package_files()` stops if the package does not exist, or a file.

## Upgrading from 0.13.0

Targets 0.14.0 checks declared inputs on every build. There is no
opt-out. For older projects, also review the [0.13.0 changes](#upgrading-from-012).

1. Install Python 3 on each build host. If you vendor Targets, copy `tools/`
   alongside `cmake/`. Provision Google Test before configuring projects that
   use the default `cpp_test` framework. Use `FRAMEWORK none` for standalone tests.
2. Configure a fresh build with the new Targets checkout and your usual toolchain.
   Run `cmake --build build --target targets_audit --config Release`. Substitute
   your build directory and configuration. The audit scans available files,
   including inactive conditional branches. Build generated files and rerun it.
3. Fix each reported include at its source. For an undeclared project header,
   add it to the owning rule's `SOURCES`. Use `PUBLIC` under `HEADER_DIR` for the
   library interface and `PRIVATE` under `SOURCE_DIR` for implementation files.
   For private-file violations, use the owner's public API or deliberately expose
   a shared header. Adding a search path alone cannot grant access.
4. Declare the owner as a direct dependency. For example, if `Parser.hpp`
   includes a header from `Tokens` and only `Parser.cpp` uses `Logging`, write

   ```cmake
   cpp_library(TARGET Parser
     SOURCES PUBLIC Parser.hpp PRIVATE Parser.cpp ParserImpl.hpp
     DEPENDENCIES PUBLIC Tokens PRIVATE Logging)
   ```

5. Declare imported schemas locally or through direct schema dependencies.
   For `genrule`, list scripts and data in `INPUTS`,
   extra outputs in `BYPRODUCTS`, and required variables in `ENVIRONMENT`.
   The temporary working tree applies even with caching disabled. See
   [generator behavior](GENERATED_FILES.md#sharing-results-between-checkouts) before enabling
   `CACHEABLE`.
6. Declare runtime test files with `DATA` on `cpp_test`. Tests now have separate
   default working directories. Check relative paths and any custom launch scripts.
7. Build and run tests, install to a clean prefix, and build a downstream consumer.
   `INSTALL` now stages declared public headers and generated export headers.
   Install additional files explicitly with `install(FILES ...)` or
   `targets_package_files` for a package.

## Upgrading from 0.12

The 0.13.0 roadmap additions are opt-in. Keep existing project(), import_all(), INSTALL
and EXPORT calls while upgrading. Test the current installation and a clean
downstream consumer before adopting the new package path.

| Existing contract | Upgrade path |
| --- | --- |
| Whole public include trees installed by INSTALL | In 0.13.0 only, keep INSTALL for the same tree. To switch, enumerate public files under HEADER_DIR and use targets_package_files for additional trees. Remove INSTALL on the migrated targets. |
| First-directory aliases emitted by older export sets | Both the correct per-directory name and the old unambiguous name work through find_package. Move clients to the build-tree spelling. |
| TARGETS_SOURCE_DIR custom import path | Leave it alone for the original aliases. Use targets_configure(SOURCE_ROOT src) to align discovery, IDE folders and namespaces. Check downstream target names before switching. |
| Compiled header-only libraries | No change. Select INTERFACE only for a pure usage interface with no build-only requirements. |
| Bare SOURCES or HEADERS | Existing deprecation policy continues. Prefer SOURCES PUBLIC for public headers and PRIVATE for private headers and translation units. |
| Resource staging on relink | DATA now refreshes on each target build. Keep different files at distinct destination paths. |

### Keyword collisions

CMake parses keywords even inside quoted argument lists. Projects using OBJECT,
INTERFACE, COMPILE_FEATURES, NO_DEFAULT_FLAGS, NO_WERROR, NO_LTO, NO_PIC, NO_MAIN
or FRAMEWORK as literal values in older rules can retain the previous grammar
for those calls. For example

```cmake
set(TARGETS_LEGACY_KEYWORDS ON)
add_subdirectory(legacy)
unset(TARGETS_LEGACY_KEYWORDS)
```

This switch disables the new cpp rule keywords in the affected scope. A narrow
alternative is to pass the value with a native target command after declaration.

## Migrating from Raw CMake to Targets

This guide helps you migrate an existing CMake project to use the Targets library.

### Before and After Comparison

#### Before (Raw CMake)

```cmake
# Library
add_library(MyLib
    src/mylib.cpp
    src/utils.cpp
    include/mylib.h
)

target_include_directories(MyLib
    PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:include>
    PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
)

target_compile_definitions(MyLib
    PUBLIC
        MYLIB_VERSION=1
    PRIVATE
        MYLIB_INTERNAL
)

target_link_libraries(MyLib
    PUBLIC
        fmt::fmt
    PRIVATE
        spdlog::spdlog
)

target_compile_features(MyLib PUBLIC cxx_std_20)

# Executable
add_executable(MyApp
    src/main.cpp
)

target_link_libraries(MyApp
    PRIVATE
        MyLib
)

set_target_properties(MyApp PROPERTIES
    VS_DEBUGGER_WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}/assets"
    FOLDER "MyProject/Apps"
)

# Test
add_executable(TestMyLib
    test/test_mylib.cpp
)

target_link_libraries(TestMyLib
    PRIVATE
        MyLib
        GTest::gtest_main
)

include(GoogleTest)
gtest_discover_tests(TestMyLib)
```

#### After (Using Targets)

```cmake
cpp_library(
    TARGET MyLib
    SOURCES
        PUBLIC
            mylib.h
        PRIVATE
            src/mylib.cpp
            src/utils.cpp
    HEADER_DIR include
    INCLUDES
        PUBLIC
            include/
    DEFINITIONS
        PUBLIC
            MYLIB_VERSION=1
        PRIVATE
            MYLIB_INTERNAL
    DEPENDENCIES
        PUBLIC
            fmt::fmt
        PRIVATE
            spdlog::spdlog
    CXX_STANDARD 20
)

cpp_binary(
    TARGET MyApp
    SOURCES
        src/main.cpp
    DEPENDENCIES
        MyLib
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}/assets"
    FOLDER "MyProject/Apps"
)

cpp_test(
    TARGET TestMyLib
    SOURCES
        test/test_mylib.cpp
    DEPENDENCIES
        MyLib
)
```

### Migration Steps

#### 1. Update Root CMakeLists.txt

Add Targets dependency:

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyProject)

# Add Targets
find_package(Targets CONFIG REQUIRED)
include(Targets)

# Rest of your configuration...
```

#### 2. Update vcpkg.json (if using vcpkg)

```json
{
  "dependencies": [
    "targets",
    "fmt",
    "spdlog"
  ],
  "vcpkg-configuration": {
    "overlay-ports": ["../targets/ports"]
  }
}
```

Note: During development, use overlay-ports to reference your local Targets repository.

#### 3. Convert Library Targets

For each `add_library()`:

```cmake
# Before
add_library(MyLib src/a.cpp src/b.cpp)
target_include_directories(MyLib PUBLIC include/)
target_link_libraries(MyLib PUBLIC fmt::fmt)

# After
cpp_library(
    TARGET MyLib
    SOURCES PRIVATE src/a.cpp src/b.cpp
    INCLUDES PUBLIC include/
    DEPENDENCIES PUBLIC fmt::fmt
)
```

#### 4. Convert Executable Targets

For each `add_executable()`:

```cmake
# Before
add_executable(MyApp src/main.cpp)
target_link_libraries(MyApp PRIVATE MyLib)

# After
cpp_binary(
    TARGET MyApp
    SOURCES src/main.cpp
    DEPENDENCIES MyLib
)
```

#### 5. Convert Test Targets

For each test executable:

```cmake
# Before
add_executable(TestMyLib test/test.cpp)
target_link_libraries(TestMyLib PRIVATE MyLib GTest::gtest_main)
gtest_discover_tests(TestMyLib)

# After (cpp_test auto-links GTest::gtest_main and runs gtest_discover_tests for you)
cpp_test(
    TARGET TestMyLib
    SOURCES test/test.cpp
    DEPENDENCIES MyLib
)
```

#### 6. Leverage Namespace Aliasing

If your project uses subdirectories:

```cmake
# Before
add_subdirectory(Core)
add_subdirectory(Rendering)

add_executable(MyApp src/main.cpp)
target_link_libraries(MyApp PRIVATE Core Rendering)

# After
import_all("${CMAKE_CURRENT_SOURCE_DIR}/Source")

cpp_binary(
    TARGET MyApp
    SOURCES src/main.cpp
    DEPENDENCIES
        MyProject::Core::Engine
        MyProject::Rendering::Graphics
)
```

### Common Patterns

#### Pattern: Header-Only Libraries

```cmake
cpp_library(
    TARGET MyHeaderLib
    SOURCES
        PUBLIC
            myheaderlib.h
    HEADER_DIR include
    INCLUDES
        PUBLIC
            include/
)
# With no PRIVATE translation unit to compile, this gets the placeholder TU and builds
# as a STATIC library
```

#### Pattern: Multiple Source Directories

```cmake
cpp_library(
    TARGET MyLib
    SOURCES
        PUBLIC
            mylib/core/a.h
            mylib/core/b.h
            mylib/utils/c.h
        PRIVATE
            src/core/a.cpp
            src/core/b.cpp
            src/utils/c.cpp
    HEADER_DIR include
    INCLUDES
        PUBLIC include/
)
```

#### Pattern: Platform-Specific Code

Don't build lists with `if(WIN32)/elseif(UNIX)` before the call. `SOURCES`,
`INCLUDES`, `DEFINITIONS`, `DEPENDENCIES`, `COPTS`, `LINKOPTS`, and `DATA` accept inline
**platform buckets** — list unconditional entries first, then group the rest under a
`WINDOWS`, `LINUX`, `MACOS`, `ANDROID`, `EMSCRIPTEN`, or `DEFAULT` sentinel. Targets keeps
the unconditional entries plus the ones for the active platform (falling back to `DEFAULT`
when no specific platform matches).

```cmake
# Before
set(SOURCES src/common.cpp)

if(WIN32)
    list(APPEND SOURCES src/windows.cpp)
elseif(UNIX)
    list(APPEND SOURCES src/unix.cpp)
endif()

cpp_library(
    TARGET MyLib
    SOURCES PRIVATE ${SOURCES}
)

# After
cpp_library(
    TARGET MyLib
    SOURCES
        PRIVATE
            src/common.cpp            # every platform
            WINDOWS src/windows.cpp
            LINUX   src/unix.cpp
            DEFAULT src/generic.cpp   # any other platform
)
```

The same buckets work for platform-specific dependencies and definitions. For the
visibility-carrying lists the `PUBLIC`/`PRIVATE` keyword comes first and the sentinels
apply inside that group:

```cmake
# Before
target_link_libraries(MyLib PUBLIC fmt::fmt)
if(WIN32)
    target_link_libraries(MyLib PUBLIC ws2_32)
endif()

# After
cpp_library(
    TARGET MyLib
    SOURCES PRIVATE src/mylib.cpp
    DEPENDENCIES
        PUBLIC  fmt::fmt        # every platform
        WINDOWS ws2_32          # Windows only, still PUBLIC
)
```

If a value is *literally* one of the reserved sentinel words (for instance a definition
named `WINDOWS`), escape it with the `LITERAL` marker: `DEFINITIONS PUBLIC LITERAL WINDOWS`
defines the macro `WINDOWS` on every platform. See
[Platform-conditional entries](API.md#platform-conditional-entries) in the API reference
for the full rules.

#### Pattern: Conditional Dependencies

Platform buckets cover platform conditions; for a *feature flag* (a project option that is
not platform-based), building the list with `if()` beforehand is still the right approach:

```cmake
set(DEPS fmt::fmt)

if(ENABLE_LOGGING)
    list(APPEND DEPS spdlog::spdlog)
endif()

cpp_library(
    TARGET MyLib
    SOURCES PRIVATE src/mylib.cpp
    DEPENDENCIES
        PUBLIC ${DEPS}
)
```

### Migrating Code Generation

#### FlatBuffers

```cmake
# Before
find_package(Flatbuffers REQUIRED)

# flatbuffers_generate_headers() (from FlatBuffers' BuildFlatBuffers.cmake) creates the
# MySchemas INTERFACE library, sets its generated-header include directory, and wires the
# flatc generation step.
flatbuffers_generate_headers(
    TARGET MySchemas
    SCHEMAS schemas/data.fbs
)

# After
flatbuffer_cpp_library(
    TARGET MySchemas
    SCHEMAS schemas/data.fbs
    SCHEMA_ROOT_DIR "${CMAKE_CURRENT_SOURCE_DIR}/schemas"
)
```

### Best Practices

1. **Use Namespace Aliases**: Structure your project with subdirectories and use `import_all()` to automatically discover targets.

2. **Prefer PUBLIC/PRIVATE**: Always specify PUBLIC or PRIVATE for includes, definitions, and dependencies.

3. **Set `SOURCE_DIR` / `HEADER_DIR`**: List sources and headers explicitly (Targets does
   not glob), but set `SOURCE_DIR` / `HEADER_DIR` so those lists stay short relative paths.

4. **Use FOLDER for Organization**: Set IDE folders to keep Solution Explorer clean.

5. **Leverage Unity Builds**: For large projects, enable unity builds to speed up compilation:
   ```cmake
   cpp_library(
       TARGET MyLargeLib
       SOURCES PRIVATE # ... many files ...
       UNITY_BUILD               # flag — presence enables it; takes no value
       UNITY_BUILD_BATCH_SIZE 20
   )
   ```

6. **Precompile Common Headers**: Use PRECOMPILE_HEADERS for frequently included headers:
   ```cmake
   cpp_library(
       TARGET MyLib
       SOURCES PRIVATE # ...
       PRECOMPILE_HEADERS
           include/mylib/common.h
           <vector>
           <string>
   )
   ```

### Troubleshooting

#### Issue: Circular Dependencies

**Error:**
```
CMake Error: Circular dependency detected while importing: MyProject/Core/A
```

**Solution:** Check your dependency graph. Targets automatically detects circular dependencies. Refactor your code to eliminate the cycle or use forward declarations and PRIVATE dependencies.

#### Issue: Target Not Found

**Error:**
```
CMake Error: Target "MyProject::Core::Math" not found
```

**Solution:** Ensure the CMakeLists.txt defining that target is being included. Use `import_dependencies()` or `import_all()` to automatically discover targets.

#### Issue: Namespace Alias Conflicts

**Error:**
```
CMake Error: add_library cannot create target "MyLib" because another target with the same name already exists
```

**Solution:** Targets creates aliases based on directory structure. Ensure target names are unique within each directory level.

### Getting Help

- Check the [API Reference](API.md) for detailed parameter documentation
- See [examples/](../examples/) for complete working examples
- Open an issue on GitHub for bugs or questions

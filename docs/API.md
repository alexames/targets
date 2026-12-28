# Targets API Reference

## Maintenance tools

C++ input checks and generic code generators require host Python 3.
When vendoring Targets, keep `tools/` next to `cmake/`.

Use `targets_tools_dir(path)` to locate optional Python 3.10+ standard-library scripts.
Run from the project root. Both commands preview changes. Pass `--write` only after
reviewing the preview on a clean checkout. Avoid generated and negative-test trees.
Review dependency changes for link-only requirements that includes cannot express.

```sh
python "$tools/cmake_file_sync.py" --source-dir Source --dry-run
python "$tools/cmake_regenerate.py" --source-dir Source --namespace MyProject --dry-run
```

The synchronizer reads git renames. The dependency tool accepts --vcpkg-installed
for a triplet directory. These tools cover cpp_library, cpp_binary, cpp_test and
flatbuffer_cpp_library, and follow the name of a genrule() under SOURCES to the headers
that it makes. Unrecognized rule types are outside the rewrite scope.

Call `targets_deploy_claude_skills(DESTINATION path)` to copy the authoring and audit
skills, shared model and manifest. The default destination is
`${CMAKE_BINARY_DIR}/.claude/skills`. Use `DESTINATION "${CMAKE_SOURCE_DIR}/.claude/skills"`
to deliberately update a checkout. This replaces the listed files. No deployment happens
when loading Targets. The API reference ships under share/targets/docs.

## Requirements

Targets requires **CMake 3.20 or later**, and says so with a hard check when the modules are
included. Every feature the rules use above that floor is version-guarded and degrades:

| Feature | Needs | Below it |
|---|---|---|
| `$<TARGET_RUNTIME_DLLS>` DLL staging | 3.21 | staging is skipped |
| `GLOBAL` promotion of an imported Google Test | 3.24 | each imported target is promoted with `IMPORTED_GLOBAL` |
| `MSVC_DEBUG_INFORMATION_FORMAT` under `CMP0141 NEW` | 3.25 | `/Z7` replaces `/Zi` in the flags of the directory instead |
| Compiler include traces on multi-config Ninja | 3.25 | static checks and header trees |

The `Visual Studio 17 2022` generator needs **CMake 3.21**, which is CMake's own limit rather
than this project's: 3.20 knows only up to `Visual Studio 16 2019`. Ninja and the Makefile
generators drive a VS 2022 toolchain from 3.20, and are the only generators that run a
compiler launcher, so they are what
[`targets_enable_compiler_cache()`](#targets_enable_compiler_cache) requires anyway.

## Core Functions

### `cpp_library()`

Define a C++ library target.

```cmake
cpp_library(
    TARGET <name>
    [STATIC | SHARED]
    [EXPORT_HEADER]
    [WINDOWS_EXPORT_ALL_SYMBOLS]
    [SOURCES <PUBLIC|PRIVATE> <file>...]
    [SOURCE_DIR <dir>]
    [HEADER_DIR <dir>]
    [NAMESPACE_ROOT <dir>]
    [INCLUDES <PUBLIC|PRIVATE> <dir>...]
    [DEFINITIONS <PUBLIC|PRIVATE> <def>...]
    [DEPENDENCIES <PUBLIC|PRIVATE> <target>...]
    [COPTS <PUBLIC|PRIVATE> <option>...]
    [LINKOPTS <PUBLIC|PRIVATE> <option>...]
    [DATA <file-or-dir>...]
    [CXX_STANDARD <standard>]
    [FOLDER <path>]
    [PROPERTIES <prop> <value>...]
    [VERSION <version>]
    [SOVERSION <soversion>]
    [PRECOMPILE_HEADERS <header>...]
    [UNITY_BUILD]
    [UNITY_BUILD_BATCH_SIZE <number>]
    [WARNINGS <off|default|strict>]
    [WERROR]
    [SANITIZERS <name>...]
    [LTO]
    [INSTALL]
    [EXPORT <export-set>]
)
```

**Parameters:**

- **TARGET** (required): The name of the library target
- **STATIC** / **SHARED**: Flags selecting the library's linkage. A library is STATIC by
  default (or with an explicit `STATIC`) and SHARED with `SHARED`. The two are mutually
  exclusive — passing both is a configure-time error.
- **EXPORT_HEADER**: Flag — run CMake's `GenerateExportHeader` for this target, producing a
  `<target>_export.h` (defining the `<TARGET>_EXPORT` macro) on the target's PUBLIC include
  path, and set `CXX_VISIBILITY_PRESET hidden` / `VISIBILITY_INLINES_HIDDEN`. This is how a
  SHARED library exports symbols portably (on MSVC it populates the import library so
  consumers can link). See [SHARED libraries on Windows](#shared-libraries-on-windows). Mutually
  exclusive with `WINDOWS_EXPORT_ALL_SYMBOLS`; rejected on executables.
- **WINDOWS_EXPORT_ALL_SYMBOLS**: Flag — set the `WINDOWS_EXPORT_ALL_SYMBOLS` target property
  so a SHARED library auto-exports every symbol on Windows, as an alternative to annotating
  the API with `EXPORT_HEADER`'s macro. Mutually exclusive with `EXPORT_HEADER`.
- **SOURCES**: The target's files, grouped under PUBLIC and PRIVATE. PUBLIC entries are its
  interface — the files consumers include — and resolve relative to `HEADER_DIR`; PRIVATE
  entries are its implementation and resolve relative to `SOURCE_DIR`. A private header
  belongs under PRIVATE, beside the `.cpp` it serves. Targets does not glob — files are
  always listed explicitly. See
  [Source visibility (SOURCES)](#source-visibility-sources).
- **SOURCE_DIR**: Base directory for resolving relative PRIVATE entries (default: the
  calling `CMakeLists.txt` directory). Absolute paths are used as-is.
- **HEADER_DIR**: Base directory for resolving relative PUBLIC entries (default:
  `${CMAKE_CURRENT_LIST_DIR}/Include`, capital "I"). Absolute paths are used as-is.
- **NAMESPACE_ROOT**: Root directory for deriving the namespace alias and IDE folder
  (default: `${PROJECT_SOURCE_DIR}/Source`). See
  [Automatic Namespace Aliasing](#automatic-namespace-aliasing).
- **INCLUDES**: Include directories. Every value must be prefixed with PUBLIC or
  PRIVATE; entries before the first keyword are rejected with a configure-time error
  - PUBLIC: Directories exported to consumers
  - PRIVATE: Directories only for building this target
- **DEFINITIONS**: Preprocessor definitions. Every value must be prefixed with PUBLIC
  or PRIVATE
- **DEPENDENCIES**: Link dependencies. Every value must be prefixed with PUBLIC or
  PRIVATE
  - PUBLIC: Dependencies exported to consumers
  - PRIVATE: Dependencies only for building this target
- `SOURCES`, `INCLUDES`, `DEFINITIONS`, and `DEPENDENCIES` (like `COPTS`,
  `LINKOPTS`, and `DATA`) accept inline **platform-conditional entries** — `WINDOWS`,
  `LINUX`, `MACOS`, `ANDROID`, `EMSCRIPTEN`, and `DEFAULT` buckets. See
  [Platform-conditional entries](#platform-conditional-entries) under Advanced Features.
- **COPTS**: Raw compile options (translated to `target_compile_options`). Every value must
  be prefixed with PUBLIC or PRIVATE, and the same platform buckets as `DEFINITIONS` apply.
  PUBLIC options propagate to consumers (`INTERFACE_COMPILE_OPTIONS`); PRIVATE options apply
  only to this target's build.
- **LINKOPTS**: Raw link options (translated to `target_link_options`). Same PUBLIC/PRIVATE
  and platform-bucket rules as `COPTS`.
- **DATA**: Runtime data files/directories (Bazel's `data`). They are copied next to the built
  artifact (`$<TARGET_FILE_DIR>`), so the program finds them by a relative path when launched from
  the build tree. A build copies again what has changed on either side, and removes copies whose
  file or entry is gone. Honors the same platform buckets as the other lists.
- **CXX_STANDARD**: C++ standard version (11, 14, 17, 20, 23, etc.). Default: the
  [project's](#project-settings), then `CMAKE_CXX_STANDARD`, then 23.
  Module scanning is off regardless of the standard - see
  [C++ modules](#c-modules).
- **FOLDER**: IDE folder path for organization (e.g., "MyProject/Core")
- **PROPERTIES**: Additional CMake target properties as key-value pairs
- **VERSION**: Semantic version for the library (e.g., "1.2.3")
- **SOVERSION**: ABI version number
- **PRECOMPILE_HEADERS**: Headers to precompile for faster builds
- **UNITY_BUILD**: Flag — enable unity/jumbo builds. Its presence turns unity builds on;
  it takes **no value** (do not write `UNITY_BUILD ON`).
- **UNITY_BUILD_BATCH_SIZE**: Number of files per unity chunk (default: 16)
- **WARNINGS**: Opt-in warning level — `off` | `default` | `strict`. `strict` maps to `/W4`
  (MSVC) or `-Wall -Wextra -Wpedantic` (GCC/Clang); `off` maps to `/W0` or `-w`; `default`
  (and omitting the keyword) injects nothing. An invalid level is a configure-time error.
  See [Toolchain hygiene (opt-in)](#toolchain-hygiene-opt-in).
- **WERROR**: Flag — treat warnings as errors (`/WX` on MSVC, `-Werror` on GCC/Clang).
- **SANITIZERS**: Opt-in sanitizer list (e.g. `address undefined`). On GCC/Clang the
  `-fsanitize=<list>` flag is added to **both** compile and link; MSVC honors only
  `address` (as `/fsanitize=address`, non-Debug configurations only — Debug's `/RTC1` is
  incompatible) and skips other sanitizers with a warning.
- **LTO**: Flag — enable link-time (interprocedural) optimization by setting
  `INTERPROCEDURAL_OPTIMIZATION`, gated on `check_ipo_supported()` so it no-ops with a
  warning where unsupported.
- **INSTALL**: Flag — opt the target into install/export rules so it is
  `find_package`-able downstream. See
  [Installing & exporting libraries](#installing--exporting-libraries).
- **EXPORT**: Name of the export set to add the target to (implies `INSTALL`). Defaults to
  `<Project>Targets` when `INSTALL` is given without `EXPORT`.

**Example:**

```cmake
cpp_library(
    TARGET MyMathLib
    SOURCES
        PUBLIC
            mymath/calculator.h
            mymath/geometry.h
        PRIVATE
            src/calculator.cpp
            src/geometry.cpp
            src/detail/lookup_tables.h
    HEADER_DIR ${CMAKE_CURRENT_SOURCE_DIR}/include
    INCLUDES
        PUBLIC
            include/
    DEFINITIONS
        PUBLIC
            MYMATH_VERSION=1
        PRIVATE
            MYMATH_DEBUG_MODE
    DEPENDENCIES
        PUBLIC
            fmt::fmt
        PRIVATE
            spdlog::spdlog
    CXX_STANDARD 20
    FOLDER "MyProject/Math"
    VERSION "1.0.0"
    SOVERSION 1
    PRECOMPILE_HEADERS
        include/mymath/common.h
    UNITY_BUILD
)
```

#### Header-only libraries

A library that exposes PUBLIC files and has no PRIVATE **translation unit** to compile is
**header-only**. Listing a private header does not make it compiled — there is nothing to
compile — so a header-only library keeps its detail headers under PRIVATE.

Only explicit `INTERFACE` selects a native interface library. A header-only library is given a shipped
placeholder translation unit (`dummy.cpp`) and built as STATIC, like the file-less codegen
targets already are. That keeps dependency propagation commutative: a consumer sees the same
usage requirements from a library whatever its file list looks like, instead of the kind of
the target changing what depending on it means.

**Every argument therefore applies**, exactly as it does to a library with sources of its
own: PRIVATE `INCLUDES`/`DEFINITIONS`/`DEPENDENCIES`, `COPTS`, `LINKOPTS`, `DATA`, `VERSION`,
`PRECOMPILE_HEADERS`, `UNITY_BUILD`, and the toolchain-hygiene knobs all reach the compile of
the placeholder and the archive it produces.

What a consumer gets changes with it. A header-only library is a real archive on the link
line, which affects link order, `--as-needed` behavior, and `$<TARGET_FILE:...>`. It also
means `CXX_STANDARD` is a setting on the target rather than a requirement propagated to
consumers: a consumer that needs a particular standard to compile these headers must ask for
it, the same way it must for any other library's headers.

`SHARED` is honored on a header-only library rather than rejected — it builds the placeholder
into a shared library. On Windows a library that exports nothing produces no import library,
so a consumer cannot link it; pass `WINDOWS_EXPORT_ALL_SYMBOLS` (or give the library a real
exported symbol) if you mean to link a header-only SHARED library there.

#### A library must offer consumers something

A library exists to give the targets that link it something: public files, public
dependencies, or public usage requirements applied to whoever depends on it. `cpp_library`
rejects a declaration with none of those and no source file of its own, because such a target
archives only the placeholder translation unit and linking it cannot affect a consumer in any
configuration:

```cmake
# Configure-time error: nothing exposed, nothing to compile.
cpp_library(TARGET Nothing)
```

Any one of these satisfies the rule: a `PUBLIC` entry under `SOURCES`, any `DEPENDENCIES`
entry whatever its visibility, or a `PUBLIC` entry under `INCLUDES`, `DEFINITIONS`, `COPTS`
or `LINKOPTS`. A private dependency counts because a static library's private dependency
still reaches the consumer's link line. A library that only
bundles other libraries, or only pushes a define into whatever links it, is legitimate and
needs no files:

```cmake
cpp_library(
    TARGET TracingEnabled
    DEFINITIONS
        PUBLIC
            APP_TRACING=1
)
```

A library with private translation units and no exposed interface is **not** rejected. Its
object code is a contribution in itself — symbols may be declared by another target's header,
or registered by a static initializer — so having no interface is a legitimate shape.

A `PUBLIC` entry is recognized by the keyword rather than by what survives platform
filtering, so a declaration whose only public entry applies to one platform is accepted
everywhere. An interface exposed only by setting an `INTERFACE_*` property through
`PROPERTIES` is not detected; give such a target a source file.

#### SHARED libraries on Windows

A SHARED library needs its symbols exported and its DLL staged next to any executable that
loads it; Targets handles both.

- **`EXPORT_HEADER`** runs CMake's `GenerateExportHeader` for the target, producing a
  `<target>_export.h` that defines a `<TARGET>_EXPORT` macro (expanding to
  `__declspec(dllexport)` while the library builds, `__declspec(dllimport)` for consumers, and
  default visibility on GCC/Clang). The header's directory is added to the target's **PUBLIC**
  include path, so both the library and its consumers can `#include "<target>_export.h"` and
  annotate the public API. `EXPORT_HEADER` also sets `CXX_VISIBILITY_PRESET hidden` and
  `VISIBILITY_INLINES_HIDDEN` for parity: non-Windows toolchains then hide unannotated symbols
  just as MSVC does. When the library is also installed (`INSTALL`/`EXPORT`), the generated
  header is installed alongside the public headers, so exported SHARED libraries still compile
  downstream.

  ```cmake
  cpp_library(TARGET Greeter SHARED SOURCES src/greeter.cpp INCLUDES PUBLIC include/ EXPORT_HEADER)
  ```
  ```cpp
  #include "greeter_export.h"
  GREETER_EXPORT std::string greeting();   // GREETER_EXPORT == <TARGET>_EXPORT
  ```

- **`WINDOWS_EXPORT_ALL_SYMBOLS`** is the annotation-free alternative: it sets the CMake target
  property of the same name so a SHARED library auto-exports every symbol on Windows. It and
  `EXPORT_HEADER` are mutually exclusive (passing both is a configure-time error).

- **DLL staging** is automatic for every `cpp_binary`: after each build, the runtime DLLs of
  the executable's shared-library dependencies are copied next to it (via
  `$<TARGET_RUNTIME_DLLS>`), so it launches from the build tree without manual copying or
  `PATH` changes. It is a no-op on Linux/macOS (shared objects are found via the build-tree
  RPATH) and for executables with no shared dependencies. `$<TARGET_RUNTIME_DLLS>` requires
  **CMake ≥ 3.21**; on older CMake staging is skipped. Set `-DTARGETS_STAGE_RUNTIME_DLLS=OFF`
  to disable it globally.

#### Installing & exporting libraries

**`INSTALL`** makes a library part of a package that has the name of the project, so that another
project can use it:

```cmake
project(MyProject VERSION 1.2.0)

cpp_library(
    TARGET MyLib
    SOURCES
        PUBLIC mylib/mylib.h
        PRIVATE src/mylib.cpp
    INSTALL
)
```

After `cmake --install build --prefix <folder>`, that project needs no Targets, and the library has
the name that it has here:

```cmake
find_package(MyProject 1.2 CONFIG REQUIRED)
target_link_libraries(app PRIVATE MyProject::MyLib)
```

`INSTALL` suits a project with a few libraries. [`targets_package()`](#targets_package) describes the
package of a whole project in one place, and has more to offer: data files, folders, archives. Both
install a target in the same way:

| Files | Folder | Component |
| --- | --- | --- |
| Programs and DLLs | `bin` | `Runtime` |
| Other shared libraries | `lib` | `Runtime` |
| `DATA` | `bin` | `Runtime` |
| Static libraries and import libraries | `lib` | `Development` |
| `PUBLIC` headers, by the name that they are included by | `include` | `Development` |
| `MyProjectConfig.cmake`, its version file and the exported targets | `lib/cmake/MyProject` | `Development` |

- The folders are those of `GNUInstallDirs`, such as `CMAKE_INSTALL_BINDIR`.
- A program brings the shared libraries of the build that it needs. It finds them wherever the
  folder is moved.
- The config finds the packages that provide the external libraries, so consumers do not have to.
- **`EXPORT <set>`** implies `INSTALL` and names the export set. It is `<Project>Targets` by default.
  A project has one config for all of its sets. A program is only exported with `EXPORT`.
- The rules take effect at the end of the `CMakeLists.txt`, so what `target_*` commands add to the
  library there counts too.

---

### `cpp_binary()`

Define a C++ executable target.

```cmake
cpp_binary(
    TARGET <name>
    [SOURCES <file>...]
    [INCLUDES <dir>...]
    [DEFINITIONS <def>...]
    [DEPENDENCIES <target>...]
    [COPTS <option>...]
    [LINKOPTS <option>...]
    [DATA <file-or-dir>...]
    [CXX_STANDARD <standard>]
    [FOLDER <path>]
    [PROPERTIES <prop> <value>...]
    [WORKING_DIRECTORY <dir>]
    [COMMAND_ARGUMENTS <args>]
    [PRECOMPILE_HEADERS <header>...]
    [UNITY_BUILD]
    [UNITY_BUILD_BATCH_SIZE <number>]
    [INSTALL]
    [EXPORT <export-set>]
)
```

**Additional Parameters:**

- **Lists**: Plain, without `PUBLIC` or `PRIVATE`, because nothing links an executable. Every
  file resolves against `SOURCE_DIR`, headers included. See
  [Access Specifiers](#access-specifiers).
- **WORKING_DIRECTORY**: Sets the debugger working directory (Visual Studio, etc.)
- **COMMAND_ARGUMENTS**: Sets the Visual Studio debugger's command-line (F5) arguments. This
  affects only the debugger, not `ctest`; for arguments passed to a test at run time use
  `cpp_test`'s `ARGS`.
- **COPTS** / **LINKOPTS** / **DATA**: See `cpp_library()` above — raw compile/link options and
  runtime data files. `DATA` is staged next to the executable.
- **INSTALL** / **EXPORT**: Install (and optionally export) the executable. See
  [Installing & exporting libraries](#installing--exporting-libraries) under
  `cpp_library()`.

**Example:**

```cmake
cpp_binary(
    TARGET MyApp
    SOURCES
        src/main.cpp
        src/app.cpp
    DEPENDENCIES
        MyMathLib
        spdlog::spdlog
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}/assets"
    CXX_STANDARD 20
)
```

---

### `cpp_test()`

Define a C++ test executable. Provision Google Test before configuring or
select `FRAMEWORK none`. The first Google Test rule calls `find_package(GTest)`
if needed. Targets never downloads Google Test. Each executable gets a separate
runtime directory, used as its default working directory. Declare files needed
at runtime with `DATA`. Generic `targets_test` rules also get individual default
working directories. Explicit working directory settings take precedence.

```cmake
cpp_test(
    TARGET <name>
    [SOURCES <file>...]
    [INCLUDES <dir>...]
    [DEFINITIONS <def>...]
    [DEPENDENCIES <target>...]
    [COPTS <option>...]
    [LINKOPTS <option>...]
    [DATA <file-or-dir>...]
    [CXX_STANDARD <standard>]
    [FOLDER <path>]
    [PROPERTIES <prop> <value>...]
    [WORKING_DIRECTORY <dir>]
    [SIZE <small|medium|large|enormous>]
    [TIMEOUT <seconds>]
    [LABELS <label>...]
    [ARGS <arg>...]
    [ALLOW_NO_TESTS]
)
```

Accepts every `cpp_binary()` argument, plus the test-specific attributes below. Automatically
links Google Test and registers tests with CTest via `gtest_discover_tests`.

Enable testing at your **top-level** `CMakeLists.txt` with `enable_testing()` or, idiomatically, `include(CTest)`. `cpp_test()` does not call `enable_testing()` itself, because that command is directory-scoped and calling it from within the module (in whatever directory first includes Targets) can silently drop tests from `ctest`. `cpp_test()` honors the standard `BUILD_TESTING` option: when it is `OFF`, `cpp_test()` is a no-op — no target is created and Google Test is not acquired.

**Test attributes** (applied to every discovered test):

- **SIZE**: Bazel-style test size — `small` (60 s), `medium` (300 s), `large` (900 s), or
  `enormous` (3600 s) — mapped to a default CTest `TIMEOUT`. An unknown size is a
  configure-time error.
- **TIMEOUT**: CTest per-test timeout in seconds. Overrides the `SIZE`-derived default. Must be
  a non-negative integer.
- **LABELS**: One or more CTest labels set on every discovered test (run a subset with
  `ctest -L <label>`). All labels are preserved, not just the first.
- **ARGS**: Arguments passed to the test executable when CTest **runs** it (via
  `gtest_discover_tests`' `EXTRA_ARGS`). Distinct from `COMMAND_ARGUMENTS` (the VS debugger's
  F5 arguments), which does not affect `ctest`.
- **DATA**: The files a test opens at run time; staged next to the test binary. Unless
  `WORKING_DIRECTORY` is given explicitly, the discovered tests run from the binary's directory
  so `DATA` is found via a relative path.
- **ALLOW_NO_TESTS**: Opt out of the empty-suite guard. By default, a test binary that registers
  **zero** GoogleTest cases makes `ctest` fail (via an always-failing
  `<target>_no_tests_registered` test) rather than silently passing — this catches sources with
  no `TEST()`/`TEST_F()`, a `--gtest_filter` that matched nothing, or a mislink that dropped the
  test-registration translation unit. Pass `ALLOW_NO_TESTS` for a target that is intentionally
  test-free.

**Example:**

```cmake
cpp_test(
    TARGET TestMyMath
    SOURCES
        test/test_calculator.cpp
        test/test_geometry.cpp
    DEPENDENCIES
        MyMathLib
    DATA test/fixtures/
    SIZE medium
    LABELS unit math
    ARGS --gtest_shuffle
)
```

The GTest entry point (`GTest::gtest_main`) is linked automatically; you do not add it to
`DEPENDENCIES`.

---

### `genrule()`

Run a tool during the build to make files. [Generating files](GENERATED_FILES.md) is the guide,
with the placeholders and an explanation of each argument.

```cmake
genrule(
    TARGET <name>
    TOOL <tool> [<script>]
    [INPUTS <file-or-rule>...]
    [FOR_EACH <file-or-rule>...]
    [OUTPUTS <file>...]
    [OUTPUT_DIRECTORIES <dir>...]
    [BYPRODUCTS <file>...]
    [ARGUMENTS <argument>...]
    [ENVIRONMENT <NAME=value>...]
    [WORKING_DIRECTORY <dir>]
    [CACHEABLE]
    [LOCAL]
    [DEPFILE]
    [ALL]
)
```

- **TOOL** (required): A `.py` or `.cmake` script, a program that the project builds or imports, a
  program of the computer, or an interpreter and its script.
- **INPUTS**: What every run reads. The tool finds only these files.
- **FOR_EACH**: Run the tool once for each file, with `<INPUT>` for the file, and `<STEM>`,
  `<NAME>` and `<DIRECTORY>` to name the outputs after it.
- **OUTPUTS**, **OUTPUT_DIRECTORIES** (one is required): What a run makes, below
  `CMAKE_CURRENT_BINARY_DIR`. Use the second for folders whose files only the tool knows.

The name of the rule stands for its files under `SOURCES` and `DATA` of the C++ rules, `FILES` of
`targets_resources()`, and `INPUTS` and `FOR_EACH` of other rules.

`targets_codegen()` is the older name. It takes `DEPENDENCIES` as another word for `INPUTS`, and
has no `FOR_EACH`, `OUTPUT_DIRECTORIES`, `LOCAL`, `DEPFILE` and `ALL`.

---

### `flatbuffer_cpp_library()`

Make a C++ library from FlatBuffers schemas. Like the other rules that
[generate a library](GENERATED_FILES.md#ready-made-rules), it runs its tool as `genrule()` does.

```cmake
flatbuffer_cpp_library(
    TARGET <name>
    SCHEMAS <schema-or-rule>...
    [SCHEMA_ROOT_DIR <dir>]
    [INCLUDE_PREFIX <prefix>]
    [BINARY_SCHEMAS_DIR <dir>]
    [DEPENDENCIES <target>...]
    [FLAGS <flag>...]
    [BINARY_SCHEMA_FLAGS <flag>...]
)
```

- **SCHEMAS** (required): The `.fbs` files, and rules that make some.
- **SCHEMA_ROOT_DIR**: The folder that the names in `include` statements start from. A schema
  `Game/Player.fbs` in there becomes `#include "Game/Player_generated.h"`. Default: the source
  root of the project.
- **INCLUDE_PREFIX**: A folder to add in front of these names, as in
  `#include "<prefix>/Game/Player_generated.h"`.
- **BINARY_SCHEMAS_DIR**: Where the binary schemas (`.bfbs`) go. Default:
  `${PROJECT_BINARY_DIR}/flatbuffers`. The property `FLATBUFFERS_BINARY_SCHEMAS` of the target
  lists them.
- **DEPENDENCIES**: The libraries whose schemas these ones include. Linked `PUBLIC`.
- **FLAGS**: Flags for `flatc`, instead of the default
  `--scoped-enums --gen-object-api --keep-prefix`.
- **BINARY_SCHEMA_FLAGS**: Flags for the binary schemas, such as `--bfbs-builtins`.

`flatc` and the runtime library come from `find_package(flatbuffers CONFIG)`. If the package has no
`flatc`, set `FLATBUFFERS_FLATC_EXECUTABLE` to its path.

```cmake
find_package(flatbuffers CONFIG REQUIRED)

flatbuffer_cpp_library(
    TARGET GameSchemas
    SCHEMAS
        schemas/player.fbs
        schemas/world.fbs
    SCHEMA_ROOT_DIR schemas
    INCLUDE_PREFIX game
    DEPENDENCIES MyProject::Common::CommonSchemas
)
```

---

### `protobuf_cpp_library()` / `grpc_cpp_library()`

Make a C++ library from Protocol Buffers schemas. `grpc_cpp_library()` takes the same arguments
and adds the service stubs (`.grpc.pb.h`) and `gRPC::grpc++`.

```cmake
protobuf_cpp_library(
    TARGET <name>
    PROTOS <proto-or-rule>...
    [PROTO_ROOT_DIR <dir>]
    [IMPORT_DIRS <dir>...]
    [NAMESPACE_ROOT <dir>]
    [DEPENDENCIES <target>...]
    [FLAGS <flag>...]
)
```

- **PROTOS** (required): The `.proto` files, and rules that make some.
- **PROTO_ROOT_DIR**: The folder that the names in `import` statements start from, which has to
  hold all of the files. A schema `people/person.proto` in there becomes
  `#include "people/person.pb.h"`. Default: the folder of the `CMakeLists.txt`.
- **IMPORT_DIRS**: Further folders to look for imports in.
- **NAMESPACE_ROOT**: Root of the alias and the IDE folder, as for `cpp_library()`.
- **DEPENDENCIES**: The libraries whose schemas these ones import. Linked `PUBLIC`.
- **FLAGS**: Additional flags for `protoc`.

`protoc` and the runtime library come from `find_package(Protobuf)`, and the plugin for services
from `find_package(gRPC)`. Without them, set `Protobuf_PROTOC_EXECUTABLE` and
`GRPC_CPP_PLUGIN_EXECUTABLE` to their paths. The library is compiled as C++17 if the project uses
an older standard.

```cmake
find_package(Protobuf REQUIRED)
find_package(gRPC REQUIRED)

protobuf_cpp_library(
    TARGET AddressBookProtos
    PROTOS proto/addressbook.proto
    PROTO_ROOT_DIR proto
)

grpc_cpp_library(
    TARGET GreeterServices
    PROTOS proto/greeter.proto
    PROTO_ROOT_DIR proto
    DEPENDENCIES AddressBookProtos
)
```

---

## Utility Functions

### `import_dependencies()`

Automatically import subdirectories based on target namespace references.

```cmake
import_dependencies(<target> <dependencies>)
```

This is a **positional** command — the target name followed by a (semicolon-separated)
list of namespaced dependency labels, *not* a keyword-style call. It parses labels like
`MyProject::Core::Math` and automatically calls `add_subdirectory()` for the corresponding
paths (with circular-dependency detection). The core rules call it for you; it is also
available directly.

**Example:**

```cmake
import_dependencies(MyApp "MyProject::Core::Engine;MyProject::Rendering::Graphics")
# Automatically imports:
#   - Core/CMakeLists.txt
#   - Rendering/CMakeLists.txt
```

---

### `import_subdirectory()`

Import a single subdirectory.

```cmake
import_subdirectory(<directory>)
```

Wrapper around `add_subdirectory()` with circular dependency detection.

---

### `import_all()`

Recursively import all CMakeLists.txt files in a directory tree.

```cmake
import_all(<directory>)
```

**Example:**

```cmake
# In root CMakeLists.txt
import_all("${CMAKE_CURRENT_SOURCE_DIR}/Source")
```

---

### `find_targets()`

Discover and add every subdirectory in a tree that contains a given file.

```cmake
find_targets(
    [DIRECTORY <dir>]
    [NAME <file>]
)
```

**Parameters:**

- **DIRECTORY**: Root of the tree to search recursively (default: the calling
  `CMakeLists.txt` directory).
- **NAME**: Filename to search for (default: `CMakeLists.txt`).

Each directory **below** `DIRECTORY` containing a file named `NAME` is added with
`add_subdirectory()` (a `STATUS` message logs every directory added). Compared to
[`import_all()`](#import_all), the marker filename is configurable, so a build can key
off a file other than `CMakeLists.txt`.

**Example:**

```cmake
find_targets(
    DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/Source"
    NAME CMakeLists.txt
)
```

---

### `set_folder_for_targets()`

Set IDE folder for a list of targets.

```cmake
set_folder_for_targets(
    FOLDER <path>
    TARGETS <target>...
)
```

**Example:**

```cmake
set_folder_for_targets(
    FOLDER "ThirdParty/Libraries"
    TARGETS fmt spdlog EnTT
)
```

---

### `embed_binary()`

Make a library that holds the contents of files.

```cmake
embed_binary(
    TARGET <name>
    FILES <file-or-rule>...
    [NAMESPACE <namespace>]
    [OUTPUT_DIR <dir>]
)
```

- **FILES** (required): The files, and rules that make some.
- **NAMESPACE**: The C++ namespace of the declarations. Default: `embedded`.
- **OUTPUT_DIR**: Where the generated files go. Default: `_embed_binary/<name>` in
  `CMAKE_CURRENT_BINARY_DIR`.

```cmake
embed_binary(
    TARGET EmbeddedAssets
    FILES assets/logo.png
    NAMESPACE my_app::assets
)
```

```cpp
#include "logo_png.h"

show(my_app::assets::logo_png_data, my_app::assets::logo_png_size);
```

The header is named after the file, with `_` for each character that C++ does not accept in a
name. The contents become a C++ array, which compilers digest slowly if it has many megabytes.
[CMakeRC](https://github.com/vector-of-bool/cmrc) is an alternative that embeds whole directories.

---

### `targets_enable_compiler_cache()`

Route C and C++ compiles through a compiler cache.

```cmake
targets_enable_compiler_cache(
    [PROGRAM <name-or-path>]
    [BASE_DIR <dir>]
    [REQUIRED]
)
```

Finds a cache program and puts it in `CMAKE_C_COMPILER_LAUNCHER` and
`CMAKE_CXX_COMPILER_LAUNCHER`. CMake copies these to a target when the target is created, so call
this **before** the rules it should apply to, normally from the top-level `CMakeLists.txt`.
[`targets_configure(COMPILER_CACHE AUTO)`](#initialization) calls it for you.

| Argument | Meaning |
|---|---|
| `PROGRAM` | Name or path of the program. Default: `ccache`, then `sccache`. |
| `BASE_DIR` | Directory below which ccache treats paths as relative. Default: the closest directory that holds both the source and the build tree. |
| `REQUIRED` | Fail when no program is found. Otherwise a warning says that the build is not cached. |

**Sharing between checkouts.** The launcher carries the settings, so a fresh checkout needs no
setup: `ccache base_dir=<dir> hash_dir=false`, or the same through `cmake -E env` for ccache
before 4.8. Two checkouts share entries when each has its build tree in the same place relative to
its sources, such as `build/` inside each. A debug build served from the cache can name the
directory of the compile that filled it.

**When compiles are not cached**, a warning says so, and `TARGETS_COMPILER_CACHE` stays undefined.
Otherwise it holds the path of the program. This happens when no program is found, and with Visual
Studio and Xcode, which ignore compiler launchers.

**When entries are not shared**, another warning says why:

- sccache has no base directory setting.
- `BASE_DIR` does not hold the source tree.
- ccache 4.12.2 up to 4.14 can give a checkout an object that was compiled from the headers of
  another, under MSVC. Each build tree then keeps its entries to itself.

**Existing launchers.** A launcher that you set yourself is left alone. One that an earlier
configure got from this rule is brought up to date, for example after an upgrade moved ccache.
`targets_configure(COMPILER_CACHE OFF)` removes it.

```cmake
# Top-level CMakeLists.txt, before any targets are declared.
targets_enable_compiler_cache()
```

---

## Advanced Features

### Automatic Namespace Aliasing

Targets automatically creates namespace aliases based on your directory structure:

```
MyProject/
├── CMakeLists.txt
└── Source/
    └── Core/
        ├── CMakeLists.txt  (defines TARGET Engine)
        └── Math/
            └── CMakeLists.txt  (defines TARGET MathLib)
```

This creates:
- `MyProject::Core::Engine`
- `MyProject::Core::Math::MathLib`

You can reference these targets from anywhere in your project.

The leading namespace is the **enclosing** project name (`PROJECT_NAME`), not the
top-level project. A library therefore keeps the same aliases and IDE folders whether it
is built standalone or embedded in a larger build via `add_subdirectory`/`FetchContent`.

### Access Specifiers

On a library, `SOURCES`, `INCLUDES`, `DEFINITIONS`, `DEPENDENCIES`, `COMPILE_FEATURES`, `COPTS`
and `LINKOPTS` say for each value who gets it:

- `PUBLIC` values apply to the library and to every target that depends on it.
- `PRIVATE` values apply to the library only.

A value ahead of the first keyword is an error. `SOURCES` also accepts a deprecated bare list,
see [Source visibility (SOURCES)](#source-visibility-sources).

`cpp_binary` and `cpp_test` take plain lists. Nothing links an executable, so there is nobody to
hide a value from, and both keywords are errors:

```cmake
cpp_test(
    TARGET WidgetTest
    SOURCES
        WidgetTest.cpp
    DEPENDENCIES
        MyProject::UI::Widgets
)
```

All files of an executable resolve against `SOURCE_DIR`. For example, list `Include/detail.h`
in `SOURCES` and write `#include "Include/detail.h"` with the default source root. Setting
`HEADER_DIR` alone grants no access.

### Source visibility (SOURCES)

`SOURCES` lists every file that belongs to a target, grouped by who may include it —
following Bazel's `hdrs` / `srcs` split, and the same `PUBLIC`/`PRIVATE` grammar the other
list arguments use:

```cmake
cpp_library(
    TARGET Widgets
    SOURCES
        PUBLIC
            widgets/Widget.hpp          # resolved against HEADER_DIR
        PRIVATE
            Widget.cpp                  # resolved against SOURCE_DIR
            detail/LayoutCache.hpp      # a private header, beside the .cpp it serves
)
```

- **PUBLIC** entries are the target's interface. They resolve against `HEADER_DIR`
  (default `<dir>/Include`) and appear in the IDE's "Header Files" group.
- **PRIVATE** entries are its implementation. They resolve against `SOURCE_DIR` (default
  the calling `CMakeLists.txt` directory) and appear in "Source Files".
- Put template implementations that consumers include in a declared public header
  such as an `.inl` file, not in a `.cpp` file.
- A library is **header-only** when it has PUBLIC files and no PRIVATE
  translation unit. Private headers do not change that — there is nothing to compile.
- Only libraries have these groups. `cpp_binary` and `cpp_test` take a plain list, and every
  file resolves against `SOURCE_DIR`. See [Access Specifiers](#access-specifiers).
- Platform sentinels nest *inside* a visibility group, exactly as they do for
  `DEPENDENCIES`. See [Platform-conditional entries](#platform-conditional-entries).

#### Deprecated spellings

A library's `SOURCES` also accepts a bare list — no `PUBLIC`/`PRIVATE` keywords, every entry
private — and `HEADERS` is a deprecated second name for `SOURCES PUBLIC`, accepted on every
rule. Both are deprecated and reported through CMake's own deprecation machinery, so
`-Wno-deprecated` silences them and `-Werror=deprecated` makes them a configure error. Only
the first such call of a configure is reported; `-DTARGETS_WARN_ALL_LEGACY_SOURCES=ON` names
every one of them.

A library's `SOURCES` is one spelling or the other, decided by its first entry: opening with
`PUBLIC` or `PRIVATE` selects the grouped form and anything else selects the bare list.
Mixing them — opening bare and naming an access keyword later, or passing grouped `SOURCES`
and `HEADERS` in the same call — is a configure-time error, because the entries ahead of the
keyword have no reading that keeps them and the two lists describe the same public files.

A bare `SOURCES` list on `cpp_binary` or `cpp_test` is the ordinary spelling and reports
nothing. Only `HEADERS` is deprecated there.

### Platform-conditional entries

The list arguments `SOURCES`, `INCLUDES`, `DEFINITIONS`, `DEPENDENCIES`,
`COPTS`, `LINKOPTS`, and `DATA` support inline platform filtering, so a single call can
describe a target across platforms without a surrounding `if(WIN32)/elseif(UNIX)` block.
The current build platform is auto-detected at configure time and only the matching
entries are kept.

Within any of those lists, entries are grouped by **platform sentinel** tokens:

| Sentinel | Selected when |
|---|---|
| `WINDOWS` | `WIN32` |
| `LINUX` | not Windows/Android/Emscripten/Apple (the default Unix case) |
| `MACOS` | `APPLE` |
| `ANDROID` | `ANDROID` |
| `EMSCRIPTEN` | `EMSCRIPTEN` |
| `DEFAULT` | no sentinel above matches the current platform |

Token rules:

- Entries listed **before any sentinel** are *unconditional* — always kept.
- After a sentinel, entries belong to that platform's bucket until the next sentinel, so
  unconditional entries must come first.
- The output is the unconditional entries plus the current platform's bucket if that
  platform was listed, otherwise the `DEFAULT` bucket if one was given, otherwise nothing
  for that argument.
- A specific platform bucket always wins over `DEFAULT` when both match.

For the visibility-carrying lists (`SOURCES`, `INCLUDES`, `DEFINITIONS`, `DEPENDENCIES`,
`COPTS`, `LINKOPTS`), the `PUBLIC`/`PRIVATE` keyword is parsed first, so the sentinels appear
*inside* a visibility group and only affect that group. `DATA` carries no visibility, so its
sentinels appear at the top level.

```cmake
cpp_library(
    TARGET Platform
    SOURCES
        PRIVATE
            common.cpp          # always compiled
            WINDOWS   win32.cpp
            LINUX     posix.cpp
            MACOS     posix.cpp cocoa.mm
            DEFAULT   stub.cpp  # any platform not listed above
    DEPENDENCIES
        PUBLIC   fmt::fmt        # PUBLIC, every platform
        WINDOWS  ws2_32          # PUBLIC (still inside the PUBLIC group), Windows only
        PRIVATE
            LINUX pthread        # PRIVATE, Linux only
)
```

**Escaping a literal sentinel value.** The sentinel words are reserved, so a value that is
literally equal to one of them (most commonly a preprocessor definition such as `WINDOWS`)
must be preceded by the `LITERAL` escape marker. `LITERAL` is dropped and the entry that
follows it is added to the active bucket as an ordinary value instead of switching
platform sections:

```cmake
cpp_library(
    TARGET X
    DEFINITIONS
        PUBLIC LITERAL WINDOWS      # defines the macro WINDOWS on every platform
        WINDOWS LITERAL LINUX       # defines the macro LINUX only on Windows
)
```

`LITERAL` escapes exactly the one entry that follows it, so a later bare sentinel still
opens a section as usual; it escapes itself too (`LITERAL LITERAL` yields a literal
`LITERAL`); and a trailing `LITERAL` with nothing after it is a configure-time error.

### Source and header base directories

Targets does **not** glob or auto-discover source files — you always list `SOURCES`
explicitly. Relative entries are resolved against a base directory chosen by their
visibility:

- **PRIVATE** entries resolve relative to **`SOURCE_DIR`** (default: the calling
  `CMakeLists.txt` directory, `CMAKE_CURRENT_LIST_DIR`).
- **PUBLIC** entries resolve relative to **`HEADER_DIR`** (default:
  `${CMAKE_CURRENT_LIST_DIR}/Include`, capital "I").

Pass `SOURCE_DIR` / `HEADER_DIR` to change those bases; an absolute path is used as-is.

Each directory also joins the include path, once the target declares a header under it:
`HEADER_DIR` for the target and its consumers, `SOURCE_DIR` for the target alone.

### IDE Integration

Targets automatically:
- Creates source groups for Visual Studio
- Sets FOLDER properties for Solution Explorer organization
- Configures debugger working directories
- Organizes generated code into separate IDE folders

### MSVC Compiler Flags

On MSVC, every rule that creates a compiled target - `cpp_library`, `cpp_binary`,
`cpp_test`, `flatbuffer_cpp_library`, `protobuf_cpp_library`, `grpc_cpp_library`, and
`embed_binary` - injects a small, scoped set of flags into it:

- **`/utf-8`** — always applied. Treats source and execution character sets as UTF-8.
- **`/ZI`** (edit-and-continue debug info) — applied **only to Debug builds** (via a
  `$<$<CONFIG:Debug>:...>` generator expression), **only on x86/x64**, **only when no
  compiler launcher is configured**, and **only on targets not compiled with whole-program
  optimization** (both below). It is never applied to Release (where it de-optimizes the
  build) and is skipped on ARM/ARM64 (where it is invalid). The project setting
  [`EDIT_AND_CONTINUE OFF`](#project-settings) suppresses it entirely.
- **`/SAFESEH:NO`** — applied **only to x86 (32-bit) executables and shared libraries**,
  where it has effect. It is a no-op on x64, invalid on ARM64, and ignored on static
  libraries, so it is not injected in those cases.

#### Debug information under a compiler cache

`/Zi` and `/ZI` put debug information in a `.pdb` that all files of a target share, so ccache
refuses to cache the compile. When `CMAKE_CXX_COMPILER_LAUNCHER` is set, as
[`targets_enable_compiler_cache()`](#targets_enable_compiler_cache) sets it, targets get
**embedded debug information (`/Z7`)** instead. It carries the same information in the object
file, and the linker still writes a `.pdb` for programs and DLLs.

- With CMake 3.25 and `CMP0141 NEW`, this sets `MSVC_DEBUG_INFORMATION_FORMAT` for Debug and
  RelWithDebInfo. A project that sets `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT`, or passes the
  property through `PROPERTIES`, keeps its own format.
- Otherwise the format is a flag, and `/Z7` replaces `/Zi` and `/ZI` in the
  `CMAKE_<LANG>_FLAGS` variables of each directory that declares a rule.
- Edit-and-continue needs `/ZI`, so it is off whatever `EDIT_AND_CONTINUE` says.
  Configure without a compiler launcher to use it.
- Any launcher counts, including one from the environment variable `CMAKE_CXX_COMPILER_LAUNCHER`
  in a Visual Studio build, which ignores it. Unset the launcher for such a build tree.

#### Debug builds with LTO

A target carrying `INTERPROCEDURAL_OPTIMIZATION` — which the [`LTO`](#toolchain-hygiene-opt-in)
knob sets, and which `CMAKE_INTERPROCEDURAL_OPTIMIZATION` sets for every target — does not get
`/ZI`. `cl.exe` rejects `/GL` together with `/ZI` outright (`D8016`): `/GL` defers code
generation to link time, so no machine code reaches the object file for an edit to be spliced
into. Whole-program optimization is what the target asked for and `/ZI` arrives from a default,
so the default yields. Debug keeps the `.pdb` debug info CMake gives it by default (`/Zi`),
which `/GL` accepts.

Details worth knowing:

- **Only that target loses edit-and-continue.** The `EDIT_AND_CONTINUE` setting is untouched,
  and every target without whole-program optimization still gets `/ZI`.
- **The property is read per configuration, the way CMake reads it.**
  `INTERPROCEDURAL_OPTIMIZATION_DEBUG` decides Debug wherever it has a value and
  `INTERPROCEDURAL_OPTIMIZATION` answers when it does not, so a project that turns
  whole-program optimization on globally and off for Debug keeps edit-and-continue there.
  The test is a generator expression, so setting either property yourself, after the rule
  created the target, is honored too.
- **A compiler launcher configured as well changes nothing here.** Debug then gets the
  launcher's embedded debug info and there is no `/ZI` to suppress, so the two land on one
  debug format rather than two competing ones.
- **A format you name for the whole build stays yours to reconcile.** Setting
  `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT` to `EditAndContinue` puts `/ZI` on every target
  through the property, which is not the injection described here and not one Targets
  removes; on a target with whole-program optimization that is the `D8016` the compiler
  reports.
- **GCC and Clang are unaffected.** `-flto` conflicts with no debug format there.

Non-MSVC toolchains (GCC, Clang, clang-cl) receive none of these flags. You can add or
override any flag afterward with the standard `target_compile_options()` /
`target_link_options()` commands.

### Toolchain hygiene (opt-in)

`cpp_library`, `cpp_binary`, and `cpp_test` accept four **opt-in** knobs for warnings and
instrumentation. All are **off by default** (no target changes behavior unless it opts in)
and each is translated to the compiler-appropriate flag via `CXX_COMPILER_ID` generator
expressions, so MSVC-only and GCC/Clang-only forms never reach the wrong toolchain.

```cmake
cpp_library(
    TARGET MyLib
    SOURCES src/mylib.cpp
    WARNINGS strict          # off | default | strict
    WERROR                   # warnings as errors
    SANITIZERS address undefined
    LTO                      # link-time / interprocedural optimization
)
```

| Knob | MSVC | GCC / Clang |
|---|---|---|
| `WARNINGS strict` | `/W4` | `-Wall -Wextra -Wpedantic` |
| `WARNINGS off` | `/W0` | `-w` |
| `WARNINGS default` (or omitted) | *nothing* | *nothing* |
| `WERROR` | `/WX` | `-Werror` |
| `SANITIZERS <list>` | `/fsanitize=address` (address only, non-Debug configs) | `-fsanitize=<list>` on compile **and** link |
| `LTO` | `INTERPROCEDURAL_OPTIMIZATION` (`/GL` + `/LTCG`) | `INTERPROCEDURAL_OPTIMIZATION` (`-flto`) |

- **`WARNINGS`** accepts exactly one level; an unrecognized value is a configure-time error.
  `default` and an omitted keyword inject nothing.
- **`SANITIZERS`** takes a list. On GCC/Clang the same `-fsanitize=` flag is applied to both
  the compile and the link step (a sanitizer both instruments code and links a runtime).
  MSVC provides only AddressSanitizer, so only `address` is honored there (as a compile
  option — the linker links the runtime automatically); other requested sanitizers are
  skipped with a warning. On MSVC, AddressSanitizer is applied to **non-Debug**
  configurations only: Debug's runtime checks (`/RTC1`) are incompatible with
  `/fsanitize=address`, so Debug is a no-op instead of a hard error.
- **`LTO`** sets the `INTERPROCEDURAL_OPTIMIZATION` target property, gated on
  `check_ipo_supported()`, so it degrades to a warning instead of a hard error where the
  toolchain cannot do it. On MSVC it also costs the target edit-and-continue debug info in
  Debug builds, which `/GL` cannot coexist with (see
  [Debug builds with LTO](#debug-builds-with-lto)).
- These are compile/link settings. A header-only library compiles the placeholder
  translation unit, so they reach it like they reach any other library.

### C++ modules

Every rule that creates a compiled target - `cpp_library`, `cpp_binary`, `cpp_test`,
`flatbuffer_cpp_library`, `protobuf_cpp_library`, `grpc_cpp_library`, and `embed_binary` -
sets **`CXX_SCAN_FOR_MODULES OFF`** on it. Under CMP0155 - which is `NEW` for any project
declaring `cmake_minimum_required(VERSION 3.28)` or newer - CMake would otherwise run a
dependency-scanning pass over **every** translation unit of a target compiled as C++20 or
later, to discover `import`/`export module` declarations and order module compilation.
Targets has no section for declaring a module interface unit, so that scan can never find
one: it costs a preprocessing pass per source file, writes an empty modmap next to each
object, and no compile cache can serve it.

`cpp_library`, `cpp_binary`, and `cpp_test` default `CXX_STANDARD` to 23, so their targets are
in scanning range unless the caller asks for an older standard. The code-generation and embed
rules pin or inherit the standard instead, which does not keep them out of it: a project-wide
`CMAKE_CXX_STANDARD` of 20 or later puts them in range, and so does any dependency carrying an
`INTERFACE` compile feature such as `cxx_std_23`. CMake compiles a consumer at the highest
standard any of its compile features requires - above the consumer's own `CXX_STANDARD`, which
keeps reading whatever the rule set.

Three overrides win over the default, in increasing breadth:

```cmake
# One target that genuinely uses modules. Declare the interface units with the standard
# target_sources() file set -- Targets has no keyword for them -- and turn scanning back on.
cpp_library(TARGET Widgets SOURCES "Widgets.cpp")
target_sources(Widgets PUBLIC FILE_SET CXX_MODULES FILES "Widgets.ixx")
set_target_properties(Widgets PROPERTIES CXX_SCAN_FOR_MODULES ON)
```

- **`CMAKE_CXX_SCAN_FOR_MODULES`** - CMake's own variable, which initializes the property on
  every target created after it is set. Targets leaves the property alone when this variable is
  defined, so setting it keeps working as CMake documents it.
- **[`targets_configure(SCAN_FOR_MODULES)`](#project-settings)** - the project-wide escape hatch.
  Targets then leaves the property alone on every target it creates, so CMake's own
  CMP0155-governed default decides whether to scan.

## Project and package rules

### Project settings

`targets_configure()` holds what applies to a whole project. Call it once, after `project()` and
before the first rule.

```cmake
project(Engine VERSION 1.2 LANGUAGES CXX)
find_package(Targets CONFIG REQUIRED)

targets_configure(
  SOURCE_ROOT src
  HEADER_DIR include
  CXX_STANDARD 20
  WARNINGS strict
  DEFINITIONS WINDOWS NOMINMAX
  COMPILER_CACHE AUTO
  TESTING
  DEPENDENCIES "fmt CONFIG" "GTest CONFIG")
targets_import_all()
```

Every setting is optional. A switch stands alone, or takes `ON` or `OFF`.

| Layout | Default | |
|---|---|---|
| `SOURCE_ROOT <dir>` | `Source` | Where aliases, IDE folders and `targets_import_all()` start. |
| `BINARY_ROOT <dir>` | `Source` in the build tree | Build directories of imported directories. |
| `HEADER_DIR <dir>` | `Include` | Public headers, relative to each `CMakeLists.txt`. `.` keeps them beside the sources. |
| `DEPENDENCIES <package>...` | | Runs `find_package(<package> REQUIRED)` for each entry. Quote an entry with arguments: `"fmt 11 CONFIG"`. Takes [platform buckets](#platform-conditional-entries). |

| Compiling | Default | |
|---|---|---|
| `CXX_STANDARD <n>` | `CMAKE_CXX_STANDARD`, or else 23 | |
| `DEFINITIONS`, `COPTS`, `LINKOPTS` | | Private to each compiled target, ahead of its own. Take platform buckets. |
| `WARNINGS off\|default\|strict` | `default` | See [toolchain hygiene](#toolchain-hygiene-opt-in), also for the next three. |
| `WERROR` | off | |
| `SANITIZERS <name>...` | | |
| `LTO` | off | |
| `POSITION_INDEPENDENT_CODE` | CMake's | |
| `REPRODUCIBLE` | off | See [reproducible builds](#reproducible-builds). |
| `EDIT_AND_CONTINUE` | on | [`/ZI` for MSVC Debug builds](#msvc-compiler-flags). |
| `SCAN_FOR_MODULES` | off | See [C++ modules](#c-modules). |

| Building | Default | |
|---|---|---|
| `COMPILER_CACHE OFF\|AUTO\|REQUIRED` | none | Calls [`targets_enable_compiler_cache()`](#targets_enable_compiler_cache). `OFF` also removes a launcher that it left in the build tree. |
| `CACHE_BASE_DIR <dir>` | See there | Its `BASE_DIR`. |
| `CODEGEN_CACHE <dir>\|OFF` | A folder of the user | Where [`genrule(CACHEABLE)`](GENERATED_FILES.md#sharing-results-between-checkouts) keeps results. |
| `INCLUDE_CHECKS` | on | [Declared build inputs](#declared-build-inputs). `targets_audit` still checks on demand when this is off. |
| `STAGE_RUNTIME_DLLS` | on | [DLLs beside each program](#shared-libraries-on-windows). |
| `IDE_FOLDERS` | on | |
| `COMPILE_COMMANDS` | off | `compile_commands.json`, unless `CMAKE_EXPORT_COMPILE_COMMANDS` is set. |

| Testing | Default | |
|---|---|---|
| `TESTING` | off | Enables CTest and gives `BUILD_TESTING` its default. `-DBUILD_TESTING=OFF` still wins. |
| `TEST_FRAMEWORK gtest\|catch2\|doctest\|none` | `gtest` | |
| `TEST_DISCOVERY PRE_TEST\|POST_BUILD` | CMake's | When Google Test cases are listed. |

The first of these that names a value decides:

1. The argument of the rule. `NO_WERROR`, `NO_LTO`, `NO_PIC`, `WARNINGS default` and
   `SANITIZERS OFF` undo a setting. `NO_DEFAULT_FLAGS` skips every compiler and linker option
   that a target did not ask for itself, but keeps the standard.
2. A `TARGETS_<setting>` variable, for one build tree and every project in it:
   `cmake -DTARGETS_WERROR=ON -DTARGETS_SANITIZERS=address`. This works for the compiling settings
   and `HEADER_DIR`, `INCLUDE_CHECKS`, `STAGE_RUNTIME_DLLS` and `TEST_FRAMEWORK`. Two have older
   names, `TARGETS_MSVC_EDIT_AND_CONTINUE` and `TARGETS_TESTING_FRAMEWORK`.
3. `targets_configure()` of the enclosing `project()`. A project that you embed keeps its own
   settings and does not see yours.
4. A `TARGETS_DEFAULT_<setting>` variable, then the default above.

Before `project()`, a copy of `cmake/TargetsBootstrap.cmake` in your repository provides
`targets_read_version(MANIFEST vcpkg.json OUTPUT version)`, so that `project()` can take its
version from the manifest.

### Reproducible builds

With `targets_configure(REPRODUCIBLE)`, the same sources and the same compiler give the same
objects, libraries and programs: when you build again, and when somebody else builds in another
folder. This covers every configuration except Debug.

- MSVC compiles with `/experimental:deterministic` and `/pathmap`, puts debug information in the
  objects (`/Z7`), and archives and links with `/Brepro`, without incremental linking.
- GCC and Clang compile with `-ffile-prefix-map` and warn about `__DATE__` and `__TIME__`, as MSVC
  does. Archives carry no times or user ids, and build-tree run paths are relative.
- `__FILE__` and debug information name `./src/a.cpp`, and `./_build/...` for the build tree. Tell a
  debugger where the sources are, for example with `set substitute-path . /path/to/checkout` in
  gdb.

Still different from build to build: `.pdb` files, and with LTO under GCC and Clang the objects,
although not the programs. A header outside both trees, for example of an installed package,
keeps its path in `__FILE__`.

The compiler cache works as before, also across checkouts.

### Libraries without a compiled file

COMPILE_FEATURES accepts the same visibility and platform syntax as COPTS. Explicit INTERFACE
libraries accept public usage requirements and no private build inputs. OBJECT selects object
libraries. The default remains compiled STATIC. TARGETS_HEADER_ONLY is true when a rule supplies
no compilation unit of its own.

Set `TARGETS_LEGACY_KEYWORDS` to ON to keep the 0.12 cpp rule grammar for legacy value lists. See
[migration](MIGRATION.md) for reserved names.

### Testing and resources

```cmake
targets_test(NAME check COMMAND runner --verify DEPENDENCIES runner
  WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}" LABELS smoke TIMEOUT 10)
targets_resources(TARGET runner FILES settings.json DIRECTORIES assets DESTINATION data)
```

targets_test also accepts ENVIRONMENT, RESOURCE_LOCK, FIXTURES_SETUP, FIXTURES_REQUIRED,
FIXTURES_CLEANUP, RUN_SERIAL, EXPECTED_FAILURE and SKIP_RETURN_CODE. DEPENDENCIES
are build targets. cpp_test defaults to the project's TEST_FRAMEWORK. Set
FRAMEWORK to gtest, catch2, doctest or none. NO_MAIN lets you supply main. Non-GTest
frameworks register one CTest entry per executable and need installed packages.

Resources keep their basenames under a relative destination. DATA uses the same
staging machinery. A build removes the copy of a file that is gone, unless something else has
changed the copy since. An unchanged build runs nothing for files. Directories are looked
through in every build, by size and time, except with Ninja on Linux and macOS.
The name of a [genrule()](#genrule) under FILES stands for everything that it makes, which keeps
its folders. Declare other generated files as FILES, by their full path.

### Build output locations

`CMAKE_BINARY_DIR` is the top-level directory selected by `cmake -B`. It can be
inside the checkout or a sibling directory. Relative output paths below start
in `CMAKE_CURRENT_BINARY_DIR` unless a different base is shown. Source inputs
retain their source-relative semantics.

| Rule | Default writes |
| --- | --- |
| `targets_configure`, imports, discovery | Imported directories use `PROJECT_BINARY_DIR/Source` or `BINARY_ROOT`. Discovery skips the configured build tree. |
| `cpp_library`, `cpp_binary`, `cpp_target` | CMake target artifacts, the include policy in `_targets/<target>`, export headers in `<target>.export`. The records that all targets share live in `CMAKE_BINARY_DIR/_targets`. |
| `cpp_test`, `targets_test` | Default test directories under `_tests/`. Test registration and probes stay in the binary tree. |
| `targets_resources`, `DATA`, runtime DLL staging | Files beside the target binary, with directory manifests in the binary tree. |
| `embed_binary` | `_embed_binary/<target>` or `OUTPUT_DIR`. |
| `flatbuffer_cpp_library` | Headers under `_flatbuffer_cpp_library/<target>` and schemas under `PROJECT_BINARY_DIR/flatbuffers` or `BINARY_SCHEMAS_DIR`. Inputs outside `SCHEMA_ROOT_DIR` use `_external/<directory hash>` under each output root. |
| `protobuf_cpp_library`, `grpc_cpp_library` | Generated headers and sources under `_protobuf_cpp_library/<target>`. |
| `genrule` | What it declares, notes in `_targets/<rule>`, a private folder in `CMAKE_BINARY_DIR/_targets/run` while a tool runs, and with `CACHEABLE` a cache in the folder of the user. |
| `targets_inventory` | JSON at `OUTPUT`. |
| `INSTALL`, `EXPORT`, `targets_package`, `targets_distribution` | Package configuration, export metadata and CPack build products in the binary tree. Installation writes to the chosen install prefix. |

Keep output paths under the top-level binary directory. Paths can refer to
another subdirectory of the same build. The checks cover declared paths,
including cache restores. On Windows, keep links and junctions out of these
output paths below the selected build root. The checks cannot sandbox arbitrary commands, custom
generator flags, test programs or changes to the filesystem during the build.

Explicit absolute skill deployment, shared cache locations, native CMake
output overrides and test working directories can direct writes elsewhere.
External tools such as vcpkg and ccache manage their own caches. To keep
an installation local too, use `cmake --install Build --prefix Build/stage`.
Configuring with identical source and binary directories provides no separation.

### Declared build inputs

Every C++ rule checks project includes automatically. For example, if
`Widget.hpp` includes `Color.hpp` and only `Widget.cpp` includes `Log.hpp`,
declare the dependencies on the targets that publish those files.

```cmake
cpp_library(TARGET Widget
  SOURCES PUBLIC Widget.hpp PRIVATE Widget.cpp WidgetImpl.hpp
  DEPENDENCIES PUBLIC Color PRIVATE Log)
targets_get_file_owner(FILE Include/Widget.hpp OUTPUT owners)
```

The query returns registered owners at the point of the call. Paths are
relative to the calling source directory. Use absolute paths for generated files.

Headers are included from where they are, so a directory on the include path can hold files
that no target declares. Including one is an error, whatever `INCLUDES` says:

- A target may include its own files and the public headers of its direct dependencies. The
  private files of a dependency, and the headers of its dependencies, are off limits.
- A dependency added with a plain `target_link_libraries()` call counts as well.
- A header declared for another platform is accepted in the code of that platform. A compile
  that reaches it here fails.
- Headers in `PRECOMPILE_HEADERS` need no second mention in `SOURCES`.
- A library that no rule created, from `add_library()` or a package, declares its headers
  with its include directories. Including one from inside the project requires a dependency on
  the library. Its own internals, and headers outside the project, are not checked.

Two checks enforce this. Before a target compiles, a scan reads its files and reports every
include line that breaks a rule, in inactive `#if` branches too. Then a compiler launcher
follows each compile, which covers names that a macro assembles. The launcher needs Ninja, or
Makefiles with GCC or Clang. **Visual Studio and Xcode run no launchers and rely on the scan.**

Run `cmake --build build --target targets_audit --config Release` to scan all targets
at once. Generate missing outputs before relying on the full report. These checks help
prevent mistakes and do not sandbox arbitrary tools.

Declare imported schemas on the same rule or a direct schema dependency. CMake reports one that
is missing, and the compilers of schemas find no others.

### Packages

A package is what `cmake --install` puts into a folder and what an archive holds: programs with their
data, and libraries for other projects. One call describes all of it.

```cmake
targets_package(
    NAME Engine
    LIBRARIES Engine::Core::Core Engine::Audio::Mixer
    BINARIES
        Engine::Player::Player
        INTO tools Engine::Packer::Packer
    FILES Engine::Shaders::Compiled
    DIRECTORIES Assets
    EXCLUDE "*.psd"
    LICENSE LICENSE
    README README.md
    ARCHIVES ZIP
)
```

```sh
cmake --build build --config Release
cmake --install build --config Release --prefix out   # a folder
cd build && cpack -C Release                          # Engine-<version>-<system>.zip
```

[Installing & exporting libraries](#installing--exporting-libraries) lists which files go where, and
how another project uses the libraries. [`examples/packaging`](../examples/packaging) is a small
project to start from.

#### `targets_package()`

```cmake
targets_package(
    NAME <name>
    [LIBRARIES <target>...]
    [BINARIES [INTO <folder>] <target>...]
    [FILES [INTO <folder>] <file-or-rule>...]
    [DIRECTORIES [INTO <folder>] <folder-or-rule>...]
    [PROGRAMS [INTO <folder>] <file-or-rule>...]
    [EXCLUDE <pattern>...]
    [DEPENDENCIES "<find_package arguments>"...]
    [VERSION <version>]
    [COMPATIBILITY <mode>]
    [LICENSE <file>]
    [README <file>]
    [ARCHIVES <generator>...]
    [RUNTIME_DEPENDENCIES AUTO]
    [RUNTIME_SEARCH_DIRS <dir>...]
    [RUNTIME_EXCLUDE_REGEXES <regex>...]
    [RUNTIME_COMPONENT <component>]
    [DEVELOPMENT_COMPONENT <component>]
    [SYMBOLS_COMPONENT <component>]
)
```

- **NAME** (required): The name for `find_package()`. It also replaces the first part of the
  labels: `MyProject::Audio::Mixer` in the package `Engine` is `Engine::Audio::Mixer`.
- **LIBRARIES**: Libraries for other projects to link, with their `PUBLIC` headers. What consumers
  need to link them has to be in this list or in another package. CMake stops if something is
  missing.
- **BINARIES**: Programs, with their `DATA` and the shared libraries of the build that they need. A
  shared library under `BINARIES` is a plugin: it comes without headers. Programs can also come from
  a package, such as `flatbuffers::flatc`.
- **FILES**, **DIRECTORIES**, **PROGRAMS**: Anything else. `PROGRAMS` are files to run, such as shell
  scripts. The name of a [rule](GENERATED_FILES.md) stands for what it makes, which keeps its folders.
  A directory keeps its name. With a slash at the end, as in `Assets/`, only its contents are
  installed.
- **INTO**: The folder of the package for the entries after it. At first it is `bin` for `BINARIES`
  and `PROGRAMS`, and `share/<NAME>` for `FILES` and `DIRECTORIES`.
- **EXCLUDE**: Files and folders to leave out of `DIRECTORIES`, such as `"*.psd"`.
- **DEPENDENCIES**: Packages for the config to find first, each in quotes, such as
  `"fmt 10 CONFIG"`. The config finds the packages behind the exported libraries by itself, without
  a version. List one to set the version or components, or when CMake cannot tell which package
  provides a target, which stops with a message.
- **VERSION**: Default: the version of the project.
- **COMPATIBILITY**: The requests that the version satisfies, as for CMake's
  `write_basic_package_version_file()`. Default: `SameMinorVersion` before 1.0, when a minor version
  may break its users, and `SameMajorVersion` from then on.
- **LICENSE**, **README**: Go to `share/<NAME>`, and into the archives.
- **ARCHIVES**: The [CPack generators](https://cmake.org/cmake/help/latest/manual/cpack-generators.7.html)
  that `cpack` uses, such as `ZIP`, `TGZ`, `DEB` or `NSIS`. One package of a build can have it.
  Without effect if another project embeds this one.
- **RUNTIME_DEPENDENCIES AUTO**: Also install the shared libraries of other packages that the
  programs need, except for those of the system. This needs CMake 3.21 and a build for the same
  system. `RUNTIME_SEARCH_DIRS` helps to find them, and `RUNTIME_EXCLUDE_REGEXES` leaves some out by
  their path. Check that you may redistribute them.
- **RUNTIME_COMPONENT**, **DEVELOPMENT_COMPONENT**: Other names for the components `Runtime` and
  `Development`. `cmake --install build --component Runtime` leaves out what only developers need.
- **SYMBOLS_COMPONENT**: A component for the `.pdb` files of MSVC, which are left out otherwise.

All lists accept [platform keywords](#platform-conditional-entries). Everything is an ordinary
`install()` rule, so further ones can stand beside it.

#### `targets_package_files()`

Add files to a package from the `CMakeLists.txt` that has them, or to another component. The call can
come before or after `targets_package()`.

```cmake
targets_package_files(
    PACKAGE <name>
    [FILES [INTO <folder>] <file-or-rule>...]
    [DIRECTORIES [INTO <folder>] <folder-or-rule>...]
    [PROGRAMS [INTO <folder>] <file-or-rule>...]
    [EXCLUDE <pattern>...]
    [DESTINATION <folder>]
    [COMPONENT <component>]
)
```

- **DESTINATION**: The folder for entries without `INTO`. The default is that of `targets_package()`.
- **COMPONENT**: Default: the runtime component of the package.

#### `targets_distribution()`

Describe the archives and installers of a build in more detail than `ARCHIVES` does, for example with
several packages. Call it once, at the end of the top-level `CMakeLists.txt`.

```cmake
targets_distribution(
    NAME <name>
    [PACKAGES <name>...]
    [COMPONENTS <component>...]
    [GENERATORS <generator>...]
    [VERSION <version>]
    [VENDOR <name>]
    [DESCRIPTION <text>]
    [LICENSE <file>]
    [README <file>]
)
```

- **PACKAGES**: The packages to include, with all of their components but the symbols. Default:
  everything that the build installs.
- **COMPONENTS**: A choice of components instead. Packages that share the name of a component travel
  together.
- **GENERATORS**: As `ARCHIVES` above. CMake stops if the tool for `NSIS`, `DEB` or `RPM` is missing.

`CPACK_*` variables that are set before the call take precedence. Archives have no folder around
their files. `set(CPACK_COMPONENT_INCLUDE_TOPLEVEL_DIRECTORY ON)` adds one, which does not work for
`DEB` and `RPM`.

### Inspection

`targets_get_targets(OUTPUT names TYPE LIBRARY UNDER src)` filters registered targets
by optional type and subtree. Types include LIBRARY, EXECUTABLE, TEST and CODEGEN.
`targets_get_dependencies(TARGET app OUTPUT deps TRANSITIVE VISIBILITY PUBLIC)`
resolves aliases to native names. Omit TRANSITIVE for direct edges. Omit VISIBILITY
for both scopes. PRIVATE subtracts the public interface. Queries follow visible
targets including imports and simple LINK_ONLY expressions. Arbitrary generator
expressions remain unevaluated. `targets_inventory(OUTPUT path)` writes sorted JSON
with arrays of raw target properties, including generator expressions.
`targets_validate(NO_CYCLES NO_TEST_DEPENDENCIES NO_UNRESOLVED_DEPENDENCIES NO_ABSOLUTE_INSTALL_PATHS)`
checks visible edges, and that exported libraries name no include directory or library file of this
computer. Static link cycles are supported.

# API reference

Every rule is a CMake function with named arguments. In the signatures, `[...]` marks what is
optional, and `...` a list. New to Targets? The [README](../README.md) builds a small project step by
step, and [What the rules do for you](FEATURES.md) explains the checks, caches and defaults behind them.

| C++ targets | |
| --- | --- |
| [`cpp_library()`](#cpp_library) | A library |
| [`cpp_binary()`](#cpp_binary) | A program |
| [`cpp_test()`](#cpp_test) | A test program |

| Files | |
| --- | --- |
| [`genrule()`](#genrule) | Files that a tool makes |
| [`flatbuffer_cpp_library()`](#flatbuffer_cpp_library) | A library from FlatBuffers schemas |
| [`protobuf_cpp_library()`, `grpc_cpp_library()`](#protobuf_cpp_library--grpc_cpp_library) | A library from `.proto` files |
| [`embed_binary()`](#embed_binary) | A library that holds the contents of files |
| [`targets_resources()`](#targets_resources) | Data files beside a program |

| Projects | |
| --- | --- |
| [`targets_configure()`](#project-settings) | The settings of a project |
| [`targets_import_all()`](#labels-and-directories) and others | Which directories take part |
| [`targets_enable_compiler_cache()`](#targets_enable_compiler_cache) | ccache or sccache |
| [`targets_test()`](#targets_test) | A test that runs any command |
| [`targets_package()`](#targets_package) and others | What to install and to ship |
| [`targets_validate()`](#inspection) and others | Look at the targets of a project |
| [Rules of your own](#rules-of-your-own) | Functions for rules that you write |

| Topics | |
| --- | --- |
| [PUBLIC and PRIVATE](#public-and-private) | Who sees what |
| [Platform-conditional entries](#platform-conditional-entries) | `WINDOWS`, `LINUX`, `MACOS`, ... |
| [Entries for some configurations](#entries-for-some-configurations) | `$<$<CONFIG:Debug>:...>` |
| [Declared build inputs](#declared-build-inputs) | Why an `#include` can be an error |
| [Header-only libraries](#header-only-libraries), [shared libraries](#shared-libraries-on-windows), [C++ modules](#c-modules) | Special kinds of libraries |
| [Warnings, sanitizers and LTO](#warnings-sanitizers-and-lto), [flags for MSVC](#msvc-compiler-flags) | Compiler options |
| [Reproducible builds](#reproducible-builds), [build output locations](#build-output-locations) | What a build leaves behind |
| [Requirements](#requirements) | CMake versions and tools |

## C++ targets

### `cpp_library()`

```cmake
cpp_library(
    TARGET <name>
    [STATIC | SHARED | OBJECT | INTERFACE]
    [SOURCES [PUBLIC <file-or-rule>...] [PRIVATE <file-or-rule>...]]
    [DEPENDENCIES [PUBLIC <target>...] [PRIVATE <target>...]]
    [INCLUDES [PUBLIC <dir>...] [PRIVATE <dir>...]]
    [DEFINITIONS [PUBLIC <definition>...] [PRIVATE <definition>...]]
    [COPTS [PUBLIC <option>...] [PRIVATE <option>...]]
    [LINKOPTS [PUBLIC <option>...] [PRIVATE <option>...]]
    [COMPILE_FEATURES [PUBLIC <feature>...] [PRIVATE <feature>...]]
    [DATA <file-dir-or-rule>...]
    [HEADER_DIR <dir>]
    [SOURCE_DIR <dir>]
    [CXX_STANDARD <standard>]
    [WARNINGS <off|default|strict>]
    [WERROR | NO_WERROR]
    [SANITIZERS <name>...]
    [LTO | NO_LTO]
    [NO_PIC]
    [NO_DEFAULT_FLAGS]
    [EXPORT_HEADER | WINDOWS_EXPORT_ALL_SYMBOLS]
    [VERSION <version>]
    [SOVERSION <version>]
    [PRECOMPILE_HEADERS [PUBLIC <header>...] [PRIVATE] <header>...]
    [UNITY_BUILD]
    [UNITY_BUILD_BATCH_SIZE <count>]
    [INSTALL]
    [EXPORT <export-set>]
    [NAMESPACE_ROOT <dir>]
    [FOLDER <path>]
    [PROPERTIES <property> <value>...]
)
```

```cmake
cpp_library(
    TARGET Mixer
    SOURCES
        PUBLIC
            audio/mixer.h
        PRIVATE
            mixer.cpp
            WINDOWS
                wasapi.cpp
            LINUX
                alsa.cpp
    DEPENDENCIES
        PUBLIC
            Engine::Core::Core
        PRIVATE
            spdlog::spdlog
)
```

| What it is made of | |
| --- | --- |
| `TARGET` | The name. Required. |
| `STATIC`, `SHARED`, `OBJECT`, `INTERFACE` | The kind of library. Default: `STATIC`. An `INTERFACE` library has nothing to compile and no `PRIVATE` part. |
| `SOURCES` | All files of the library, headers too. `PUBLIC` files are for others to include, `PRIVATE` ones are its own. See [files](#files-of-a-target). |
| `DEPENDENCIES` | Libraries to link: names, [labels](#labels-and-directories) and targets of packages. `PUBLIC` for those that a `PUBLIC` header includes. |
| `DATA` | Files, folders and [rules](GENERATED_FILES.md) that programs need when they run. They are copied beside the library and [kept up to date](#targets_resources), and do not follow the library to the programs that link it, neither in the build nor in a package. What a program reads belongs into its own `DATA`. An `OBJECT` or `INTERFACE` library cannot have any. |

| How to compile it | |
| --- | --- |
| `INCLUDES` | Further include directories. `HEADER_DIR` and `SOURCE_DIR` are there already. |
| `DEFINITIONS` | Preprocessor definitions, such as `NAME` or `NAME=1`. |
| `COPTS`, `LINKOPTS` | Options for the compiler and the linker. `PRIVATE` linker options of a static library have no effect, because only what links it runs a linker. |
| `COMPILE_FEATURES` | Names for `target_compile_features()`, such as `cxx_std_20`. A `PUBLIC` one makes consumers use at least that standard. |
| `CXX_STANDARD` | Default: that of the [project](#project-settings), then `CMAKE_CXX_STANDARD`, then 23. |
| `WARNINGS`, `WERROR`, `SANITIZERS`, `LTO` | See [warnings, sanitizers and LTO](#warnings-sanitizers-and-lto). |
| `NO_WERROR`, `NO_LTO`, `NO_PIC`, `NO_DEFAULT_FLAGS` | Leave out a setting of the project, or all of its compiler and linker options. |
| `PRECOMPILE_HEADERS` | Headers to compile only once, such as `<vector>` or `common.h`. `PUBLIC` ones also for those who link the library in this build. |
| `UNITY_BUILD`, `UNITY_BUILD_BATCH_SIZE` | Compile several files as one, 16 by default. |

| Where it goes | |
| --- | --- |
| `HEADER_DIR` | Where relative `PUBLIC` files are. Default: that of the project, or else `Include`. |
| `SOURCE_DIR` | Where relative `PRIVATE` files are. Default: the directory of the `CMakeLists.txt`. |
| `INSTALL`, `EXPORT` | See [installing](#installing--exporting-libraries). |
| `EXPORT_HEADER`, `WINDOWS_EXPORT_ALL_SYMBOLS` | How a [shared library](#shared-libraries-on-windows) offers its symbols. |
| `VERSION`, `SOVERSION` | Versions in the file name of a shared library. |
| `NAMESPACE_ROOT` | Where the [label](#labels-and-directories) starts, relative to the `CMakeLists.txt`. Default: `SOURCE_ROOT` of the project. |
| `FOLDER` | Folder in an IDE. Default: that of the label. |
| `PROPERTIES` | Any other properties of a CMake target. A value can be empty or a list: `PREFIX ""`. |

A library with nothing to compile that also offers nothing to those who link it, neither a file nor a
dependency nor a `PUBLIC` entry, is an error. It is usually a mistake.

### `cpp_binary()`

```cmake
cpp_binary(
    TARGET <name>
    [SOURCES <file-or-rule>...]
    [DEPENDENCIES <target>...]
    [DATA <file-dir-or-rule>...]
    [WORKING_DIRECTORY <dir>]
    [COMMAND_ARGUMENTS <arguments>]
    [INCLUDES <dir>...]
    [DEFINITIONS <definition>...]
    [COPTS <option>...]
    [LINKOPTS <option>...]
    [COMPILE_FEATURES <feature>...]
    [SOURCE_DIR <dir>]
    [CXX_STANDARD <standard>]
    [WARNINGS <off|default|strict>]
    [WERROR | NO_WERROR]
    [SANITIZERS <name>...]
    [LTO | NO_LTO]
    [NO_PIC]
    [NO_DEFAULT_FLAGS]
    [PRECOMPILE_HEADERS <header>...]
    [UNITY_BUILD]
    [UNITY_BUILD_BATCH_SIZE <count>]
    [INSTALL]
    [EXPORT <export-set>]
    [NAMESPACE_ROOT <dir>]
    [FOLDER <path>]
    [PROPERTIES <property> <value>...]
)
```

```cmake
cpp_binary(
    TARGET Player
    SOURCES
        main.cpp
        options.h
        options.cpp
    DATA
        settings.json
        sounds
    DEPENDENCIES
        Engine::Audio::Mixer
)
```

The arguments mean the same as for [`cpp_library()`](#cpp_library), with these differences:

- **Lists are plain**, without `PUBLIC` and `PRIVATE`. Nobody links a program, so there is nobody to
  hide something from.
- All files are relative to `SOURCE_DIR`, headers too.
- `DATA` is copied beside the program, where it finds the files when it is started in its own folder. Only
  the last part of a path counts: `config/settings.json` becomes `settings.json`, and the folder
  `assets/sounds` becomes `sounds`. [`targets_resources()`](#targets_resources) can use other folders.
- For a plugin that the program loads, or another program that it starts, write
  `DATA $<TARGET_FILE:Plugin>`. Its shared libraries come along, in the build and in a package.
- `WORKING_DIRECTORY` and `COMMAND_ARGUMENTS` are for the debugger of Visual Studio. The default is the
  folder of the program, as in other IDEs. A relative path names a folder beside the `CMakeLists.txt`, or
  else one in the build directory. The arguments are one text: `"--level 3"`.

On Windows, the DLLs that a program needs are [copied beside it](#shared-libraries-on-windows).

### `cpp_test()`

```cmake
cpp_test(
    TARGET <name>
    [FRAMEWORK <gtest|catch2|doctest|none>]
    [NO_MAIN]
    [SIZE <small|medium|large|enormous>]
    [TIMEOUT <seconds>]
    [LABELS <label>...]
    [ARGS <argument>...]
    [ALLOW_NO_TESTS]
    [<any argument of cpp_binary()>...]
)
```

```cmake
cpp_test(
    TARGET MixerTest
    SOURCES
        mixer_test.cpp
    DATA
        test_sounds
    DEPENDENCIES
        Engine::Audio::Mixer
    SIZE small
    LABELS
        audio
)
```

A test is a program that CTest runs: `ctest --test-dir build -C Release`, or
`ctest -L audio` for those with this label. The tests need `targets_configure(TESTING)`. With
`-DBUILD_TESTING=OFF` there are no test programs.

| Argument | |
| --- | --- |
| `FRAMEWORK` | Default: `gtest`, or that of the [project](#project-settings). `none` is for a program that returns 0 on success. |
| `NO_MAIN` | The test has a `main()` of its own. Otherwise the framework provides it. |
| `SIZE` | How long the test may take: `small` 60 seconds, `medium` 5 minutes, `large` 15 minutes, `enormous` an hour. |
| `TIMEOUT` | The same in seconds. |
| `LABELS` | Labels for `ctest -L`. |
| `ARGS` | The command line for CTest. For Google Test, empty arguments and those with a semicolon need CMake 3.31. |
| `ALLOW_NO_TESTS` | A program without a single Google Test case fails, unless you allow it. |
| `WORKING_DIRECTORY` | Default: a folder of its own that holds the program and its `DATA`. A relative path names a folder beside the `CMakeLists.txt`, or else one in the build directory, which is also what `.` stands for. |

The framework comes from a package such as `gtest` in vcpkg. Targets never downloads it. With Google
Test, each `TEST()` is a test of CTest. With the others, the program is one test.

CTest tells tests apart by their names alone. If two programs have a test of the same name, both run in
the folder and with the settings of one of them, and a warning says so.

## Files

### `genrule()`

Run a tool during the build to make files. [Generating files](GENERATED_FILES.md) is the guide, and has
more about each argument.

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

```cmake
genrule(
    TARGET Enums
    TOOL make_enum.py
    FOR_EACH
        color.txt
        shape.txt
    OUTPUTS
        <STEM>.h
        <STEM>.cpp
    ARGUMENTS
        <INPUT>
        <OUTPUTS>
)
```

| Argument | |
| --- | --- |
| `TOOL` | What to run: a Python or CMake script, a program of the project or of a package, an interpreter with its script, or a program of the computer. [More](GENERATED_FILES.md#the-tool) |
| `INPUTS` | Files and rules that every run reads. The tool sees nothing else of the project. [More](GENERATED_FILES.md#inputs) |
| `FOR_EACH` | Run the tool once for each of these files, instead of once in all. |
| `OUTPUTS` | The files that a run makes, relative to the build directory. [More](GENERATED_FILES.md#outputs) |
| `OUTPUT_DIRECTORIES` | Folders whose files [only the tool knows](GENERATED_FILES.md#files-whose-names-only-the-tool-knows). |
| `BYPRODUCTS` | Further outputs, such as a log, that the placeholders leave out. |
| `ARGUMENTS` | The command line, with placeholders such as `<INPUT>`, `<OUTPUT>` and `<STEM>`. [All of them](GENERATED_FILES.md#placeholders) |
| `ENVIRONMENT` | Variables for the tool. It does not get those of your shell. |
| `WORKING_DIRECTORY` | Where the tool runs. Default: the build directory of the `CMakeLists.txt`. |
| `CACHEABLE` | [Share the results](GENERATED_FILES.md#sharing-results-between-checkouts) between checkouts. |
| `LOCAL` | Run the tool [in place](GENERATED_FILES.md#tools-that-find-their-own-inputs) and with your environment. |
| `DEPFILE` | The tool writes down what it read. Needs `LOCAL`. |
| `ALL` | Make the files in every build, even if no target uses them. |

`TARGET`, `TOOL`, and one of `OUTPUTS` and `OUTPUT_DIRECTORIES` are required.

The name of the rule stands for its files: under `SOURCES` and `DATA` of the C++ rules, under `FILES`
of `targets_resources()` and `targets_package()`, and under `INPUTS` and `FOR_EACH` of other rules.

`targets_codegen()` is the older name. It takes `DEPENDENCIES` as another word for `INPUTS`, and has
no `FOR_EACH`, `OUTPUT_DIRECTORIES`, `LOCAL`, `DEPFILE` and `ALL`.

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

```cmake
find_package(flatbuffers CONFIG REQUIRED)

flatbuffer_cpp_library(
    TARGET GameSchemas
    SCHEMAS
        schemas/player.fbs
        schemas/world.fbs
    SCHEMA_ROOT_DIR schemas
    DEPENDENCIES
        Engine::Core::CoreSchemas
)
```

| Argument | |
| --- | --- |
| `SCHEMAS` | The `.fbs` files, and rules that make some. Required. |
| `SCHEMA_ROOT_DIR` | Where the names in `include` statements start. A schema `Game/Player.fbs` in there becomes `#include "Game/Player_generated.h"`. Default: `SOURCE_ROOT` of the project, or the directory of a `CMakeLists.txt` that is not in there. |
| `INCLUDE_PREFIX` | A folder in front of these names. With `game`, C++ files say `#include "game/player_generated.h"`. `flatc` puts it in front of every schema that these ones include, so the libraries under `DEPENDENCIES` have to have the same one. |
| `DEPENDENCIES` | The libraries whose schemas these ones include. Linked `PUBLIC`. |
| `FLAGS` | Flags for `flatc`, instead of `--scoped-enums --gen-object-api --keep-prefix`. |
| `BINARY_SCHEMAS_DIR` | Where the binary schemas (`.bfbs`) go. Default: `flatbuffers` in the build directory of the project. The property `FLATBUFFERS_BINARY_SCHEMAS` of the target lists them. |
| `BINARY_SCHEMA_FLAGS` | Flags for the binary schemas, such as `--bfbs-builtins`. |

`flatc` and the runtime library come from `find_package(flatbuffers CONFIG)`. Debian and Ubuntu call the
package `FlatBuffers`, and `find_package(FlatBuffers NAMES flatbuffers FlatBuffers CONFIG)` finds either
one. If the package has no `flatc`, set `FLATBUFFERS_FLATC_EXECUTABLE` to its path.

### `protobuf_cpp_library()` / `grpc_cpp_library()`

Make a C++ library from Protocol Buffers schemas. `grpc_cpp_library()` takes the same arguments
and adds the service stubs (`.grpc.pb.h`) and `gRPC::grpc++`.

```cmake
protobuf_cpp_library(
    TARGET <name>
    PROTOS <proto-or-rule>...
    [PROTO_ROOT_DIR <dir>]
    [IMPORT_DIRS <dir>...]
    [DEPENDENCIES <target>...]
    [FLAGS <flag>...]
    [NAMESPACE_ROOT <dir>]
)
```

```cmake
find_package(Protobuf REQUIRED)
find_package(gRPC REQUIRED)

protobuf_cpp_library(
    TARGET AddressBookProtos
    PROTOS
        proto/addressbook.proto
    PROTO_ROOT_DIR proto
)

grpc_cpp_library(
    TARGET GreeterServices
    PROTOS
        proto/greeter.proto
    PROTO_ROOT_DIR proto
    DEPENDENCIES
        AddressBookProtos
)
```

| Argument | |
| --- | --- |
| `PROTOS` | The `.proto` files, and rules that make some. Required. |
| `PROTO_ROOT_DIR` | Where the names in `import` statements start. It has to hold all of the files. A schema `people/person.proto` in there becomes `#include "people/person.pb.h"`. Default: the directory of the `CMakeLists.txt`. |
| `IMPORT_DIRS` | Further folders to look for imports in, for schemas that no library here is made from. |
| `DEPENDENCIES` | The libraries whose schemas these ones import. Linked `PUBLIC`. |
| `FLAGS` | Additional flags for `protoc`. |
| `NAMESPACE_ROOT` | As for `cpp_library()`. |

`protoc` and the runtime library come from `find_package(Protobuf)`, and the plugin for services
from `find_package(gRPC)`. Without them, set `Protobuf_PROTOC_EXECUTABLE` and
`GRPC_CPP_PLUGIN_EXECUTABLE` to their paths. The library is compiled as C++17 if the project uses
an older standard.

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

```cmake
embed_binary(
    TARGET EmbeddedAssets
    FILES
        assets/logo.png
    NAMESPACE my_app::assets
)
```

```cpp
#include "logo_png.h"

show(my_app::assets::logo_png_data, my_app::assets::logo_png_size);
```

| Argument | |
| --- | --- |
| `FILES` | The files, and rules that make some. Required. |
| `NAMESPACE` | The C++ namespace of the declarations. Default: `embedded`. |
| `OUTPUT_DIR` | Where the generated files go, in the build directory. Default: `_embed_binary/<name>`. |

The header is named after the file, with `_` for each character that C++ does not accept in a
name. The contents become a C++ array, which compilers digest slowly if it has many megabytes.
[CMakeRC](https://github.com/vector-of-bool/cmrc) is an alternative that embeds whole directories.

### `targets_resources()`

Copy files beside a program, or beside a static or shared library. `DATA` does this in the rule itself.
This function puts them into another folder, or adds them to a target that no rule made.

```cmake
targets_resources(
    TARGET <target>
    [FILES <file-or-rule>...]
    [DIRECTORIES <folder>...]
    [DESTINATION <folder>]
)
```

```cmake
targets_resources(
    TARGET Player
    FILES
        settings.json
    DIRECTORIES
        assets/sounds
    DESTINATION data
)
```

This copies `data/settings.json` and `data/sounds` beside the program.

- Each file and folder keeps its name below `DESTINATION`, a folder beside the program. A slash at the
  end of a folder changes nothing. The files of a [rule](GENERATED_FILES.md) keep their folders, too.
- `$<TARGET_FILE:Plugin>` stands for the program or shared library that the target `Plugin` makes. It is
  built first.
- A file or folder that does not exist is an error, unless a rule before this one makes it.
- The build copies what has changed, on either side: a file that a test overwrote is restored. A
  copy whose original or entry is gone is removed. Files outside of the build directory never are.
- As for source files, the time of a file tells whether it has changed. Tools that write an older version
  into the same file and keep its time, such as `cp -p`, go unnoticed.
- Two different files for the same place are an error, also when they belong to two programs in one
  folder. Such programs can share a file.
- A folder is copied without the build directory, if that is in there. A link in it that leads to another
  folder, or nowhere, is an error. List the other folder as well.
- With `BUILD_TESTING=OFF`, a call for a `cpp_test()` does nothing.

## Projects

### Project settings

`targets_configure()` holds what applies to a whole project. Call it once, after `project()` and
before the first rule.

```cmake
targets_configure(
    [SOURCE_ROOT <dir>]
    [BINARY_ROOT <dir>]
    [HEADER_DIR <dir>]
    [DEPENDENCIES "<find_package arguments>"...]
    [CXX_STANDARD <standard>]
    [DEFINITIONS <definition>...]
    [COPTS <option>...]
    [LINKOPTS <option>...]
    [WARNINGS <off|default|strict>]
    [WERROR [ON|OFF]]
    [SANITIZERS <name>...]
    [LTO [ON|OFF]]
    [POSITION_INDEPENDENT_CODE [ON|OFF]]
    [REPRODUCIBLE [ON|OFF]]
    [EDIT_AND_CONTINUE [ON|OFF]]
    [SCAN_FOR_MODULES [ON|OFF]]
    [COMPILER_CACHE <OFF|AUTO|REQUIRED>]
    [CACHE_BASE_DIR <dir>]
    [CODEGEN_CACHE <dir|OFF>]
    [INCLUDE_CHECKS [ON|OFF]]
    [STAGE_RUNTIME_DLLS [ON|OFF]]
    [IDE_FOLDERS [ON|OFF]]
    [COMPILE_COMMANDS [ON|OFF]]
    [TESTING [ON|OFF]]
    [TEST_FRAMEWORK <gtest|catch2|doctest|none>]
    [TEST_DISCOVERY <PRE_TEST|POST_BUILD>]
)
```

```cmake
project(Engine VERSION 1.2 LANGUAGES CXX)
find_package(Targets 0.16 CONFIG REQUIRED)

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
        "GTest CONFIG"
)
targets_import_all()
```

Every setting is optional. A switch stands alone, or takes `ON` or `OFF`, such as the value of an
`option()`.

| Layout | Default | |
| --- | --- | --- |
| `SOURCE_ROOT` | `Source` | Where [labels](#labels-and-directories) and IDE folders start, and `targets_import_all()`. |
| `BINARY_ROOT` | `Source` in the build directory | The build directories of imported directories. |
| `HEADER_DIR` | `Include` | Where `PUBLIC` files are, relative to each `CMakeLists.txt`. `.` keeps them beside the sources. |
| `DEPENDENCIES` | | Runs `find_package(<entry> REQUIRED)` for each entry. Quote one with arguments. |

| Compiling | Default | |
| --- | --- | --- |
| `CXX_STANDARD` | `CMAKE_CXX_STANDARD`, or else 23 | |
| `DEFINITIONS`, `COPTS`, `LINKOPTS` | | Private to each target, ahead of its own. |
| `WARNINGS` | `default` | See [warnings, sanitizers and LTO](#warnings-sanitizers-and-lto). |
| `WERROR`, `SANITIZERS`, `LTO` | off | The same. |
| `POSITION_INDEPENDENT_CODE` | that of CMake | |
| `REPRODUCIBLE` | off | See [reproducible builds](#reproducible-builds). |
| `EDIT_AND_CONTINUE` | on | [`/ZI` for Debug builds with MSVC](#msvc-compiler-flags). |
| `SCAN_FOR_MODULES` | off | See [C++ modules](#c-modules). |

| Building | Default | |
| --- | --- | --- |
| `COMPILER_CACHE` | off | Calls [`targets_enable_compiler_cache()`](#targets_enable_compiler_cache). `OFF` also removes a launcher that it left in the build directory. |
| `CACHE_BASE_DIR` | see there | Its `BASE_DIR`. |
| `CODEGEN_CACHE` | a folder of the user | Where [`genrule(CACHEABLE)`](GENERATED_FILES.md#sharing-results-between-checkouts) keeps results. |
| `INCLUDE_CHECKS` | on | See [declared build inputs](#declared-build-inputs). |
| `STAGE_RUNTIME_DLLS` | on | [DLLs beside each program](#shared-libraries-on-windows). |
| `IDE_FOLDERS` | on | Folders in Visual Studio and Xcode. |
| `COMPILE_COMMANDS` | off | `compile_commands.json`, unless `CMAKE_EXPORT_COMPILE_COMMANDS` is set. |

| Testing | Default | |
| --- | --- | --- |
| `TESTING` | off | Enables CTest, and tests unless `-DBUILD_TESTING=OFF` is given. `OFF` leaves out the tests of this project, and of those that it embeds, in any case. `TESTING ${PROJECT_IS_TOP_LEVEL}` does that where another project embeds this one (from CMake 3.21 on). |
| `TEST_FRAMEWORK` | `gtest` | |
| `TEST_DISCOVERY` | that of CMake | When the cases of Google Test are listed: `POST_BUILD` runs each program at the end of its build, `PRE_TEST` when `ctest` starts, one `ctest` at a time. Use `PRE_TEST` if you build for another system and have no `CROSSCOMPILING_EMULATOR`. |

All lists accept [platform keywords](#platform-conditional-entries).

The first of these that names a value decides:

1. The argument of the rule. `NO_WERROR`, `NO_LTO`, `NO_PIC`, `WARNINGS default` and
   `SANITIZERS OFF` undo a setting. `NO_DEFAULT_FLAGS` skips every compiler and linker option
   that a target did not ask for itself, but keeps the standard.
2. `TARGETS_<setting>` in the cache, for one build directory and every project in it:
   `cmake -DTARGETS_WERROR=ON -DTARGETS_SANITIZERS=address`, or `cacheVariables` of a preset. This
   works for the compiling settings and for `COMPILER_CACHE`, `CODEGEN_CACHE`, `HEADER_DIR`,
   `INCLUDE_CHECKS`, `STAGE_RUNTIME_DLLS` and `TEST_FRAMEWORK`. An empty value counts as none, and
   platform keywords have no meaning in there. `COMPILER_CACHE` needs a project that calls
   `targets_configure()`. The older names `TARGETS_MSVC_EDIT_AND_CONTINUE` and
   `TARGETS_TESTING_FRAMEWORK` still work.
3. `targets_configure()` of the enclosing `project()`. A project that you embed keeps its own
   settings and does not see yours. The call has to be in the `CMakeLists.txt` or in a macro, because
   its settings end with a function.
4. A variable `TARGETS_DEFAULT_<setting>`, for the settings of point 2 but `COMPILER_CACHE`. Then the
   default above.

### Labels and directories

A target can be referred to from any other directory by its label: the name of the project, the
directories below `SOURCE_ROOT`, and the name of the target.

| `CMakeLists.txt` in | declares | Label |
| --- | --- | --- |
| `Source/Audio` | `TARGET Mixer` | `Engine::Audio::Mixer` |
| `Source/Audio/Codecs` | `TARGET Ogg` | `Engine::Audio::Codecs::Ogg` |

A label under `DEPENDENCIES`, or among the files or targets of another rule, imports the directory
that it names, so nobody has to keep `add_subdirectory()` calls in order. Directories that import each
other in a circle are an error, even if no target depends on itself. Within one `CMakeLists.txt`, declare a target before you use it.

The name of the project is that of the enclosing `project()`, not of the top-level one. A project
keeps its labels when another one embeds it.

| Function | |
| --- | --- |
| `targets_import_all()` | Import every directory below `SOURCE_ROOT` that has a `CMakeLists.txt`, except for build directories. This is what most projects need. A directory with a `project()` adds those below it by itself. |
| `import_all(<dir>)` | The same for a directory in there. |
| `import_subdirectory(<dir>)` | Import one directory, relative to `SOURCE_ROOT`, unless that has happened. |
| `import_dependencies(<target> "<label>;...")` | Import what these labels name. The rules call it for you. |

`find_targets()` adds all directories below `DIRECTORY` that have a `CMakeLists.txt`, in no particular
order. With `NAME`, it adds only those that also have a file of that name:

```cmake
find_targets(
    [DIRECTORY <dir>]
    [NAME <file>]
)
```

```cmake
find_targets(DIRECTORY plugins NAME plugin.json)
```

`set_folder_for_targets()` sets the IDE folder of targets that no rule made:

```cmake
set_folder_for_targets(
    FOLDER <path>
    TARGETS <target>...
)
```

```cmake
set_folder_for_targets(
    FOLDER ThirdParty
    TARGETS
        zlib
        png
)
```

### `targets_enable_compiler_cache()`

Route C and C++ compiles through ccache or sccache. `targets_configure(COMPILER_CACHE AUTO)` calls
this for you. [Compiler cache](FEATURES.md#compiler-cache) is an introduction.

```cmake
targets_enable_compiler_cache(
    [PROGRAM <name-or-path>]
    [BASE_DIR <dir>]
    [REQUIRED]
)
```

```cmake
targets_enable_compiler_cache(PROGRAM ccache REQUIRED)
```

| Argument | |
| --- | --- |
| `PROGRAM` | Name or path of the program. Default: `ccache`, then `sccache`. |
| `BASE_DIR` | Directory below which ccache treats paths as relative. Default: the closest directory that holds both the source and the build directory. |
| `REQUIRED` | Fail when no program is found. Otherwise a warning says that the build is not cached. |

It fills `CMAKE_C_COMPILER_LAUNCHER` and `CMAKE_CXX_COMPILER_LAUNCHER`, which CMake copies to a
target when the target is created. So call it after `project()` and **before** the rules, in the
top-level `CMakeLists.txt`.

**Sharing between checkouts.** The launcher carries the settings, so a fresh checkout needs no
setup: `ccache base_dir=<dir> hash_dir=false`, or the same through `cmake -E env` for ccache before 4.8.
Two checkouts share entries when each has its build directory in the same place relative to its sources,
such as `build/` inside each. A debug build served from the cache can name the directory of the compile
that filled it. Your own configuration of the cache counts for everything else, such as its size or a
namespace.

With MSVC and clang-cl, the launcher also has `depend_mode=true` for ccache before 4.14.4. With MSVC, it
has `SCCACHE_DIRECT=false` for sccache. Without that, they give an old object after some edits of a header:
one with an indented `#include`, or, with ccache, one that is precompiled. With sccache, this has a price:
an edit that only moves lines, such as a new comment, can bring back an object with the old line numbers,
and a debugger then stops in the wrong line. ccache does not have this problem.

**When compiles are not cached**, a warning says so, and the variable `TARGETS_COMPILER_CACHE` is empty.
Otherwise it holds the path of the program. This happens when no program is found, and with Visual
Studio and Xcode, which ignore compiler launchers. Use Ninja there. It also happens with cl and ccache
before 4.14.4 if letters beyond ASCII are in the messages of cl, as in Japanese, or in the paths of the
build, as in `C:\Users\José`. sccache has to be version 0.11 or later, and 0.20 with cl and clang-cl,
because earlier ones can miss edits of headers.

Files of a target that uses [C++ modules](#c-modules) are never cached, because ccache does not notice a
change of the modules that they import. The same goes for targets with precompiled headers, with GCC and
sccache as well as with clang-cl and ccache. A message lists these targets.

`cmake -DTARGETS_COMPILER_CACHE=OFF` compiles without the cache in one build directory, whatever the
project asks for. `AUTO` and `REQUIRED` turn it on.

**When entries are not shared**, another message says why:

- The program is sccache. Its setting `SCCACHE_BASEDIRS` also takes the folder out of string literals, so
  a checkout would get objects with the paths of another one, such as that of its test data.
- `BASE_DIR` does not hold the source tree.
- ccache 4.12.2 up to 4.14 can give a checkout an object that was compiled from the headers of
  another, under MSVC. Each build directory then keeps its entries to itself.
- The paths of the build have letters beyond ASCII, with cl and ccache 4.14.4 or later.

Some things get in the way without a warning. ccache does not cache compiles with
`PRECOMPILE_HEADERS`, unless [its settings](https://ccache.dev/manual/latest.html#_precompiled_headers)
allow it. With clang-cl, it caches nothing of C++23, and checkouts do not share what is `REPRODUCIBLE`.
sccache caches nothing with `PRECOMPILE_HEADERS` under MSVC and clang-cl, and nothing `REPRODUCIBLE` under
clang-cl. And the files that CMake writes for `UNITY_BUILD` name the sources by their full paths, so
checkouts do not share them. From CMake 4.0 on, `PROPERTIES UNITY_BUILD_RELOCATABLE ON` changes that.
If only a folder elsewhere has letters beyond ASCII, such as an include directory of another package,
ccache can stop with `Illegal byte sequence` under cl. `chcp 65001` in the console prevents that.

**New headers.** A cache looks at the headers that a compile has read. It does not notice a new one that
`__has_include()` would find now, or that hides another one of the same name, and gives the object from
before. ccache [documents this](https://ccache.dev/manual/latest.html#_the_direct_mode). If your code relies
on such a header, also change a file that includes it, or turn off `direct_mode` in the settings of ccache.

**Existing launchers.** A launcher that you set yourself for C or C++ is left alone. One that an earlier
configure got from this function is brought up to date, for example after an upgrade moved ccache.

### `targets_test()`

A test that runs any command, such as a script, or a program with several command lines.

```cmake
targets_test(
    NAME <name>
    COMMAND <command> [<argument>...]
    [DEPENDENCIES <target-or-rule>...]
    [WORKING_DIRECTORY <dir>]
    [TIMEOUT <seconds>]
    [LABELS <label>...]
    [ENVIRONMENT <NAME=value>...]
    [EXPECTED_FAILURE]
    [SKIP_RETURN_CODE <code>]
    [RUN_SERIAL]
    [RESOURCE_LOCK <name>...]
    [FIXTURES_SETUP <name>...]
    [FIXTURES_REQUIRED <name>...]
    [FIXTURES_CLEANUP <name>...]
)
```

```cmake
targets_test(
    NAME player_rejects_unknown_options
    COMMAND Player --no-such-option
    EXPECTED_FAILURE
    TIMEOUT 10
    LABELS
        smoke
)
```

`DEPENDENCIES` are built before the test can run. `WORKING_DIRECTORY` is a new folder for each test by
default. `EXPECTED_FAILURE` turns the result around. The other arguments are the
[properties of a test](https://cmake.org/cmake/help/latest/manual/cmake-properties.7.html#properties-on-tests)
with that name.

### `targets_read_version()`

Take the version of a project from the manifest of vcpkg, so that it is in one place. `project()`
needs it before Targets is found. For that, keep a copy of `cmake/TargetsBootstrap.cmake` in your
repository.

```cmake
targets_read_version(
    MANIFEST <file>
    OUTPUT <variable>
)
```

```cmake
include(cmake/TargetsBootstrap.cmake)
targets_read_version(MANIFEST vcpkg.json OUTPUT version)
project(Engine VERSION ${version} LANGUAGES CXX)
```

## Topics

### PUBLIC and PRIVATE

A library says for each file, dependency and setting who gets it:

- `PUBLIC`: the library, and every target that links it.
- `PRIVATE`: the library alone.

The keyword counts for everything after it, up to the next one. An entry ahead of the first keyword is
an error.

Make a dependency `PUBLIC` if a `PUBLIC` header includes it, and `PRIVATE` otherwise. This keeps
changes local: nobody can come to rely on a `PRIVATE` one by accident.

Programs and tests take plain lists, and both keywords are errors there.

### Files of a target

`SOURCES` lists every file of a target. Targets does not search for files, so that a file never
joins a build unnoticed.

| Entry | is relative to | Include it as |
| --- | --- | --- |
| `PUBLIC audio/mixer.h` | `HEADER_DIR` (`Include`) | `#include "audio/mixer.h"`, in this target and in all that link it |
| `PRIVATE mixer.cpp detail/ring.h` | `SOURCE_DIR` (`.`) | `#include "detail/ring.h"`, in this target only |

- Headers are used where they are. Nothing is copied.
- The two directories are on the include path without `INCLUDES`.
- An entry can also be an absolute path, or the name of a [rule](GENERATED_FILES.md) that makes files.
- Put the code of templates that others use into a `PUBLIC` file, such as `mixer.inl`.

### Platform-conditional entries

Every list of files, folders, options, definitions, packages or targets accepts entries for some
platforms only:

```cmake
cpp_library(
    TARGET Files
    SOURCES
        PUBLIC
            files/files.h
        PRIVATE
            files.cpp
            WINDOWS
                files_win32.cpp
            LINUX
                files_posix.cpp
                inotify.cpp
            MACOS
                files_posix.cpp
                fsevents.mm
            DEFAULT
                files_stub.cpp
    DEPENDENCIES
        PRIVATE
            WINDOWS
                shlwapi
)
```

| Keyword | Platform |
| --- | --- |
| `WINDOWS`, `MACOS`, `ANDROID`, `EMSCRIPTEN` | This one. `MACOS` includes the other systems of Apple. |
| `LINUX` | Linux and other Unix systems |
| `DEFAULT` | Those that this list does not name |

- What stands ahead of the first keyword counts everywhere.
- A keyword counts up to the next one, or up to the next `PUBLIC` or `PRIVATE`.
- A list can turn out empty. A rule that runs `FOR_EACH` file of an empty list makes nothing.
- To use one of these words as a value, write `LITERAL` ahead of it: `DEFINITIONS PUBLIC LITERAL
  WINDOWS` defines a macro of that name.
- `PROPERTIES`, `LABELS` and the arguments of a program (`ARGS`, `ARGUMENTS`, `COMMAND`) can contain any
  words, so they are taken as they are. [`targets_filter_platforms()`](#rules-of-your-own) picks entries
  for them.

### Entries for some configurations

Whether a build is for `Debug` or `Release` is often known only after the configure step. So CMake has
[generator expressions](https://cmake.org/cmake/help/latest/manual/cmake-generator-expressions.7.html) for
that, which work in the lists of files, folders, options, definitions and targets:

```cmake
cpp_library(
    TARGET Tracing
    SOURCES
        PUBLIC
            tracing/tracing.h
        PRIVATE
            "$<IF:$<CONFIG:Debug>,tracing.cpp;buffer.cpp,tracing_stub.cpp>"
    DEPENDENCIES
        PRIVATE
            $<$<CONFIG:Debug>:fmt::fmt>
)
```

- Semicolons separate the entries of a condition. A relative name in one means the same file as without.
  Other expressions that make names of files, such as `$<LIST:...>`, need full paths.
- A condition can also be a part of a name, as in `settings$<$<CONFIG:Debug>:_debug>.json`.
- In a condition under `PRECOMPILE_HEADERS`, write headers of the system without brackets, as in
  `$<$<COMPILE_LANGUAGE:CXX>:vector>`.
- The name of a [rule that makes files](GENERATED_FILES.md) cannot be in a condition. Put the condition
  around the files under its `OUTPUTS`.
- A label in a condition does not import its directory. `import_subdirectory()` and `targets_import_all()`
  do that.
- `embed_binary(FILES)`, `FOR_EACH` and the lists of schemas have to know their files, so they take no
  generator expressions.

### Declared build inputs

The dependencies of a target have to be complete. Otherwise a build works by luck: because
another target happened to be built first, or because a directory was on the include path for another
reason. So Targets checks every `#include` of a file in the project:

- A target may include its own files, and the `PUBLIC` headers of its direct dependencies. The
  `PRIVATE` files of a dependency are off limits, and so are the headers of *its* dependencies,
  until the target lists them itself.
- Files from `target_sources()` and libraries from `target_link_libraries()` count as well. A
  directory under `INCLUDES` does not declare the files in it.
- A library that no rule made, from `add_library()` or a package, declares its headers with its
  include directories. A target may also get it from its dependencies, as in plain CMake. Headers
  outside the project are not checked, and neither are those of packages in the build tree, below a
  folder `_deps` or `vcpkg_installed`. But a file of the project that names one by its path, as in
  `#include "../shared/log.h"`, has to declare it.
- A header that is declared for another platform or configuration is accepted in the code for that one.
- The build directory can still have a header that a rule such as `flatbuffer_cpp_library()` has made from
  a schema that is gone since. To include that is an error, unless the rule has an `OUTPUT_DIR`, which it
  can share with others.
- A name stands for the file that the compiler finds first. So it is an error if an undeclared file
  hides a declared one, or if two dependencies declare the same name.

A violation is an error that names the file, the line, and the target to depend on. The check has
two parts. Before a target compiles, a scan reads its files and reports every include that breaks a
rule, also in inactive `#if` branches. Then a compiler launcher follows each compile of C, C++ and
Objective-C, which finds names that a macro puts together. This second part needs Ninja, or Makefiles
with GCC or Clang. **All other builds rely on the scan**: those of Visual Studio, Xcode and NMake, and
those with several configurations before CMake 3.25.

`cmake --build build --target targets_audit --config Release` checks all targets at once. Generate
missing files first.

Keep files with the name of a standard header out of the folders of your headers. On Windows and
macOS, a file `VERSION` beside them is what `#include <version>` finds, even in the standard library.

`targets_configure(INCLUDE_CHECKS OFF)` turns the check off, for example while a project moves to
Targets. `HEADER_DIR` and `SOURCE_DIR` are then open to every include. The check catches mistakes, and
is no sandbox for the tools of a build.

### Header-only libraries

A library with `PUBLIC` files and nothing to compile is still a static library, built from an empty
source file. So it behaves like any other, whatever its files are: it can have `PRIVATE`
dependencies, `DATA`, and so on.

With `INTERFACE`, nothing is built. Such a library has no `PRIVATE` part. Use it for a library that
is [installed](#installing--exporting-libraries), so that one package suits all architectures.

In both cases, consumers compile the headers with their own standard. If the headers need a newer
one, say so: `COMPILE_FEATURES PUBLIC cxx_std_20`.

The target property `TARGETS_HEADER_ONLY` tells whether a library has nothing to compile.

### Shared libraries on Windows

A DLL has to export its symbols. `EXPORT_HEADER` makes a header with a macro for that, which also
hides everything else on the other systems:

```cmake
cpp_library(
    TARGET Greeter
    SHARED
    EXPORT_HEADER
    SOURCES
        PUBLIC
            greeter/greeter.h
        PRIVATE
            greeter.cpp
)
```

```cpp
#include "greeter_export.h"
GREETER_EXPORT std::string greeting();
```

`WINDOWS_EXPORT_ALL_SYMBOLS` exports all functions without any macro. Global variables still need
one. It cannot read what MSVC compiles for `LTO`, so give such a library `NO_LTO`.

Each build copies the DLLs that a program needs beside it, so it starts without changes to `PATH`.
This needs CMake 3.21. `targets_configure(STAGE_RUNTIME_DLLS OFF)` turns it off. On other systems,
programs find their libraries where they were built.

### Warnings, sanitizers and LTO

By default, nothing of this is on, and compilers give the warnings that they always give. Use these
arguments for one target, or for all of a project with [`targets_configure()`](#project-settings).

| Argument | MSVC | GCC and Clang |
| --- | --- | --- |
| `WARNINGS strict` | `/W4` | `-Wall -Wextra -Wpedantic` |
| `WARNINGS default` | nothing | nothing |
| `WARNINGS off` | `/W0` | `-w` |
| `WERROR` | `/WX` | `-Werror` |
| `SANITIZERS address undefined` | `/fsanitize=address`, except for Debug | `-fsanitize=address,undefined`, also for the linker |
| `LTO` | `/GL` and `/LTCG` | `-flto` |

- MSVC has only the address sanitizer. It does not work with the runtime checks of Debug builds, so
  use RelWithDebInfo. Such a program needs a DLL of the compiler, so start it from a developer command
  prompt. Other sanitizers are left out with a warning.
- clang-cl gets the options of MSVC, but no sanitizers, because CMake does not link what they need. Those
  are left out with a warning.
- `COPTS` come after these options, so they can make an exception, such as `-Wno-unused-parameter`.
- The options are for C, C++ and Objective-C. Files for an assembler do not get them.
- With GCC and Clang, a library with `SANITIZERS` gives the option for the linker to everything that
  links it.
- `LTO` is left out with a warning if the compiler does not support it.
- What the schema rules and `embed_binary()` generate gets no warnings, because nobody can fix it. A
  library with files of a `genrule()` is like any other. Give it `WARNINGS default` if they need that.

### MSVC compiler flags

| Flag | When |
| --- | --- |
| `/utf-8` | Always. Sources and texts are UTF-8, as with other compilers. |
| `/ZI` | Debug on x86 and x64, for edit-and-continue. Not with `LTO`, `EDIT_AND_CONTINUE OFF` or a compiler launcher, and not with `PRECOMPILE_HEADERS_REUSE_FROM` unless `CMP0141` is `NEW`. |
| `/Z7` | With a compiler launcher, in place of `/Zi` and `/ZI`. |
| `/SAFESEH:NO` | 32-bit programs and DLLs. |

`/Zi` and `/ZI` write debug information to a `.pdb` file that all files of a target share, so ccache
cannot cache such a compile. `/Z7` puts the same information into each object file, and the linker
still makes a `.pdb` for programs and DLLs. If you set `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT`, with
CMake 3.25 and `CMP0141 NEW`, your choice counts.

`target_compile_options()` adds further flags after the call of a rule.

### C++ modules

CMake 3.28 looks for modules in every C++20 file, which costs time and which no cache can save.
Targets turns that off, because it has no argument for module interfaces. For a target that uses
modules, turn it on again:

```cmake
cpp_library(
    TARGET Widgets
    SOURCES
        PRIVATE
            widgets.cpp
)
target_sources(Widgets PUBLIC FILE_SET CXX_MODULES FILES widgets.ixx)
set_target_properties(Widgets PROPERTIES CXX_SCAN_FOR_MODULES ON)
```

`targets_configure(SCAN_FOR_MODULES)` does this for a project, and `CMAKE_CXX_SCAN_FOR_MODULES`
works as CMake documents it. A target with modules, and one that links a library with public modules,
compiles without the [compiler cache](#targets_enable_compiler_cache).

### Reproducible builds

With `targets_configure(REPRODUCIBLE)`, the same sources and the same compiler give the same
objects, libraries and programs: when you build again, when somebody else builds in another
folder, and with a [compiler cache](#targets_enable_compiler_cache) as well as without one, except after some
[new headers](#targets_enable_compiler_cache). This covers every configuration except Debug.

- MSVC compiles with `/experimental:deterministic` and `/pathmap`, puts debug information in the
  objects (`/Z7`), and archives and links with `/Brepro`, without incremental linking.
- GCC and Clang compile with `-ffile-prefix-map` and warn about `__DATE__` and `__TIME__`, as MSVC
  does. Archives carry no times or user ids, and build-tree run paths are relative.
- clang-cl compiles with the maps of Clang and links like MSVC.
- This applies to C, C++, Objective-C and assembler, but not to MASM and NASM.

`__FILE__` and debug information have short paths: `./src/a.cpp` for a file of the source tree, and
`generated/a.h` for one of the build tree. MSVC writes backslashes, and `__FILE__` of Clang is
`src/a.cpp`. A header outside both trees keeps its path, unless it is close enough for a relative one,
such as `../shared/a.h`.

**Debugging such a program.** Start the debugger at the top of the source tree, or tell it where that is.
In gdb, this is `set substitute-path . /path/to/checkout`, and in lldb
`settings set target.source-map . /path/to/checkout`. For files that the build made, gdb also needs
`directory /path/to/build`.

- On Windows, a program or DLL names its `.pdb` file without a folder, so a debugger looks for the file
  beside it. For a DLL that was copied beside a program, add the folder where the build makes the DLL to
  the symbol paths.
- On macOS, programs also name their objects relative to the build directory.
  `dsymutil --oso-prepend-path <build-dir> <program>` collects the debug information from there.

These files still depend on the folder, on the time or on the computer:

| With | |
| --- | --- |
| `LTO` | Objects and static libraries, and with Clang also programs. With GCC, the debug information of a program, if a compiler cache has objects of another checkout for it. |
| `SANITIZERS` | Everything, with GCC and Clang. |
| `PRECOMPILE_HEADERS` | The precompiled header, and with MSVC also objects, static libraries and import libraries. |
| `UNITY_BUILD`, before CMake 4.0 | Objects and static libraries with MSVC. Debug information with Clang. |
| MSVC | `.pdb` files. Objects and static libraries with debug information, between a build with a compiler cache and one without. With sccache also line numbers, after an edit that only moved lines. With the NMake generator everything, if the path of a folder has a space. |
| MASM and NASM | Objects and static libraries. With NASM on Linux and macOS, also programs. |
| A library that no rule made, such as one of `FetchContent` | The library. With debug information or `__FILE__`, also the programs that link it. |
| A `=` in the path of a folder | Everything |
| A shared library that is ready-made in the source tree | On Linux and macOS, the programs that link it, in the build directory. Installed ones are the same. |
| `DATA $<TARGET_FILE:Tool>`, if `Tool` links shared libraries of the build | On Linux and macOS, `Tool` in the build directory. Installed ones are the same. |
| macOS | Static libraries, which hold the ids of the user who made them. |

### Build output locations

Everything that a build makes is below the build directory, the one after `cmake -B`. An output path
outside of it is an error.

| Made by | Folder, relative to the build directory of the `CMakeLists.txt` |
| --- | --- |
| `cpp_library()`, `cpp_binary()` | Where CMake puts targets. The export header is in `<name>.export`. |
| `cpp_test()`, `targets_test()` | `_tests` |
| `genrule()` | The folders of its `OUTPUTS` |
| `embed_binary()` | `_embed_binary/<name>`, or `OUTPUT_DIR` |
| `flatbuffer_cpp_library()` | `_flatbuffer_cpp_library/<name>`. Binary schemas are in `flatbuffers` of the project, or in `BINARY_SCHEMAS_DIR`. |
| `protobuf_cpp_library()`, `grpc_cpp_library()` | `_protobuf_cpp_library/<name>` |
| `DATA`, `targets_resources()`, DLLs | Beside the program or library |
| Notes of the rules, private folders of running tools | `_targets`, there and at the top |

Some things are outside on purpose: the caches of ccache and of `genrule(CACHEABLE)`, installations,
and the [skill for coding agents](#targets_deploy_skills). The checks cannot stop a tool or a test
that writes somewhere else by itself.

## Packages

### Installing & exporting libraries

**`INSTALL`** makes a library part of a package that has the name of the project, so that another
project can use it:

```cmake
project(MyProject VERSION 1.2.0)

cpp_library(
    TARGET MyLib
    SOURCES
        PUBLIC
            mylib/mylib.h
        PRIVATE
            src/mylib.cpp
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
| `DATA` of what is installed | `bin` | `Runtime` |
| Static libraries and import libraries | `lib` | `Development` |
| `PUBLIC` headers, by the name that they are included by | `include` | `Development` |
| `MyProjectConfig.cmake`, its version file and the exported targets | `lib/cmake/MyProject` | `Development` |

- The folders are those of `GNUInstallDirs`, such as `CMAKE_INSTALL_BINDIR`, with their values at the
  rule. If the project sets `CMAKE_INSTALL_DEFAULT_COMPONENT_NAME`, it replaces both components of what
  `INSTALL` and `EXPORT` install.
- A program brings the shared libraries of the build that it links, and finds them wherever the folder is
  moved. So does one under `DATA`, as `$<TARGET_FILE:Tool>`. List a library that only a generator
  expression names under `BINARIES` of [`targets_package()`](#targets_package).
- A header can have several names, because one public include directory is inside another. The package
  has it by the longest one, such as `include/audio/mixer.h`, and the shorter ones work, too.
- The config finds the packages that provide the external libraries, so consumers do not have to. CMake
  warns if it cannot tell which package that is.
- If the project itself makes a `MyProjectConfig.cmake` or its version file in `PROJECT_BINARY_DIR`, the
  package has that one.
- **`EXPORT <set>`** implies `INSTALL` and names the export set. It is `<Project>Targets` by default.
  A project has one config for all of its sets. A program is only exported with `EXPORT`.
- A rule counts from its call on, like `install()` itself: an `install(CODE)` after it finds the file. What
  `target_*` commands and `targets_resources()` add to the target later is part of the package, too, and so
  are shared libraries that a later directory declares. Public headers are the exception. They have to be
  in `SOURCES`.
- A symbolic link is installed as the file that it leads to. Links inside of a folder stay links, and so do
  those of shared libraries, such as `libmixer.so`.
- An embedded project installs its package along with yours. `add_subdirectory(engine EXCLUDE_FROM_ALL)`
  leaves it out, except for the shared libraries that your programs need. If an installed library of yours
  links one of its libraries, whoever uses yours has to get that package from somewhere else.
- Two programs whose `DATA` has different files of the same name cannot share `bin`. Remove `INSTALL` from
  the rule of one of them, and give it a folder with `INTO` in `targets_package()`.

### Describing a package

A package is what `cmake --install` puts into a folder and what an archive holds: programs with their
data, and libraries for other projects. One call describes all of it.

```cmake
targets_package(
    NAME Engine
    LIBRARIES
        Engine::Core::Core
        Engine::Audio::Mixer
    BINARIES
        Engine::Player::Player
        INTO tools
            Engine::Packer::Packer
    FILES
        Engine::Shaders::Compiled
    DIRECTORIES
        Assets
    EXCLUDE
        "*.psd"
    LICENSE LICENSE
    README README.md
    ARCHIVES
        ZIP
)
```

```sh
cmake --build build --config Release
cmake --install build --config Release --prefix out   # a folder
cd build && cpack -C Release                          # Engine-<version>-<system>.zip
```

[Installing & exporting libraries](#installing--exporting-libraries) lists which files go where, and
how another project uses the libraries. [`examples/packaging`](https://github.com/alexames/targets/tree/main/examples/packaging) is a small
project to start from.

### `targets_package()`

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

| Argument | |
| --- | --- |
| `NAME` | The name for `find_package()`. It also replaces the first part of the labels: `MyProject::Audio::Mixer` in the package `Engine` is `Engine::Audio::Mixer`. Required. |
| `LIBRARIES` | Libraries for other projects to link, with their `PUBLIC` headers. What consumers need to link them has to be in this list or in another package. CMake stops if something is missing. The headers of an `add_library()` belong under `FILES`, and a library with a `FILE_SET`, such as C++ modules, needs an `install(TARGETS)` of its own. |
| `BINARIES` | Programs, with their `DATA` and the shared libraries of the build that they need. A shared library under `BINARIES` is a plugin: it comes without headers. Programs can also come from a package, such as `flatbuffers::flatc`. One of Emscripten brings the files that its compiler writes beside it. |
| `FILES`, `DIRECTORIES`, `PROGRAMS` | Anything else. `PROGRAMS` are files to run, such as shell scripts. The name of a [rule](GENERATED_FILES.md) stands for what it makes, which keeps its folders. A directory keeps its name. With a slash at the end, as in `Assets/`, only its contents are installed. A file that is called like an argument needs a path, as in `./LICENSE`. |
| `INTO` | The folder of the package for the entries after it. At first it is `bin` for `BINARIES` and `PROGRAMS`, and `share/<NAME>` for `FILES` and `DIRECTORIES`. |
| `EXCLUDE` | Files and folders to leave out of `DIRECTORIES`, such as `"*.psd"`. |
| `DEPENDENCIES` | Packages for the config to find first, each in quotes, such as `"fmt 10 CONFIG"`. The config finds the packages behind the exported libraries by itself, with the version and components that `targets_configure(DEPENDENCIES)` names. List one to ask for others, or when CMake cannot tell which package provides a target, which stops with a message. For what a plain `find_package()` has found, the names decide: `Boost::ut` counts as a part of Boost, unless you list `"ut CONFIG"`. A project around yours can have found the package first in that way. So if its targets have other names, such as `lua` from `unofficial-lua`, repeat the entry of `targets_configure()` here, once for each of them that your libraries link. Also list one with `COMPONENTS` that a function finds, because nothing outside of the function sees them. The same goes for one that only a Find module of your project finds: its name alone, such as `"Mpeg"`, says that your users have such a module, too. If your users have `fmt::fmt` from another package than your build, list that one, as in `"fmt CONFIG"`. If only your build needs a library, write `$<BUILD_INTERFACE:Some::library>` in the rule instead. |
| `VERSION` | Default: the version of the project. With `LIBRARIES`, it consists of numbers, as in `1.2.0`. |
| `COMPATIBILITY` | The requests that the version satisfies, as for CMake's `write_basic_package_version_file()`. Default: `SameMinorVersion` before 1.0, when a minor version may break its users, and `SameMajorVersion` from then on. |
| `LICENSE`, `README` | Go to `share/<NAME>`, and into the archives. |
| `ARCHIVES` | The [CPack generators](https://cmake.org/cmake/help/latest/manual/cpack-generators.7.html) that `cpack` uses, such as `ZIP`, `TGZ`, `DEB` or `NSIS`. One package of a build can have it. Without effect if another project embeds this one. `DEB` needs `CPACK_PACKAGE_CONTACT`, the person who maintains the package. |
| `RUNTIME_DEPENDENCIES AUTO` | Also install the shared libraries of other packages that the programs need, except for those of the system. On Windows, this includes the runtime library of Visual C++, which not every computer has. It needs CMake 3.21 and a build for the same system. `RUNTIME_SEARCH_DIRS` helps to find the files, and `RUNTIME_EXCLUDE_REGEXES` leaves some out by their name or path. The copies stay as they are. On Linux, one that needs another has to find it by its own run path, as those of vcpkg do. On macOS, a program goes on to use a library with an absolute install name, such as one of Homebrew, from its original place. Check that you may redistribute them. |
| `RUNTIME_COMPONENT`, `DEVELOPMENT_COMPONENT` | Other names for the components `Runtime` and `Development`. `cmake --install build --component Runtime` leaves out what only developers need. An archive holds everything of the build that has the components of its package, so give each package its own if they should not travel together. |
| `SYMBOLS_COMPONENT` | A component for the `.pdb` files of MSVC, which are left out otherwise. |

All lists accept [platform keywords](#platform-conditional-entries). On Linux and macOS, scripts stay
executable under `PROGRAMS` and `DIRECTORIES` and as `DATA`, but not under `FILES`.

Several calls with one `NAME` describe a package together, and so do rules with `INSTALL` or `EXPORT` in the
project of that name. For example, the libraries can have `INSTALL`, and a call adds data and archives, or
nothing but `DEPENDENCIES` or `COMPATIBILITY`.

Everything is an ordinary `install()` rule, so further ones can stand beside it. Give them one of the
components, because an archive holds only what has a component of its package.

### `targets_package_files()`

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

```cmake
targets_package_files(
    PACKAGE Engine
    FILES
        INTO share/Engine/presets
            loud.json
            quiet.json
)
```

| Argument | |
| --- | --- |
| `DESTINATION` | The folder for entries without `INTO`. The default is that of `targets_package()`. |
| `COMPONENT` | Default: the runtime component of the package. |

### `targets_distribution()`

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
    [CONTACT <name-and-address>]
    [DESCRIPTION <text>]
    [LICENSE <file>]
    [README <file>]
)
```

```cmake
targets_distribution(
    NAME EngineSuite
    PACKAGES
        Engine
        EngineTools
    GENERATORS
        ZIP
        DEB
    CONTACT "jane@example.com"
    LICENSE LICENSE
)
```

| Argument | |
| --- | --- |
| `PACKAGES` | The packages to include, with all of their components but the symbols. Another package whose components have the same names comes along. Default: everything that the build installs. Packages in one archive should share their components. Otherwise, older versions of CMake, such as 3.28, put a shared library that two of them need into the archive twice. |
| `COMPONENTS` | A choice of components instead. Some of them may be empty in this build, such as `Runtime` if a package has only static libraries. |
| `GENERATORS` | As `ARCHIVES` above. CMake stops if the tool for `NSIS`, `DEB` or `RPM` is missing. |
| `CONTACT` | The person who maintains the package, such as `"Jane Doe <jane@example.com>"`. `DEB` needs one. |

`CPACK_*` variables that are set before the call take precedence. Their values need no extra
backslashes, because the call turns `CPACK_VERBATIM_VARIABLES` on unless the project sets it. The call
includes CPack, so the project must not do that itself. An archive of `PACKAGES` or `COMPONENTS` has no
folder around its files. `set(CPACK_COMPONENT_INCLUDE_TOPLEVEL_DIRECTORY ON)` adds one, which does not
work for `DEB` and `RPM`.

## Inspection

These functions look at the targets of the enclosing project that exist at the point of the call. Call
them after the last rule.

```cmake
targets_get_targets(
    OUTPUT <variable>
    [TYPE <type>]
    [UNDER <dir>]
)
```

The names of all targets that rules made, or those of one type: `LIBRARY`, `EXECUTABLE`, `TEST`,
`CODEGEN` for a `genrule()`, or the word that [a rule of your own](CUSTOM_RULES.md) uses.

```cmake
targets_get_dependencies(
    TARGET <target>
    OUTPUT <variable>
    [VISIBILITY <PUBLIC|PRIVATE>]
    [TRANSITIVE]
)
```

The targets that this one links, by the names that they were created with. Generator expressions are
not evaluated.

```cmake
targets_get_imports(
    DIRECTORY <dir>
    OUTPUT <variable>
    [TRANSITIVE]
)
```

The directories whose targets this one names in [labels](#labels-and-directories), all relative to
`SOURCE_ROOT`. A project can use it to keep parts of itself apart:

```cmake
targets_import_all()
targets_get_imports(DIRECTORY Game OUTPUT imports TRANSITIVE)
if("Editor" IN_LIST imports)
  message(FATAL_ERROR "The game must not need the editor.")
endif()
```

```cmake
targets_get_file_owner(
    FILE <file>
    OUTPUT <variable>
)
```

The targets that have a file under `SOURCES`. The path is relative to the `CMakeLists.txt`.

```cmake
targets_inventory(
    OUTPUT <file>
)
```

Writes all targets with their files, dependencies and other properties as JSON.

```cmake
targets_validate(
    [NO_CYCLES]
    [NO_TEST_DEPENDENCIES]
    [NO_UNRESOLVED_DEPENDENCIES]
    [NO_ABSOLUTE_INSTALL_PATHS]
)
```

```cmake
targets_import_all()
targets_validate(NO_CYCLES NO_TEST_DEPENDENCIES NO_UNRESOLVED_DEPENDENCIES)
targets_get_targets(OUTPUT libraries TYPE LIBRARY)
targets_inventory(OUTPUT targets.json)
```

`targets_validate()` stops if something is wrong with the whole project:

| Argument | Stops if |
| --- | --- |
| `NO_CYCLES` | targets link each other in a circle, and not all of them are static libraries, for which CMake allows this. |
| `NO_TEST_DEPENDENCIES` | a library or program links a test |
| `NO_UNRESOLVED_DEPENDENCIES` | a label under `DEPENDENCIES` names no target |
| `NO_ABSOLUTE_INSTALL_PATHS` | an installed library refers to a folder or a file of this computer |

## Rules of your own

| Function | |
| --- | --- |
| `targets_filter_platforms(<variable> <entry>...)` | Pick the entries for this platform |
| `targets_split_visibility(<LIBRARY\|EXECUTABLE> <keyword> <entry>...)` | Split a list into `PUBLIC_<keyword>` and `PRIVATE_<keyword>` |
| `targets_identity(<target>)` | Give a target its label and its IDE folder |
| `targets_register(<target> <type>)` | Include it in the functions above |

[Writing your own rules](CUSTOM_RULES.md) builds a rule like `flatbuffer_cpp_library()` step by step, and shows
where these functions are useful.

## Maintenance

### `targets_deploy_skills()`

Copy the skill that teaches coding agents to use Targets into a checkout. See
[Coding agents](../README.md#coding-agents) for other ways to install it.

```cmake
targets_deploy_skills(
    [DESTINATION <folder>...]
)
```

The default is `.claude/skills` and `.agents/skills` in the source directory, where Claude Code and
most other agents look. Each configure brings the skill up to date with the version of Targets,
changes nothing if it is, and removes files that an earlier version put there. Only the top-level
project does this. In a read-only checkout, an outdated skill is a warning.

### Scripts

Two scripts keep `CMakeLists.txt` files up to date. They need Python 3.10. `targets_tools_dir(<variable>)`
tells where they are. They show what they would change, and change the files only with `--write`.

```sh
python "$tools/cmake_file_sync.py" --source-dir Source
python "$tools/cmake_regenerate.py" --source-dir Source --vcpkg-installed build/vcpkg_installed/x64-linux
```

- `cmake_file_sync.py` follows files and folders that you moved with `git mv` below the same directory,
  and takes out entries of `SOURCES` and `SCHEMAS` if a commit had their file and it is gone now. Other
  missing files stay listed, and it says why. Run it before you commit, because git tells it only about
  changes since the last commit. It does not add new files, because it cannot know which target they
  belong to.
- `cmake_regenerate.py` compares `DEPENDENCIES` with the `#include` lines. It adds a library if no other
  one offers a header that the target includes, moves libraries between `PUBLIC` and `PRIVATE`, and takes
  out labels whose library a commit had and that is gone now. Everything else is up to you: it lists
  headers that several targets or no target offers, libraries that only the files for some platforms need
  or that an `if()` can leave out, packages that a library of yours may hand on, and labels that nothing
  seems to declare. It also lists dependencies that no include needs. A library can be needed without an
  include, so only `--prune` takes these out, and then all of them.

`cmake_regenerate.py` knows the headers of packages with `--vcpkg-installed <folder of the triplet>`, and
those of other libraries with `--include-dir <folder>=<target>`. If it takes the wrong target of a package,
`--target-override <guess>=<target>` corrects that. It needs `--namespace <name>` only if the name of the
project is not written out in `project()`.

Both know the C++ rules and `flatbuffer_cpp_library()`. They leave alone what only CMake can read, calls in
a function of the project, and files that git ignores or has not checked out, such as those of a submodule.

## Requirements

- **CMake 3.20.** The generator for Visual Studio 2022 needs 3.21.
- **Python 3.8** for the build. On Windows, it does not have to be on `PATH`. Set `TARGETS_PYTHON` to use
  another one than CMake finds. A vcpkg port that should build on computers without Python gets one from
  `vcpkg_find_acquire_program(PYTHON3)`, for the option `-DTARGETS_PYTHON=${PYTHON3}`.
- **A C++ compiler**: MSVC, GCC, Clang or Apple Clang.
- For some rules: Google Test, Catch2 or doctest for `cpp_test()`, and FlatBuffers, Protobuf or gRPC
  for schemas.

These need a newer version of CMake:

| Feature | CMake | Below that |
| --- | --- | --- |
| DLLs beside programs | 3.21 | is left out |
| `RUNTIME_DEPENDENCIES AUTO` | 3.21 | is an error |
| `genrule(DEPFILE)` with Visual Studio and Xcode | 3.21 | has no effect, with a warning |
| Finding the package of an imported target that is not named after it, for an installed library that links it | 3.21 | name the package under `DEPENDENCIES` |
| Checking each compile with the Ninja Multi-Config generator, besides the scan | 3.25 | is left out |

A copy of Targets in your repository needs its folder `tools` next to `cmake`.

## Older names

These still work, but new code should not use them:

| Name | Now |
| --- | --- |
| `HEADERS <file>...` | `SOURCES PUBLIC <file>...`, or `SOURCES <file>...` for programs and tests |
| `SOURCES <file>...` without keywords in `cpp_library()` | `SOURCES PRIVATE <file>...` |
| `cpp_target(TYPE <LIBRARY\|EXECUTABLE> ...)` | `cpp_library()`, `cpp_binary()` |
| `targets_codegen()` | [`genrule()`](#genrule) |
| `targets_deploy_claude_skills()` | [`targets_deploy_skills()`](#targets_deploy_skills) |
| `TARGETS_SOURCE_DIR`, `TARGETS_BINARY_DIR` | `targets_configure(SOURCE_ROOT ... BINARY_ROOT ...)` |
| `TARGETS_DISABLE_CODEGEN_CACHE` | `targets_configure(CODEGEN_CACHE OFF)` |

The first two are reported once. `-DTARGETS_WARN_ALL_LEGACY_SOURCES=ON` reports each call.
[Migration](MIGRATION.md) describes what changed between versions.

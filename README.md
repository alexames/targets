# Targets

**Build rules for C++ in the style of Bazel, made of ordinary CMake.**

[![CI](https://github.com/alexames/targets/actions/workflows/ci.yml/badge.svg)](https://github.com/alexames/targets/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/tag/alexames/targets?label=release&sort=semver)](https://github.com/alexames/targets/tags)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Targets finds the dependencies that you forgot to declare. Say `mixer.cpp` includes `core/log.h`, but its
library `Mixer` lists only `Formats`, which happens to use `Core`. Plain CMake builds that, until somebody
changes `Formats`. Targets stops, and names the line and the missing dependency:

```
Source/Audio/mixer.cpp(3): error: Mixer includes core/log.h: Source/Core/Include/core/log.h
requires a direct PRIVATE dependency on Engine::Core::Core
```

One call says everything about a target:

```cmake
cpp_library(
    TARGET Mixer
    SOURCES
        PUBLIC
            audio/mixer.h
        PRIVATE
            mixer.cpp
    DEPENDENCIES
        PUBLIC
            Engine::Formats::Formats
        PRIVATE
            fmt::fmt
)
```

- **Declarative.** Libraries, programs, tests, generated files and packages are one call each, with
  named arguments.
- **Checked.** A misspelled argument is an error, and so is an `#include` from a library that the
  target does not depend on.
- **Contained.** The rules put their results into the build directory. A tool that generates files runs
  in a folder of its own, with copies of the inputs that its rule declares.
- **Cached.** Checkouts share compiled objects through ccache, and generated files through a cache of
  their own.
- **Still CMake.** Rules make ordinary targets. vcpkg, `find_package()`, IDEs and the `target_*()`
  commands work with them.

Targets is not at version 1.0 yet, so a new minor version can contain breaking changes. The
[changelog](CHANGELOG.md) and the [migration guide](docs/MIGRATION.md) describe them.

## When to use it

Targets is made for applications and repositories with many C++ libraries of their own, for code that is
generated during the build, and for teams that work in several checkouts. Something else fits better if

- the project has only a few targets. Plain CMake is enough for those.
- you publish a library that others build from source. They would need Targets and Python, too.
- most of the code is in C++20 modules. The checks follow `#include`, not `import`, and such compiles are
  [not cached](docs/API.md#targets_enable_compiler_cache).
- you need builds that are isolated from the computer. See
  [what the checks do not promise](#checked-inputs-caches-and-reproducible-builds).

The checks take time. In a test with 100 small libraries on Windows, configuring again took about 14 seconds
instead of 8, and a compile about 25 milliseconds longer.

## Install

Targets needs CMake 3.20, Python 3.8 and a C++ compiler. It consists of CMake modules, so there is
nothing to compile.

**With vcpkg.** Add the registry to `vcpkg-configuration.json`:

```json
{
  "registries": [
    {
      "kind": "git",
      "repository": "https://github.com/alexames/vcpkg-registry",
      "baseline": "127872afd2203e6eb45210426182215ec272a156",
      "packages": ["targets"]
    }
  ]
}
```

and the package to `vcpkg.json`, beside those that your project uses. The example below needs these:

```json
{
  "dependencies": ["targets", "fmt", "gtest"]
}
```

CMake finds them through
[vcpkg's toolchain file](https://learn.microsoft.com/vcpkg/users/buildsystems/cmake-integration):
`cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=<vcpkg>/scripts/buildsystems/vcpkg.cmake`.

The `baseline` decides which version you get. This one selects 0.16.1. For the newest, take the last
commit of the registry: `git ls-remote https://github.com/alexames/vcpkg-registry HEAD`.

**As a copy.** Put this repository into your project, for example as a submodule, and use these lines
instead of `find_package(Targets)`:

```cmake
add_subdirectory(third_party/targets)
include(Targets)
```

After `FetchContent_MakeAvailable(targets)`, write `include("${targets_SOURCE_DIR}/cmake/Targets.cmake")`.
This also works if another project in the build has fetched Targets before. If the build has several
copies of Targets, they have to be the same version.

## Set up a project

This is all of the CMake code for a small project, which has this layout:

```
CMakeLists.txt
LICENSE
Source/
    Audio/      a library and its test
    Formats/    a library made of generated code
    Player/     a program
```

The top-level file configures the project once:

```cmake
# CMakeLists.txt
cmake_minimum_required(VERSION 3.20)
project(Engine VERSION 1.2.0 LANGUAGES CXX)
find_package(Targets CONFIG REQUIRED)

targets_configure(
    CXX_STANDARD 20
    WARNINGS strict
    COMPILER_CACHE AUTO
    TESTING
    DEPENDENCIES
        "fmt CONFIG"
)
targets_import_all()
```

`targets_configure()` has the defaults for all targets of this project, and finds the packages that it
uses. Leave out what you do not need. The [reference](docs/API.md#project-settings) lists all settings.

`targets_import_all()` adds each directory below `Source` that has a `CMakeLists.txt`.

## Declare targets

A library says which of its files and dependencies are for others (`PUBLIC`), and which are its own
(`PRIVATE`). Public headers are in a folder `Include`, unless the project
[chooses another one](docs/API.md#files-of-a-target).

```cmake
# Source/Audio/CMakeLists.txt
cpp_library(
    TARGET Mixer
    SOURCES
        PUBLIC
            audio/mixer.h
        PRIVATE
            mixer.cpp
            detail/ring_buffer.h
            WINDOWS
                wasapi.cpp
            DEFAULT
                silence.cpp
    DEPENDENCIES
        PUBLIC
            Engine::Formats::Formats
        PRIVATE
            fmt::fmt
)

cpp_test(
    TARGET MixerTest
    SOURCES
        mixer_test.cpp
    DEPENDENCIES
        Mixer
    SIZE small
)
```

Nobody links a program, so its lists are plain:

```cmake
# Source/Player/CMakeLists.txt
cpp_binary(
    TARGET Player
    SOURCES
        main.cpp
        options.h
        options.cpp
    DEPENDENCIES
        Engine::Audio::Mixer
    DATA
        playlist.txt
)
```

- **Labels.** `Engine::Audio::Mixer` is the target `Mixer` in the directory `Source/Audio`. Naming it is
  enough: the directory is added when it is needed, in whatever order.
- **Includes.** There are no include directories to set. `#include "audio/mixer.h"` works in every
  target that depends on `Mixer`, and [is an error](docs/API.md#declared-build-inputs) in all others.
- **Platforms.** In a list, `WINDOWS`, `LINUX`, `MACOS` and so on
  [begin the entries for one platform](docs/API.md#platform-conditional-entries).
- **Tests** use Google Test, or the [`FRAMEWORK`](docs/API.md#cpp_test) `catch2`, `doctest` or `none`. With
  `none`, the exit code counts.
- **Data** is copied beside the program. An IDE starts it there, so that it finds the files.

## Generate files

`genrule()` runs a tool during the build. Its name then stands for the files that it makes:

```cmake
# Source/Formats/CMakeLists.txt
genrule(
    TARGET FormatFiles
    TOOL make_enum.py
    INPUTS
        audio.txt
    OUTPUTS
        formats/audio.h
        formats/audio.cpp
    ARGUMENTS
        <INPUT>
        <OUTPUTS>
)

cpp_library(
    TARGET Formats
    SOURCES
        PUBLIC
            FormatFiles
)
```

Whoever depends on `Formats` can include `formats/audio.h`. There is no include directory to add, and no
build order to take care of. The tool can also be a program of the project, or one from a package, and can
run once for each file of a list.

[Generating files](docs/GENERATED_FILES.md) is the guide to this. There are ready-made rules for
[FlatBuffers](docs/API.md#flatbuffer_cpp_library),
[Protobuf and gRPC](docs/API.md#protobuf_cpp_library--grpc_cpp_library), and for
[files inside of a program](docs/API.md#embed_binary). [Writing your own rules](docs/CUSTOM_RULES.md) shows how to
make one like these for another kind of file.

## Package

One call describes what to ship:

```cmake
# CMakeLists.txt
targets_package(
    NAME Engine
    BINARIES
        Engine::Player::Player
    LIBRARIES
        Engine::Audio::Mixer
        Engine::Formats::Formats
    LICENSE LICENSE
    ARCHIVES
        ZIP
)
```

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release

cmake --install build --config Release --prefix out    # out/bin/Player, out/lib, out/include, ...
cd build && cpack -C Release                           # Engine-1.2.0-<system>.zip
```

A program comes with its data and the shared libraries of the build that it needs.
`RUNTIME_DEPENDENCIES AUTO` adds those of other packages. Another project uses the libraries without
Targets, after `find_package(Engine 1.2 CONFIG REQUIRED)`, by the same names. The
[reference](docs/API.md#describing-a-package) has more: files and folders, plugins, components,
installers.

## Checked inputs, caches and reproducible builds

[What the rules do for you](docs/FEATURES.md) describes all of this in detail. In short:

**Checked includes.** The `#include` lines of your targets are checked against `SOURCES` and
`DEPENDENCIES`. A header that is only there by way of another library is an error, and the message names
the dependency to add.

**Separate folders for generators.** The tool of a `genrule()` runs in a folder that holds only its declared
inputs, and without the variables of your shell. So a forgotten input usually fails at once instead of on
another machine. `LOCAL` turns this off for a rule.

**One place for results.** The rules put their results
[below the build directory](docs/API.md#build-output-locations), and an output elsewhere is an error.

**What this does not promise.** These checks find mistakes, but they do not make a build hermetic:

- There is no sandbox of the operating system. A tool can still read and write any file by its full path,
  and use the network.
- Compilers, linkers and tests are not isolated. They see the whole computer and the variables of your shell.
  Targets warns about some that change compiles, such as `CL` and `CPATH`.
- The compiler, the SDK and the packages are those that CMake finds. Targets does not pin their versions.
- A `CMakeLists.txt` can read any file and run any program while CMake configures.

If you need such guarantees, run the whole build in a container or with Nix, with fixed versions of the tools.

**Compiler cache.** `COMPILER_CACHE AUTO` uses ccache, and sets it up so that checkouts share their
objects. In the project that these rules were built for, a second checkout got 486 of 486 objects from
the cache, and a full build took 1m30s instead of 4m13s. Without ccache it takes sccache, which keeps
checkouts apart. This needs Ninja or Makefiles, because Visual Studio and Xcode do not run compiler
launchers. A [warning](docs/API.md#targets_enable_compiler_cache) tells you when a build is not cached.

**Generated files** are cached in the same way with `genrule(CACHEABLE)`.

**Reproducible builds.** With [`REPRODUCIBLE`](docs/API.md#reproducible-builds), the same sources give the
same programs, byte for byte, in whatever folder you build them with the same compiler and packages. Debug
builds are not covered, and there are [other exceptions](docs/API.md#reproducible-builds), such as sanitizers.

## Coding agents

The skill [`targets-cmake`](skills/targets-cmake/SKILL.md) teaches coding agents to use these rules. It
follows the [Agent Skills](https://agentskills.io) format, which Claude Code, Codex, Gemini CLI, GitHub
Copilot, Cursor and others read. Install it in one of these ways:

- With the [GitHub CLI](https://cli.github.com/), for any agent:
  `gh skill install alexames/targets targets-cmake --agent <agent>`
- As a plugin of Claude Code: `claude plugin marketplace add alexames/targets`, then
  `claude plugin install targets@targets`
- With CMake: [`targets_deploy_skills()`](docs/API.md#targets_deploy_skills) in the `CMakeLists.txt` puts
  it into your repository, and keeps it in step with the version of Targets that you use.
- By hand: copy the folder `skills/targets-cmake` to `.claude/skills` or `.agents/skills`.

## Documentation

All of this is also a [website](https://alexames.github.io/targets/) with a search.

- [API reference](docs/API.md): every rule with its arguments, and the
  [requirements](docs/API.md#requirements)
- [What the rules do for you](docs/FEATURES.md): checked inputs, caches, defaults, and how to change them
- [Generating files](docs/GENERATED_FILES.md): `genrule()`, from a first script to shared results
- [Writing your own rules](docs/CUSTOM_RULES.md): a rule like the one for FlatBuffers, step by step
- [Migration](docs/MIGRATION.md): from plain CMake, from Bazel, and from older versions of Targets
- [Examples](https://github.com/alexames/targets/tree/main/examples): a small project for each feature

## Contributing

Issues and pull requests are welcome.
[CONTRIBUTING.md](https://github.com/alexames/targets/blob/main/CONTRIBUTING.md) describes how to build
and test.

Targets is available under the [MIT License](LICENSE).

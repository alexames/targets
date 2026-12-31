---
name: targets-cmake
description: Write, change and review CMakeLists.txt files that use the Targets library, recognizable by find_package(Targets), cpp_library(), cpp_binary(), cpp_test(), genrule(), targets_configure() or targets_package(). Use it to add, move or remove source files, to declare libraries, programs, tests, generated files, FlatBuffers or Protobuf schemas and packages, and to fix errors from CMake or from the include checks in such a project.
license: MIT
---

# CMake with Targets

Targets gives CMake build rules in the style of Bazel. One call with named arguments describes a
target completely. The rules make ordinary CMake targets.

This describes version 0.16. CMake prints the version that a project uses: `Targets: ... loaded (version
0.16.1)`. In 0.15, `genrule()` is called `targets_codegen()` and has fewer arguments.

| Task | Call | Details |
| --- | --- | --- |
| Library | `cpp_library()` | below |
| Program | `cpp_binary()` | below |
| Test | `cpp_test()` | below |
| Files that a tool makes, schemas, embedded files | `genrule()`, `flatbuffer_cpp_library()`, `protobuf_cpp_library()`, `grpc_cpp_library()`, `embed_binary()` | [generated-files.md](references/generated-files.md) |
| Settings of the project, external packages, compiler cache | `targets_configure()` | [configuration.md](references/configuration.md) |
| Installation, archives, use by other projects | `targets_package()` | [packaging.md](references/packaging.md) |
| An error | | [errors.md](references/errors.md) |

## Libraries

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
```

- **List every file, headers too.** There is no globbing. An `#include` of a file that no target
  declares is an error.
- **`SOURCES PUBLIC`** is what other targets include. These files are relative to `HEADER_DIR`, which is
  the folder `Include` beside the `CMakeLists.txt` unless `targets_configure()` or the rule says
  otherwise. Here it is `Source/Audio/Include/audio/mixer.h`, for `#include "audio/mixer.h"`.
- **`SOURCES PRIVATE`** is everything else, relative to `SOURCE_DIR`, by default the directory of the
  `CMakeLists.txt`.
- **`DEPENDENCIES PUBLIC`** is for libraries that a `PUBLIC` header includes. All others are `PRIVATE`.
  List what the files include directly. The headers of indirect dependencies are off limits.
- Do not add include directories for either of these folders. They are set.
- A library without `.cpp` files needs nothing special. It is a normal library.

Further arguments with `PUBLIC` and `PRIVATE`: `DEFINITIONS`, `INCLUDES`, `COPTS`, `LINKOPTS`,
`COMPILE_FEATURES`. Without them: `DATA`, `CXX_STANDARD`, `WARNINGS <off|default|strict>`, `WERROR`,
`SANITIZERS`, `LTO`, `PRECOMPILE_HEADERS`, `PROPERTIES`, `FOLDER`, and `SHARED` or `INTERFACE` for the kind
of library. A `SHARED` one needs `WINDOWS_EXPORT_ALL_SYMBOLS` or `EXPORT_HEADER` to work on Windows. For a
target `Greeter`, `EXPORT_HEADER` makes `greeter_export.h` with the macro `GREETER_EXPORT`, which goes in front
of each public class and function.

## Programs and tests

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

```cmake
# Source/Audio/CMakeLists.txt
cpp_test(
    TARGET MixerTest
    SOURCES
        mixer_test.cpp
    DEPENDENCIES
        Mixer
    DATA
        test_sounds
    SIZE small
    LABELS
        audio
)
```

- **Lists are plain.** `PUBLIC` and `PRIVATE` are errors here.
- All files are relative to the directory of the `CMakeLists.txt`.
- `DATA` are files and folders that the program reads when it runs. They are copied beside it.
- `cpp_test()` links Google Test with its `main()`, and registers each `TEST()` with CTest. `FRAMEWORK
  <catch2|doctest|none>` selects another one. `none` is for a program that returns 0 on success.
- `SIZE` (`small`, `medium`, `large`, `enormous`) limits the time. `ARGS` is the command line of a test.

## Labels

A target is called by its bare name in its own `CMakeLists.txt`, and by its label elsewhere:
`<project>::<directories>::<target>`. The directories start below `SOURCE_ROOT` of the project, by default
`Source`. The target `Mixer` in `Source/Audio` of `project(Engine)` is `Engine::Audio::Mixer`.

A label in a rule adds its directory by itself, so there are no `add_subdirectory()` calls to write or to
order. Within one file, declare a target before you use it. Two directories should not depend on each other.

## Platforms

`WINDOWS`, `LINUX`, `MACOS`, `ANDROID`, `EMSCRIPTEN` and `DEFAULT` (all that the list does not name) begin the
entries for one platform, inside of `PUBLIC` or `PRIVATE`. They work in every list of files, options,
definitions, packages and targets, but not in `PROPERTIES`, `LABELS` and the arguments of programs:

- Write what is for all platforms first.
- A keyword counts until the next one, or until the next `PUBLIC` or `PRIVATE`.
- Write `LITERAL WINDOWS` for a value of that name, such as a definition.

Use them instead of `if(WIN32)`. For an option of the project, fill a variable before the call, and
use it in the list: `DEPENDENCIES PRIVATE ${optional}`.

## Common changes

| Change | What to do |
| --- | --- |
| Add a `.cpp` or a header | Add it to `SOURCES` of its target. Then add what it includes to `DEPENDENCIES`. |
| Add a directory | Write its `CMakeLists.txt`. `targets_import_all()` or a label finds it. |
| Move a file | Change its entry. Moving it to another target can change `DEPENDENCIES` of both, and of those that include it. |
| Move a directory | Change the labels that name it everywhere. |
| Use a new package | Add it to `DEPENDENCIES` of `targets_configure()`, and its target to those that include it. |

## What to avoid

- `target_include_directories()` for headers of the project. Depend on the library that has them.
- `add_dependencies()` for generated files. List the rule under `SOURCES`, see
  [generated-files.md](references/generated-files.md).
- `INCLUDE_CHECKS OFF`, `target_link_libraries()` or a wider `PUBLIC` to silence an include error. Declare the
  dependency that is missing.
- Making a private header `PUBLIC` for one user. Look for the public interface first.
- Tools that write into the source directory. Everything that a build makes belongs in the build
  directory.
- Repeating settings that `targets_configure()` makes for the whole project.

The native commands are right for what the rules do not cover: `target_compile_options()` with
generator expressions, `set_target_properties()`, `add_custom_command(TARGET ... POST_BUILD)`. Write them after
the rule.

## Check the result

1. Read a `CMakeLists.txt` nearby first, and follow its style and folders.
2. Configure and build with the commands of the project. By default:

   ```sh
   cmake -S . -B build
   cmake --build build --config Release
   ctest --test-dir build -C Release --output-on-failure
   ```

3. `cmake --build build --target targets_audit --config Release` checks the includes of all targets at
   once, without compiling.
4. For a change of a package, install it to an empty folder and look at what is there.

In a review, also look for dependencies that are `PUBLIC` without need, for files that a program reads but
`DATA` does not have, and for inputs that a generator reads but its rule does not declare.

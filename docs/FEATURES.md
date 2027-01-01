# What the rules do for you

A call of a rule makes more than a target. This page describes what comes with it: the checks that keep a
build honest, the caches that make it fast, and the defaults. The [reference](API.md) has the exact
arguments.

- [At a glance](#at-a-glance)
- [Checked inputs](#checked-inputs)
- [Compiler cache](#compiler-cache)
- [Cache for generated files](#cache-for-generated-files)
- [Builds that do no more than necessary](#builds-that-do-no-more-than-necessary)
- [Reproducible builds](#reproducible-builds)
- [Defaults of a target](#defaults-of-a-target)
- [Data and shared libraries](#data-and-shared-libraries)
- [Tests](#tests)
- [Mistakes that stop the configure step](#mistakes-that-stop-the-configure-step)
- [Recommended settings](#recommended-settings)

## At a glance

| Feature | By default | Change it with |
| --- | --- | --- |
| [Check of every `#include`](#every-include-is-declared) | on | `targets_configure(INCLUDE_CHECKS OFF)` |
| [Private folder for each tool](#tools-see-only-their-inputs) | on | `LOCAL` in a `genrule()` |
| [All results in the build directory](#results-stay-in-the-build-directory) | on | cannot be turned off |
| [Compiler cache](#compiler-cache) | **off** | `targets_configure(COMPILER_CACHE AUTO)` |
| [Cache for generated files](#cache-for-generated-files) | **off** | `CACHEABLE` in a `genrule()` |
| [Reproducible builds](#reproducible-builds) | **off** | `targets_configure(REPRODUCIBLE)` |
| [DLLs beside programs](#data-and-shared-libraries) | on | `targets_configure(STAGE_RUNTIME_DLLS OFF)` |
| [Folders in an IDE](#defaults-of-a-target) | on | `targets_configure(IDE_FOLDERS OFF)` |
| [Tests](#tests) | **off** | `targets_configure(TESTING)` |
| [Warnings, sanitizers, LTO](API.md#warnings-sanitizers-and-lto) | **off** | `targets_configure(WARNINGS strict WERROR SANITIZERS address LTO)` |

Most of these can also be changed for one build directory, without an edit:
`cmake -DTARGETS_COMPILER_CACHE=OFF`. [Project settings](API.md#project-settings) says which, and what wins.

## Checked inputs

If a build declares all that it reads, it is likely to work on another computer, a cache can be trusted, and an
edit rebuilds everything that it affects.

CMake by itself does not check this. A program can include a header of a library that it does not link, as
long as the include directory comes from somewhere. A script can read a file that no `DEPENDS` mentions,
and the build does not notice when that file changes. Targets finds most mistakes of both kinds. That does not
make a build hermetic: see [what this does not cover](#what-this-does-not-cover).

### Every include is declared

A target may include its own files, and the `PUBLIC` headers of the targets under its `DEPENDENCIES`. The
rest is an error. Here a program lists `Mid`, and gets `core.h` only because `Mid` depends on `Core`:

```
Targets include violations:
src/Two/t.cpp(2): error: T includes one/core.h: src/One/one/core.h requires a direct dependency on Demo::One::Core
```

And here it includes a header that is under `PRIVATE`:

```
src/Two/t.cpp(4): error: T includes one/secret.h: private file src/One/one/secret.h belongs to Core
```

The check has two parts:

1. **A scan** reads the files of a target before it compiles, and looks each name up on the include path
   as the compiler does. It needs no compiler, works with every generator, and also sees the branches of
   an `#if` that are not active on this computer.
2. **A compiler launcher** runs around each compile and reads the list of headers that the compiler
   reports. It finds names that a macro puts together, which the scan cannot know. It needs Ninja, or
   Makefiles with GCC or Clang, and works together with ccache.

A header that has the name of a standard one, such as a file `version` beside your headers, gets a message
of its own, because it would otherwise replace the real one everywhere.

Targets from `add_library()` and `add_executable()` can have the scan, too, without a change to them:
[`targets_check_includes()`](API.md#targets_check_includes) adds them to `targets_audit`.

[Declared build inputs](API.md#declared-build-inputs) has the exact rules, such as what counts for
packages and for libraries that no rule made. `cmake --build build --target targets_audit` checks the
whole project at once, and lists dependencies that no include needs.

### Tools see only their inputs

A tool of a [`genrule()`](GENERATED_FILES.md) does not run in the source tree. For each run:

1. The build makes a private folder, and copies the declared inputs into it.
2. The paths in the arguments become relative ones that lead into this folder.
3. The tool runs in there, with an environment that holds little more than what the rule sets.
4. The declared outputs move to their place. A missing one is an error, and so is one that is not declared.
5. The folder is removed.

So a file that is missing under `INPUTS` is not there for the tool:

```
FileNotFoundError: [Errno 2] No such file or directory: '../../../src/src/One/other.txt'
genrule: 'G': error: python3 failed with exit status 1. It saw only the files that the rule declares.
```

What could make the result differ from one computer to the next is fixed, too:

| | In the private folder |
| --- | --- |
| Time of the inputs | 1980-01-02 for all |
| Time zone, locale | UTC, `C` |
| `PATH` | The folder of the tool, and those of the system |
| Variables of your shell | Not passed on, except for a few that Windows needs. `ENVIRONMENT` sets others. |
| Folder for temporary files | One inside of the private folder, removed with it |
| Python | A fixed hash seed, UTF-8, no packages of the user, no `__pycache__` |
| Git | Does not find the repository around the build directory |

The rules for [FlatBuffers](API.md#flatbuffer_cpp_library), [Protobuf and
gRPC](API.md#protobuf_cpp_library--grpc_cpp_library) and [embedded files](API.md#embed_binary) run their
tools in the same way. The one difference is that they pass on the variable in which your shell has the
folders of shared libraries, because `flatc` and `protoc` can need them.

`LOCAL` gives up all of this for one rule. It is for tools that only work in place.

### Variables of the shell

Some variables of the shell add options to every compile or link, and nothing in the project shows it.
Configuring warns if one of these is set:

| Compiler | Variables |
| --- | --- |
| MSVC, clang-cl | `CL`, `_CL_`, `LINK`, `_LINK_` |
| GCC, Clang | `CPATH`, `C_INCLUDE_PATH`, `CPLUS_INCLUDE_PATH`, `LIBRARY_PATH` |

Unset them, and put what the project needs into its rules. The build still gets the variables. The warning looks
at the shell that configures, so it does not notice one that is only set when you build. It says nothing about
`INCLUDE` and `LIB`, which every developer prompt of Visual Studio sets.

### Results stay in the build directory

A rule with an output path outside of the build directory is an error. Two consequences:

- The source tree stays clean, and several build directories can share it, also at the same time.
- Deleting the build directory deletes everything that the rules have made. Only the
  caches, installations and the skill for coding agents are elsewhere.

Nothing stops a tool or a test that writes somewhere else by itself.

[Build output locations](API.md#build-output-locations) lists the folders.

### Nothing is downloaded

No rule fetches anything. Test frameworks, schema compilers and libraries come from packages that you have
installed, for example with a vcpkg manifest that pins their versions.

### What this does not cover

These checks find mistakes. A hermetic build would need more:

- There is no sandbox of the operating system. A tool can read and write any file by its full path, use the
  network, or look at the clock.
- Only the tools of rules that generate files get a private folder. Compilers and linkers run as in any other
  build with CMake, with the variables of your shell. Some of these change the result. There is only
  [a warning](#variables-of-the-shell) about the usual ones.
- The configure step is not checked. A `CMakeLists.txt` can read any file and run any program.
- The compiler, the SDK and the packages are those that CMake finds on the computer. No rule pins their
  versions.
- Headers outside of the project are not checked, and neither are those of packages.
- Tests run as you. They get a folder of their own, but can write elsewhere.
- The libraries of the schema rules and of `embed_binary()` are not checked themselves, because nobody can
  fix generated code. What includes their headers is.

For stronger guarantees, run the whole build in an environment with fixed contents, such as a container or Nix.

## Compiler cache

A compiler cache keeps each object file together with a checksum of what it was made from. Another compile
of the same thing takes the object from there, whether after `git switch`, in a new build directory or in
a second checkout.

```cmake
targets_configure(COMPILER_CACHE AUTO)
```

| Value | |
| --- | --- |
| `OFF` | The default. |
| `AUTO` | Use ccache, or else sccache. If there is neither, a warning says so, and the build goes on without. |
| `REQUIRED` | The same, but without a cache the configure step stops. This suits a CI job. |

Install [ccache](https://ccache.dev) with the package manager of your system, for example
`winget install Ccache.Ccache`, `brew install ccache` or `apt install ccache`. **Use Ninja or Makefiles.** Visual Studio
and Xcode do not run compiler launchers, so with them there is a warning and no cache.

**What Targets sets up.** ccache by itself shares little between two checkouts, because their paths
differ. The launcher carries the settings that change this, so that nobody has to edit `ccache.conf`:

- `base_dir` makes the paths below the closest folder around the source and build directory relative.
- `hash_dir=false` leaves the folder of the build out of the checksum.
- With MSVC, `/Z7` replaces `/Zi` and `/ZI`. Those write debug information into one file for all objects,
  which no cache can store. The debugger works as before.
- Older versions of ccache and sccache have bugs that give wrong objects. Targets works around them, or
  refuses the version with a warning.

**Does it work?** The configure step prints the launcher. After a build, `ccache -s` shows the hits:

```sh
ccache -z                                                     # start to count
cmake -S . -B build -G Ninja && cmake --build build           # in a second checkout
ccache -s
```

Two checkouts share their objects if each has its build directory in the same place, such as `build`
inside each.

**With the check of the includes.** The launcher that checks the includes is around that of the cache, so
an object from the cache is checked as well.

**ccache or sccache?** Prefer ccache. With sccache, checkouts do not share their objects.

Some compiles are not cached, such as those with C++ modules, and by default those with
`PRECOMPILE_HEADERS`. The [reference](API.md#targets_enable_compiler_cache) lists all of these cases.

## Cache for generated files

A `genrule()` with `CACHEABLE` keeps its results in a folder of the user, and every checkout takes them
from there:

```cmake
genrule(
    TARGET Shaders
    CACHEABLE
    TOOL compile_shader.py
    FOR_EACH
        sky.hlsl
        water.hlsl
    INPUTS
        common.hlsli
    OUTPUTS
        <STEM>.bin
    ARGUMENTS
        <INPUT>
        <OUTPUT>
)
```

A result is found by the contents of the tool, of the libraries beside it and of all inputs, by the
arguments and by the variables under `ENVIRONMENT`. It does not depend on where the checkout is. That is
only safe because the tool runs in a private folder: what it did not declare, it did not find.

This is off unless you ask for it, because only you know whether the tool always gives the same result,
and because a quick script is as fast as the cache. Results that nobody has used for 30 days are removed.
[Sharing results between checkouts](GENERATED_FILES.md#sharing-results-between-checkouts) says where the
folder is, and how to choose another one.

## Builds that do no more than necessary

- A tool runs again after a change of the tool itself, an input, an argument or an environment variable of
  the rule.
- If its result is the same as before, the file keeps its time. With Ninja, nothing that uses it is built
  again. A new comment in a schema does not compile the project.
- The header of `embed_binary()` depends on names only, so an edit of an embedded file compiles one source.
- Changes of files under `DATA` are copied by the next build. Files that are no longer listed are removed.
- CMake 3.28 looks for C++ modules in every C++20 file. This is [off](API.md#c-modules), because it takes
  time.

## Reproducible builds

With `targets_configure(REPRODUCIBLE)`, the same sources and the same compiler give the same bytes, in
whatever folder you build. Then you can compare two programs with a checksum, for example to see whether a
change has any effect.

By default, compilers and linkers write the folder of the build and the time into their results. The
setting adds the options of each compiler that prevent this, such as `/Brepro` and `/pathmap`, or
`-ffile-prefix-map`. A debugger then has to be told where the sources are.

Debug builds are not covered, and neither are some combinations, such as `SANITIZERS`. [Reproducible
builds](API.md#reproducible-builds) in the reference has the list, and the settings for debuggers.

## Defaults of a target

Each target of a C++ rule gets these, and you can change all of them:

| | |
| --- | --- |
| Label | `Engine::Audio::Mixer`, from the project and the directory. Under `DEPENDENCIES`, it adds the directory if necessary. |
| C++ standard | 17, unless the project or `CMAKE_CXX_STANDARD` says otherwise. The compiler has to support it, and extensions such as `gnu++17` are off. |
| Encoding | `/utf-8` for MSVC, as with other compilers |
| Debugging with MSVC | `/ZI` for edit-and-continue in Debug builds |
| IDE | Targets are in folders like those on disk, files in groups. Tests are in `Tests`. |
| Include directories | `HEADER_DIR` and `SOURCE_DIR`, without `INCLUDES` |
| Libraries with headers only | Behave like any other, with `PRIVATE` dependencies and `DATA` |

They are ordinary targets of CMake, so `target_compile_options()` and all other commands work after the
call.

## Data and shared libraries

- **`DATA`** is copied beside the program, and an IDE starts it there. A program finds its files in the
  same way in the build directory, in a test and in a package.
- **DLLs** that a program needs are copied beside it on Windows, so it starts without changes to `PATH`.
- **Packages** made with [`targets_package()`](API.md#targets_package) include the data and the shared
  libraries of the build that a program needs.

## Tests

- Each `cpp_test()` has a folder of its own with its `DATA`. Tests do not see each other's files by
  accident, and can run at the same time.
- With Google Test, each `TEST()` is a test of CTest. A program without any fails, because it would
  otherwise pass without testing anything.
- `SIZE small` and the others set a timeout, with the values of Bazel. Without `SIZE` and `TIMEOUT`, that
  of CTest counts.
- `-DBUILD_TESTING=OFF` leaves out the tests, and then no test framework is needed.

## Mistakes that stop the configure step

- An unknown or misspelled argument, also in the middle of a list: `DEPENDENCY` is not taken for a source
  file.
- An entry ahead of `PUBLIC` or `PRIVATE` in a library.
- A library with nothing to compile that offers nothing to those who link it.
- A label whose directory does not declare the target.
- Two different files that would be copied to the same place.
- An output outside of the build directory, or two rules that make the same file.

[`targets_validate()`](API.md#inspection) looks for further problems in the whole project, such as cycles
and programs that depend on tests.

## Recommended settings

```cmake
targets_configure(
    CXX_STANDARD 20
    WARNINGS strict
    COMPILER_CACHE AUTO
    TESTING
)
```

On CI, add what would be in the way during everyday work:

```sh
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DTARGETS_COMPILER_CACHE=REQUIRED -DTARGETS_WERROR=ON -DTARGETS_REPRODUCIBLE=ON
cmake --build build
cmake --build build --target targets_audit
ctest --test-dir build --output-on-failure
```

For a job with sanitizers, use a build directory of its own and `-DTARGETS_SANITIZERS=address`.

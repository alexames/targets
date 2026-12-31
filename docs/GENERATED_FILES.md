# Generating files

`genrule()` runs a tool during the build to make files. It is to Targets what `genrule` is to
Bazel and Blaze: you declare the tool, what it reads and what it makes, and the rule works out
the rest.

<!-- guide.cmake -->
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

cpp_library(
  TARGET Names
  SOURCES
    PUBLIC
      Enums
      names.h
    PRIVATE
      names.cpp
)
```

This runs `make_enum.py` once for `color.txt` and once for `shape.txt`. `Names` compiles the
two generated `.cpp` files, and everything that links `Names` can include `color.h` and
`shape.h`. There is nothing else to wire up: no include directory, no `add_dependencies()`.

- The files go into the build directory, never into the source tree.
- The tool runs again when the tool itself, an input or an argument changes, and only then.
- The tool runs in a folder of its own that holds nothing but the declared inputs. If you forget
  one, the build fails on your machine and not on somebody else's.
- A result that is equal to the previous one keeps its time, so with Ninja nothing that uses it is
  rebuilt.

[`examples/generated_files`](https://github.com/alexames/targets/tree/main/examples/generated_files) is a small project to start from.

## Contents

- [Arguments](#arguments)
- [Where to use the files](#where-to-use-the-files)
- [Files whose names only the tool knows](#files-whose-names-only-the-tool-knows)
- [Tools that find their own inputs](#tools-that-find-their-own-inputs)
- [Sharing results between checkouts](#sharing-results-between-checkouts)
- [What the tool can see](#what-the-tool-can-see)
- [When it does not work](#when-it-does-not-work)
- [Ready-made rules](#ready-made-rules)
- [Your own rules](#your-own-rules)
- [Coming from Bazel or from add_custom_command](#coming-from-bazel-or-from-add_custom_command)

## Arguments

| Argument | Meaning |
| --- | --- |
| `TARGET <name>` | Name of the rule. Other rules use it to refer to the files. |
| `TOOL <tool> [<script>]` | What to run, see [below](#the-tool). |
| `INPUTS <file or rule>...` | What every run reads. |
| `FOR_EACH <file or rule>...` | Run the tool once for each of these files, instead of once in all. |
| `OUTPUTS <file>...` | The files that a run makes. |
| `OUTPUT_DIRECTORIES <folder>...` | Folders whose files [only the tool knows](#files-whose-names-only-the-tool-knows). |
| `BYPRODUCTS <file>...` | Further outputs, such as a listing, that the placeholders `<OUTPUT>` and `<OUTPUTS>` leave out. |
| `ARGUMENTS <argument>...` | The command line of the tool, with [placeholders](#placeholders). |
| `ENVIRONMENT <NAME=value>...` | Environment variables for the tool. |
| `WORKING_DIRECTORY <folder>` | Where the tool runs, relative to the build directory of the `CMakeLists.txt`, which is the default. |
| `CACHEABLE` | [Share the results](#sharing-results-between-checkouts) between checkouts. |
| `LOCAL` | Run the tool [in place](#tools-that-find-their-own-inputs) and with your environment. |
| `DEPFILE` | The tool writes down what it read. Needs `LOCAL`. |
| `ALL` | Make the files in every build, even if no target uses them. |

`TARGET`, `TOOL`, and one of `OUTPUTS` and `OUTPUT_DIRECTORIES` are required. In all lists but
`ARGUMENTS`, [platform keywords](API.md#platform-conditional-entries) begin the entries for one platform.

### The tool

| `TOOL` | Runs |
| --- | --- |
| `make_enum.py` | The script, with the Python that builds use (`TARGETS_PYTHON`). |
| `make_enum.cmake` | The script, with `cmake -P`. `-DNAME=value` among the `ARGUMENTS` sets a variable. The first of the others is `CMAKE_ARGV4`, or one number higher for each `-D`. |
| `Compiler` | A program that the project builds, such as a `cpp_binary()`. It is built first. |
| `flatbuffers::flatc` | A program that a package provides. |
| `node make_enum.js` | An interpreter and its script. |
| `sed` | A program of this computer, by name or by its full path. |

The script counts as an input. List the modules that it imports under `INPUTS`.

When you build for another system, a program of the project runs through its
`CROSSCOMPILING_EMULATOR`. Without one the call is an error. A program of a package has to be one for
your computer.

### Inputs

An entry of `INPUTS` or `FOR_EACH` is one of these:

- A file of the source directory, such as `color.txt`.
- A file that a rule above in the same `CMakeLists.txt` makes, such as `color.h`.
- The name of a rule, for all files that it makes. For a rule of another directory, write its
  label, such as `MyProject::Shaders::Compiled`. The directory is imported if needed, as it is
  for `DEPENDENCIES`.
- Under `INPUTS`, the target of a program or library that the tool uses.
- An absolute path.

Under `INPUTS`, files can be in a [condition](API.md#entries-for-some-configurations), but the name of a
rule cannot.

A folder is not an input, because the build could not tell when a file is added. Collect the
files with `file(GLOB_RECURSE <variable> CONFIGURE_DEPENDS ...)`.

### Outputs

Relative names are in the build directory that belongs to the `CMakeLists.txt`. A run has to make
all of its outputs and nothing else. With `FOR_EACH`, use placeholders to give the outputs of each
file their own names.

Every run of a `FOR_EACH` rule gets its own copies of all `INPUTS`. If hundreds of files need hundreds
of inputs, let one run of the tool process them all: list everything under `INPUTS`, and every result
under `OUTPUTS`.

Visual Studio and Ninja Multi-Config build all configurations in one folder. If a file is not the same
in each of them, put the configuration into its name, as in `OUTPUTS $<CONFIG>/shaders.bin`. Otherwise
the rule makes it again whenever you switch. An `#include` starts behind such a folder: with
`OUTPUTS $<CONFIG>/limits.h`, write `#include "limits.h"`.

A [condition](API.md#entries-for-some-configurations) says that only some configurations have a file:
`OUTPUTS $<$<CONFIG:Debug>:checks.cpp>`. In the others, a rule without outputs does nothing. `FOR_EACH`
needs the names of files, so it takes no rule with `$<...>` in its outputs. If Debug needs another version
of a file, use one rule with conditions under its `INPUTS` or `ARGUMENTS`, not two rules for one file.

### Placeholders

| Placeholder | Stands for | Where |
| --- | --- | --- |
| `<INPUT>` | The current file of `FOR_EACH`, or else the only file of `INPUTS` | `ARGUMENTS`, `ENVIRONMENT` |
| `<INPUTS>` | Each file of `INPUTS`. The argument is repeated for each | `ARGUMENTS` |
| `<OUTPUT>` | The only file of `OUTPUTS` | `ARGUMENTS`, `ENVIRONMENT` |
| `<OUTPUTS>` | Each file of `OUTPUTS`. The argument is repeated for each | `ARGUMENTS` |
| `<OUTPUT_DIRECTORY>` | The only folder of `OUTPUT_DIRECTORIES` | `ARGUMENTS`, `ENVIRONMENT` |
| `<NAME>` | Name of the current file, such as `color.txt` | `ARGUMENTS`, `ENVIRONMENT`, outputs |
| `<STEM>` | The name without its last extension, such as `color` | `ARGUMENTS`, `ENVIRONMENT`, outputs |
| `<DIRECTORY>` | Its folder, relative to the directory of the rule, or `.` | `ARGUMENTS`, `ENVIRONMENT`, outputs |
| `<DEPFILE>` | Where to write down what the tool read | `ARGUMENTS`, `ENVIRONMENT` |

`<INPUTS>` can be part of an argument: `--file=<INPUTS>` becomes `--file=a.txt --file=b.txt`.

`<NAME>`, `<STEM>` and `<DIRECTORY>` need `FOR_EACH`. To keep files of the same name apart, give
the outputs the folders of the inputs: `OUTPUTS <DIRECTORY>/<STEM>.h`.

To name one of several inputs, write its full path. The rule translates it for the tool:

<!-- guide.cmake -->
```cmake
genrule(
  TARGET Report
  TOOL render.py
  INPUTS
    data.json
    template.html
  OUTPUTS
    report.html
  ARGUMENTS
    --data "${CMAKE_CURRENT_SOURCE_DIR}/data.json"
    --template "${CMAKE_CURRENT_SOURCE_DIR}/template.html"
    <OUTPUT>
)
```

In quotes, an argument can have spaces and semicolons, and it can be empty. There is no shell, so
characters such as `*`, `|` and `$` have no special meaning.

Generator expressions work as well. An argument with one is split at semicolons and dropped if
it is empty, as with `COMMAND_EXPAND_LISTS`. An unknown word in capitals between angle brackets is
an error, because it is usually a misspelled placeholder. To pass one to the tool, write
`$<ANGLE-R>` for the closing bracket.

## Where to use the files

The name of a rule stands for all files that it makes.

| Place | Effect |
| --- | --- |
| `cpp_library(SOURCES PUBLIC Enums)` | Compiles the sources. The headers are part of the interface. |
| `cpp_library(SOURCES PRIVATE Enums)`, `cpp_binary(SOURCES Enums)`, `cpp_test(SOURCES Enums)` | Compiles the sources. The headers are for this target only. |
| `DATA Enums` in these rules, `targets_resources(FILES Enums)` | Copies the files beside the program, with their folders. |
| `genrule(INPUTS Enums)`, `genrule(FOR_EACH Enums)` | Processes them further. |
| `targets_test(DEPENDENCIES Enums)` | Makes them before the test runs. |

Declare the rule first. Headers are included by their path in `OUTPUTS`: with
`OUTPUTS enums/color.h`, write `#include "enums/color.h"`.

Under `SOURCES`, a source can also include a file of another kind, such as a table `tokens.def`. With
`PUBLIC`, a package has these files beside the headers. List one that no source includes, such as a log,
under `BYPRODUCTS` of the rule. The project has to use the languages of the files to compile: without `C`
under `LANGUAGES` of `project()`, a rule that makes `parser.c` is an error.

A rule does not belong under `DEPENDENCIES`, which lists libraries. When several targets need the
same generated code, put it in one library and depend on that, so it is compiled once.

## Files whose names only the tool knows

<!-- guide.cmake -->
```cmake
genrule(
  TARGET Pages
  TOOL split.py
  INPUTS
    book.md
  OUTPUT_DIRECTORIES
    pages
  ARGUMENTS
    <INPUT>
    <OUTPUT_DIRECTORY>
)
cpp_binary(
  TARGET Reader
  SOURCES
    reader.cpp
  DATA
    Pages
)
```

The folder belongs to the rule, and no other rule can write there. A file that the tool no longer makes
is removed. Files that something else has put there stay. Empty folders are not kept, and a link to a
folder is an error. If you delete a file or the folder by hand, it comes back when the rule runs the
next time: after an edit of an input, or after the target `clean`.

Such a rule can be used under `DATA` and `INPUTS`, but not under `SOURCES`: the build has to know the
names of source files before it runs any tool.

## Tools that find their own inputs

Some tools follow includes or imports. It is best to list all files that can be found, with a glob
if there are many: `INPUTS` may hold more than a run needs.

If the tool can write down what it read, in the format of a Makefile that compilers use too, you
do not need the list:

```cmake
genrule(
  TARGET Shader
  LOCAL
  DEPFILE
  TOOL glslc
  INPUTS
    main.vert
  OUTPUTS
    main.spv
  ARGUMENTS
    -MD
    -MF <DEPFILE>
    <INPUT>
    -o <OUTPUT>
)
```

`LOCAL` runs the tool in place. It can then read any file, and it gets the environment of the build,
so take care that it does not depend on something that the rule does not declare. Use `LOCAL`
without `DEPFILE` for a tool that needs a license server, an SDK that is found through variables, or
the like. With `OUTPUT_DIRECTORIES`, let nothing else write into the folder while the tool runs. The
rule could not tell those files from the results.

## Sharing results between checkouts

With `CACHEABLE`, a result is kept in a cache that all checkouts of a user share. A build that needs
a file that was made before, in any checkout or branch, copies it.

<!-- guide.cmake -->
```cmake
genrule(
  TARGET Shaders
  CACHEABLE
  TOOL compile.py
  FOR_EACH
    a.hlsl
    b.hlsl
  INPUTS
    common.hlsli
  OUTPUTS
    <STEM>.bin
  ARGUMENTS
    <INPUT>
    <OUTPUT>
)
```

This pays off for a tool that takes seconds. Starting a small script takes about as long as
looking up its result. Use it for tools whose result depends only on the rule:

- The cache compares the contents of the tool, its script, the inputs, and the libraries beside
  the tool, together with the arguments and `ENVIRONMENT`. Libraries that the project builds count
  too. List any other file that the tool loads under `INPUTS`.
- Paths of the checkout and the build directory do not matter, because the tool gets relative ones.
- Do not use it for a tool that asks a server, or puts the date or its working directory into the
  result. A compiler does the latter in debug information. The working directory is below the build
  directory.

| Cache of | is in |
| --- | --- |
| Windows | `%LOCALAPPDATA%/Targets/codegen` |
| macOS | `~/Library/Caches/Targets/codegen` |
| other systems | `$XDG_CACHE_HOME/targets/codegen` or `~/.cache/targets/codegen` |

`targets_configure(CODEGEN_CACHE <folder>)` chooses another folder for a project, and
`CODEGEN_CACHE OFF` turns the cache off. The environment variable `TARGETS_CODEGEN_CACHE_DIR`
chooses the folder for a computer, and `cmake -DTARGETS_CODEGEN_CACHE_DIR=<folder>` or
`-DTARGETS_CODEGEN_CACHE=OFF` decides for one build. Results that no build has used for 30 days
are removed. You can delete the folder at any time.

## What the tool can see

Unless it is `LOCAL`, the tool runs in a private folder below the build directory:

- It holds copies of the inputs, in the same layout as in the source and build directories.
  Paths in `ARGUMENTS` and `ENVIRONMENT` are translated to relative paths in there. A variable that names
  a folder around the project, such as `HOME`, stays as it is. Messages of the tool are translated back, so
  that your editor finds the file.
- All inputs have the same time, 1980-01-02. The locale is `C` and the time zone UTC.
- `PATH` holds the folder of the tool and those of the system. Variables of your shell are not
  passed on, `PATH` and `LD_LIBRARY_PATH` included. A Python script does not find packages from
  `pip install --user`.
- Afterwards the declared outputs move to their place. A missing or an unexpected file is an error.

This catches mistakes. It is no protection from a hostile tool, which can still use absolute
paths and the network. A tool that searches the parent folders, for a `node_modules` for example,
can find things there that the rule does not declare.

## When it does not work

| Message | What to do |
| --- | --- |
| The tool cannot find a file that exists | List it under `INPUTS`, and pass its full path or `<INPUT>`. A bare name such as `color.txt` is looked up in the build directory. |
| `the tool wrote files that the rule does not declare` | Add them to `OUTPUTS` or `BYPRODUCTS`, or use `OUTPUT_DIRECTORIES`. |
| `the tool did not make ...` | Check that the tool gets `<OUTPUT>`, and writes where it says. |
| `makes ..., and so does ...` | If two inputs have the same stem, add `<DIRECTORY>` or `<NAME>` to `OUTPUTS`. If two rules make the file, choose another name, or make it with one rule. |
| `no rule of that name so far` | Move the `genrule()` above the call that uses it, or write the label of a rule in another directory. |
| `is in the way of ...` | Something other than this rule made the file or folder that is where the result belongs. Delete it, or choose another name for the output. |
| `failed with exit status ...`, namely 127, 9009 or 0xc0000135 | The tool, or a shared library that it needs, is not in a folder that it [can see](#what-the-tool-can-see). Put them into one folder, set the variable under `ENVIRONMENT`, or use `LOCAL`. |
| The compiler does not find a generated header | List the rule under `SOURCES` of the library that offers the header, and depend on that library. |

Build with `cmake --build build --verbose` to see each command. The file that it names, below
`_targets/<rule>`, lists what the rule passes on.

## Ready-made rules

| Rule | Makes |
| --- | --- |
| [`flatbuffer_cpp_library()`](API.md#flatbuffer_cpp_library) | A library from FlatBuffers schemas |
| [`protobuf_cpp_library()`, `grpc_cpp_library()`](API.md#protobuf_cpp_library--grpc_cpp_library) | A library from `.proto` files |
| [`embed_binary()`](API.md#embed_binary) | A library that holds the contents of files |

They run their tools like a `genrule()`, and accept the names of rules among their files. Only the
folders in which your shell finds shared libraries are passed on, for a `protoc` or `flatc` that needs
them:

```cmake
genrule(
  TARGET ColorSchema
  TOOL make_schema.py
  INPUTS
    colors.txt
  OUTPUTS
    color.fbs
  ARGUMENTS
    <INPUT>
    <OUTPUT>
)
flatbuffer_cpp_library(
  TARGET ColorSchemas
  SCHEMAS
    ColorSchema
)
```

The result is a library like one from `cpp_library()`, with an alias and the settings of the
project. Only the warnings of the project do not apply, because nobody can fix generated code.

## Your own rules

Wrap the two calls in a function when a project generates the same kind of code in many places:

<!-- enum_library.cmake -->
```cmake
# enum_library(TARGET <name> ENUMS <file>...)
function(enum_library)
  cmake_parse_arguments(PARSE_ARGV 0 args "" "TARGET" "ENUMS")
  if(args_UNPARSED_ARGUMENTS OR NOT args_TARGET OR NOT args_ENUMS)
    message(FATAL_ERROR "enum_library(TARGET <name> ENUMS <file>...)")
  endif()
  genrule(
    TARGET ${args_TARGET}_files
    TOOL "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/make_enum.py"
    FOR_EACH
      ${args_ENUMS}
    OUTPUTS
      <DIRECTORY>/<STEM>.h
      <DIRECTORY>/<STEM>.cpp
    ARGUMENTS
      <INPUT>
      <OUTPUTS>
  )
  cpp_library(
    TARGET ${args_TARGET}
    SOURCES
      PUBLIC
        ${args_TARGET}_files
  )
endfunction()
```

The rules find files where the function is called, so name the script by its full path.

[Writing your own rules](CUSTOM_RULES.md) goes on from here: schemas that include those of other libraries, as
with FlatBuffers, and rules that do not come down to a `genrule()`.

## Coming from Bazel or from add_custom_command

| Bazel | Targets |
| --- | --- |
| `srcs` | `INPUTS` or `FOR_EACH` |
| `outs` | `OUTPUTS` |
| `tools` | `TOOL`, and `INPUTS` for further ones |
| `cmd` | `ARGUMENTS`. There is no shell. For pipes and loops, write a script. |
| `$<`, `$(SRCS)` | `<INPUT>`, `<INPUTS>` |
| `$@`, `$(OUTS)` | `<OUTPUT>`, `<OUTPUTS>` |
| `$(@D)`, `$(RULEDIR)` | `"${CMAKE_CURRENT_BINARY_DIR}"`. For a directory as output, `<OUTPUT_DIRECTORY>`. |
| `$(location x)` | The full path of the file, or `$<TARGET_FILE:x>` for a program |
| `local = True` | `LOCAL` |

| `add_custom_command()`, `add_custom_target()` | Targets |
| --- | --- |
| `COMMAND <tool> <argument>...` | `TOOL` and `ARGUMENTS` |
| `DEPENDS` | `INPUTS` |
| `OUTPUT`, `BYPRODUCTS`, `WORKING_DIRECTORY` | `OUTPUTS`, `BYPRODUCTS`, `WORKING_DIRECTORY` |
| `DEPFILE <file>` | `LOCAL DEPFILE`, and `<DEPFILE>` among the `ARGUMENTS` for the name of the file |
| `COMMENT`, `VERBATIM` | Always set |
| `COMMAND_EXPAND_LISTS` | Always on for arguments with generator expressions |
| `add_custom_target(x ALL)` | `ALL` |
| `add_dependencies(lib x)` and `target_include_directories()` | `SOURCES x` |

`add_custom_command(TARGET ... POST_BUILD)`, which works on a program that was just linked, has no
counterpart. Use the native command on the target.

`targets_codegen()` is the name of this rule up to version 0.15. It still works.
[Migration](MIGRATION.md) lists what to look out for.

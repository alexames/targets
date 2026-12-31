# Writing your own rules

A rule is a CMake function that describes a target in one call. This guide builds one that works like
[`flatbuffer_cpp_library()`](API.md#flatbuffer_cpp_library): it compiles schemas to C++, and a schema can
include those of another library.

| What you want | How |
| --- | --- |
| Run a tool in one place | No rule of your own. Call [`genrule()`](GENERATED_FILES.md). |
| Give several targets the same arguments | [A function around a C++ rule](#a-function-around-a-c-rule) |
| Make a library from files of another kind | [A rule that generates a library](#a-rule-that-generates-a-library) |
| Let these files refer to those of other libraries | [Dependencies between the libraries](#dependencies-between-the-libraries) |
| Create a kind of target that Targets does not know | [Rules that create other targets](#rules-that-create-other-targets) |

You need no private function of Targets for any of this. Those begin with `_targets_`, and can change in
every version.

## A function around a C++ rule

The shortest rule puts something ahead of the arguments that it gets, and hands them on:

```cmake
# A test that needs the simulator and may take a while
function(simulator_test)
  cpp_test(
    SIZE large
    LABELS
      simulator
    ${ARGN}
  )
endfunction()
```

`simulator_test(TARGET OrbitTest SOURCES orbit_test.cpp)` accepts what `cpp_test()` accepts. A `SIZE` in
the call replaces the one of the rule, and `LABELS` are added to those of the rule. If all targets of the
project should get something, use [`targets_configure()`](API.md#project-settings) instead.

## A rule that generates a library

The example is a small language for messages. The project has this layout:

```
CMakeLists.txt
cmake/
    message_compiler.py     the tool
    message_library.cmake   the rule
Source/
    World/                  a library with a message
    Game/                   one whose message uses that of World, and a test
```

### 1. The tool

A tool gets the names of its input and output on the command line. This one turns a file `player.msg` into
a header `player.h`:

```python
# cmake/message_compiler.py
"""usage: message_compiler.py <message> <header> <folder with messages>..."""
import pathlib
import sys

TYPES = {"int": "int", "text": "std::string"}

message, header, *folders = map(pathlib.Path, sys.argv[1:])
includes, fields = ["<string>"], []
for line in message.read_text(encoding="utf-8").splitlines():
    word, _, rest = line.partition(" ")
    if word == "import":
        if not any((folder / rest).is_file() for folder in folders):
            sys.exit(f"{message}: cannot find {rest}")
        includes.append(f'"{pathlib.PurePosixPath(rest).with_suffix(".h")}"')
    elif word and word != "#":  # That begins a comment.
        fields.append(f"  {TYPES.get(rest, rest)} {word}{{}};")

header.write_text("\n".join([
    "#pragma once",
    *(f"#include {name}" for name in includes),
    f"struct {message.stem.title()} {{", *fields, "};", ""]), encoding="utf-8")
```

What makes a good tool:

- It writes to the paths that it gets, and nowhere else.
- The same input gives the same output: no date, no user name, no full path, no random order. Then builds
  are [reproducible](FEATURES.md#reproducible-builds), and results can be cached.
- It returns something other than 0 after an error, and says which file is wrong.

It can be a CMake script, a program that the project builds, or one of a package just as well. See
[the tool](GENERATED_FILES.md#the-tool).

### 2. The rule

```cmake
# cmake/message_library.cmake
include_guard(GLOBAL)

# Make a library from messages: TARGET, MESSAGES and DEPENDENCIES
function(message_library)
  # Read the arguments. Stop before anything exists if they are wrong.
  cmake_parse_arguments(PARSE_ARGV 0 args "" "TARGET" "MESSAGES;DEPENDENCIES")
  if(NOT "${args_UNPARSED_ARGUMENTS}" STREQUAL "")
    message(FATAL_ERROR "message_library: unexpected arguments: ${args_UNPARSED_ARGUMENTS}")
  elseif(NOT args_TARGET OR NOT args_MESSAGES)
    message(FATAL_ERROR "message_library requires TARGET and MESSAGES")
  endif()
  targets_filter_platforms(messages ${args_MESSAGES})
  targets_filter_platforms(dependencies ${args_DEPENDENCIES})

  # What the tool may read: these messages, and those of the dependencies.
  set(files "")
  foreach(message IN LISTS messages)
    get_filename_component(file "${message}" ABSOLUTE)
    list(APPEND files "${file}")
  endforeach()
  set(folders "${CMAKE_CURRENT_SOURCE_DIR}")
  import_dependencies("${args_TARGET}" "${dependencies}")
  foreach(dependency IN LISTS dependencies)
    if(TARGET "${dependency}")
      get_property(more TARGET "${dependency}" PROPERTY MESSAGE_FILES)
      list(APPEND files ${more})
      get_property(more TARGET "${dependency}" PROPERTY MESSAGE_FOLDERS)
      list(APPEND folders ${more})
    endif()
  endforeach()
  list(REMOVE_DUPLICATES files)
  list(REMOVE_DUPLICATES folders)

  # Run the tool once for each message.
  genrule(
    TARGET ${args_TARGET}_files
    TOOL "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/message_compiler.py"
    FOR_EACH
      ${messages}
    INPUTS
      ${files}
    OUTPUTS
      <DIRECTORY>/<STEM>.h
    ARGUMENTS
      <INPUT>
      <OUTPUT>
      ${folders}
  )

  # Make a library of the results.
  cpp_library(
    TARGET ${args_TARGET}
    SOURCES
      PUBLIC
        ${args_TARGET}_files
    DEPENDENCIES
      PUBLIC
        ${dependencies}
    WARNINGS default
    NO_WERROR
  )

  # Tell the libraries that depend on this one what their tool may read.
  set_target_properties(${args_TARGET} PROPERTIES
    MESSAGE_FILES "${files}"
    MESSAGE_FOLDERS "${folders}"
  )
endfunction()
```

- **Relative names** belong to the `CMakeLists.txt` that calls the function, for you and for the rules that
  you call. Only the tool is beside the rule, so name it with `CMAKE_CURRENT_FUNCTION_LIST_DIR`.
- **`import_dependencies()`** makes sure that the targets behind [labels](API.md#labels-and-directories)
  exist. Rules call it for their own `DEPENDENCIES`. You only need it because this function reads
  properties of these targets before that.
- **The names of the outputs** follow those of the inputs, with
  [placeholders](GENERATED_FILES.md#placeholders). `<DIRECTORY>` keeps two files of the same name in
  different folders apart.
- **`WARNINGS default` and `NO_WERROR`** are there because nobody can fix a warning in generated code.
- **The library is an ordinary one.** It has a label and an IDE folder, gets the settings of the project,
  and can be in a [package](API.md#targets_package). To offer more arguments of `cpp_library()`, such as
  `INSTALL`, parse them and pass them on.

### 3. Using it

Load the rule once, after Targets:

```cmake
# CMakeLists.txt
cmake_minimum_required(VERSION 3.20)
project(Space LANGUAGES CXX)
find_package(Targets CONFIG REQUIRED)
include(cmake/message_library.cmake)

targets_configure(HEADER_DIR . CXX_STANDARD 17 TESTING TEST_FRAMEWORK none)
targets_import_all()
```

```cmake
# Source/World/CMakeLists.txt
message_library(
    TARGET WorldMessages
    MESSAGES
        world/position.msg
)
```

```
# Source/World/world/position.msg
x int
y int
```

A project that wants to share a rule with others can install these two files, or keep them in a repository
of their own. The rule works wherever its folder is.

### Dependencies between the libraries

A message of one library can import one of another. The call says so in the same way as for C++:

```cmake
# Source/Game/CMakeLists.txt
message_library(
    TARGET GameMessages
    MESSAGES
        game/player.msg
    DEPENDENCIES
        Space::World::WorldMessages
)

cpp_test(
    TARGET MessagesTest
    SOURCES
        messages_test.cpp
    DEPENDENCIES
        GameMessages
        Space::World::WorldMessages
)
```

```
# Source/Game/game/player.msg
import world/position.msg
name text
position Position
```

```cpp
// Source/Game/messages_test.cpp
#include "game/player.h"
#include "world/position.h"

int main() {
  Position start{3, 4};
  Player player{"Ada", start};
  return player.position.y == 4 ? 0 : 1;
}
```

The tool runs in a [private folder](GENERATED_FILES.md#what-the-tool-can-see) with nothing but its `INPUTS`.
So the rule has to pass on two things from library to library, and does that with properties of the
targets:

| Property | For |
| --- | --- |
| `MESSAGE_FILES` | `INPUTS`. The files of a library, together with those of its dependencies, because their messages can import others. |
| `MESSAGE_FOLDERS` | The search path of the tool. The rule translates full paths among the `ARGUMENTS`, so that they lead into the private folder. |

Without the entry under `DEPENDENCIES`, the tool does not find `world/position.msg`, and the build stops.
The same goes for the `#include` in the generated header: `DEPENDENCIES PUBLIC` allows it, and the
[check of the includes](API.md#declared-build-inputs) covers generated files as well.

An edit of `position.msg` runs the tool for `player.msg` again. If the header stays the same, it keeps its
time, and with Ninja nothing else is compiled again.

## Further steps

**Cache the results.** Add `CACHEABLE` to the `genrule()` if the tool takes seconds. The
[conditions](GENERATED_FILES.md#sharing-results-between-checkouts) are that the result depends on nothing
but the declared files and arguments.

**Let users pass flags.** Take a list such as `FLAGS`, and add `${args_FLAGS}` to the `ARGUMENTS`. The tool
runs again when a flag changes.

**Use a tool that the project builds.** Give its label to `TOOL`, such as `Space::Tools::MessageCompiler`.
It is built first, and all messages are compiled again after a change of it.

**Use a tool of a package.** Look for it in the rule, and stop with a message that says what to install:

```
if(NOT TARGET flatbuffers::flatc)
  message(FATAL_ERROR "message_library needs flatc. Call find_package(flatbuffers CONFIG REQUIRED) first.")
endif()
```

**Take the names of other rules.** `INPUTS` and `FOR_EACH` accept the name of a `genrule()` among the
files, but a name is no path. The function above makes a path of each entry, so it takes files only. If a
rule is to accept both, give it an argument of its own for the names of rules, and add them to `INPUTS` or
`FOR_EACH` as they are.

**Make data instead of code.** Leave out the `cpp_library()`, and name the `genrule()` like the target. Its
name can then stand under `DATA` of a program, or under `FILES` of a package.

**Make files whose names only the tool knows.** Use
[`OUTPUT_DIRECTORIES`](GENERATED_FILES.md#files-whose-names-only-the-tool-knows). They can be data, but not
sources.

**Run a tool that has to work in place**, with a license server for example. See
[`LOCAL`](GENERATED_FILES.md#tools-that-find-their-own-inputs).

## How the FlatBuffers rule does it

[`flatbuffer_cpp_library()`](https://github.com/alexames/targets/blob/main/cmake/codegen/flatbuffer_cpp_library.cmake)
has the same parts as `message_library()`:

| Part | In `flatbuffer_cpp_library()` |
| --- | --- |
| The tool | `flatbuffers::flatc` from the package, or the path in `FLATBUFFERS_FLATC_EXECUTABLE` |
| The inputs | `SCHEMAS`, and the schemas of the `DEPENDENCIES` |
| The search path | `-I` with the property `FLATBUFFERS_SCHEMA_DIR` of each dependency |
| The outputs | `<name>_generated.h` below `INCLUDE_PREFIX`, and a binary schema `<name>.bfbs` |
| The library | A static one, which links `flatbuffers::flatbuffers` and the `DEPENDENCIES` as `PUBLIC` |

The rest of its code is for special cases: schemas outside of `SCHEMA_ROOT_DIR`, names of rules among the
schemas, and paths that `flatc` would write differently than the compiler needs them. It uses private
functions of Targets, so take the example above as a start and not this file.

## Rules that create other targets

A rule can also create a native target of a kind that Targets does not know.
[`examples/custom_rule`](https://github.com/alexames/targets/blob/main/examples/custom_rule/CMakeLists.txt)
is a complete one, for a collection of scripts:

```cmake
function(script_bundle)
  cmake_parse_arguments(PARSE_ARGV 0 bundle "" "TARGET" "FILES;DEFINITIONS")
  if(bundle_UNPARSED_ARGUMENTS OR NOT bundle_TARGET OR NOT bundle_FILES)
    message(FATAL_ERROR "script_bundle requires TARGET and FILES")
  endif()
  targets_filter_platforms(files ${bundle_FILES})
  targets_split_visibility(LIBRARY DEFINITIONS ${bundle_DEFINITIONS})

  add_library("${bundle_TARGET}" INTERFACE)
  target_compile_definitions("${bundle_TARGET}" INTERFACE ${PUBLIC_DEFINITIONS})
  set_property(TARGET "${bundle_TARGET}" PROPERTY SCRIPT_FILES "${files}")

  targets_identity("${bundle_TARGET}")
  targets_register("${bundle_TARGET}" SCRIPT)
endfunction()
```

1. Parse with `cmake_parse_arguments(PARSE_ARGV ...)`. Stop on arguments that are left over, before
   you create anything.
2. `targets_filter_platforms(<result> <entry>...)` picks the entries for this platform from a list
   with [platform buckets](API.md#platform-conditional-entries).
3. `targets_split_visibility(LIBRARY <keyword> <entry>...)` splits a list with `PUBLIC` and `PRIVATE`
   into `PUBLIC_<keyword>` and `PRIVATE_<keyword>`, and picks the platform. With `EXECUTABLE` the
   list is plain, and all of it private.
4. Create the target, and apply the `target_*()` commands with these lists.
5. `targets_identity(<target>)` gives it its IDE folder and its alias, such as
   `MyProject::Scripts::Startup`. CMake has no aliases for a target of `add_custom_target()`, but
   Targets finds one that a `genrule()` made by its label.
6. `targets_register(<target> <kind>)` includes it in `targets_get_targets()` and
   `targets_inventory()`. The kind is a word of your choice, such as `SCRIPT`.

The targets of `genrule()` and the C++ rules have all of this already, so a rule that calls those does
not need steps 5 and 6.

## Checking a rule

- Build twice. The second build should do nothing.
- Change an input, then the tool, then a flag, and build after each. The tool should run each time.
- Take an input out of the list. The build should fail. If it does not, the tool finds the file in another
  way, such as by a full path.
- Build in a second folder, and compare the generated files. They should be the same.
- Misspell an argument. The configure step should stop, and name the rule.

[When it does not work](GENERATED_FILES.md#when-it-does-not-work) explains the messages of `genrule()`, and
`cmake --build build --verbose` shows each command.

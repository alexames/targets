# Generated files

## genrule()

`genrule()` runs a tool during the build. The name of the rule then stands for the files that it makes.

```cmake
# Source/Formats/CMakeLists.txt
genrule(
    TARGET FormatFiles
    TOOL make_enum.py
    FOR_EACH
        audio.txt
        container.txt
    OUTPUTS
        formats/<STEM>.h
        formats/<STEM>.cpp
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

This runs the script once for each list. The library compiles the sources, and whoever depends on it can
write `#include "formats/audio.h"`. Nothing else is necessary: no include directory, no
`add_dependencies()`, no `add_custom_command()`.

| Argument | |
| --- | --- |
| `TARGET` | Name of the rule |
| `TOOL` | A Python or CMake script, a program of the project (`cpp_binary()`) or of a package (`flatbuffers::flatc`), an interpreter with its script (`node make.js`), or a program on the computer |
| `INPUTS` | All that the tool reads: files, other rules, modules that a script imports. No folders. |
| `FOR_EACH` | Run the tool once for each of these files, instead of once in all |
| `OUTPUTS` | All files that it makes, relative to the build directory |
| `OUTPUT_DIRECTORIES` | Folders, if only the tool knows the names of the files. Such a rule can be used as `DATA` or `INPUTS`, not as `SOURCES`. |
| `BYPRODUCTS` | Other files that it makes, such as a log |
| `ARGUMENTS` | The command line |
| `ENVIRONMENT` | `NAME=value` for each variable that the tool needs |
| `CACHEABLE` | Share results between checkouts. For slow tools whose result depends only on the inputs. |
| `LOCAL` | Run in place and with the environment of the build. For tools that find inputs by themselves. `DEPFILE` lets them write down what they read. |
| `ALL` | Run in every build, even if nothing uses the files |

Placeholders:

- `<INPUT>`, `<OUTPUT>`: the current or only file
- `<INPUTS>`, `<OUTPUTS>`: all of them, as one argument each
- `<OUTPUT_DIRECTORY>`: the folder of `OUTPUT_DIRECTORIES`
- `<NAME>`, `<STEM>`, `<DIRECTORY>`: `color.txt`, `color` and the folder of the current file of `FOR_EACH`

To name one of several inputs, write its full path:
`--template "${CMAKE_CURRENT_SOURCE_DIR}/page.html"`.

If a file differs between configurations, put `$<CONFIG>` into its path. An `#include` leaves this folder
out: `OUTPUTS $<CONFIG>/limits.h` is `#include "limits.h"`. A file for some configurations has a condition:
`OUTPUTS $<$<CONFIG:Debug>:checks.cpp>`. The name of a rule cannot be in one.

The tool runs in a private folder that holds nothing but the declared inputs, so a file that is missing
in `INPUTS` is not found. Its arguments are paths in there, and it has to write to the paths that it
gets.

## Where the name of a rule can stand

| Place | Effect |
| --- | --- |
| `cpp_library(SOURCES PUBLIC <rule>)` | Compiles the sources. Other targets can include the headers. |
| `cpp_library(SOURCES PRIVATE <rule>)`, `cpp_binary(SOURCES <rule>)`, `cpp_test(SOURCES <rule>)` | Compiles the sources. The headers are for this target. |
| `DATA <rule>` | The files are copied beside the program. |
| `INPUTS`, `FOR_EACH` of another rule | They are processed further. |
| `FILES` of `targets_package()` | They are installed. |

Declare the rule before its use in the same file. From another directory, use its label, such as
`Engine::Formats::FormatFiles`. A rule never belongs under `DEPENDENCIES`. If several targets need generated
code, make one library of it, and let them depend on that.

## Schemas and embedded files

These rules make a library in one call. Their files can be names of rules, too.

```cmake
flatbuffer_cpp_library(
    TARGET GameSchemas
    SCHEMAS
        schemas/player.fbs
        schemas/world.fbs
    SCHEMA_ROOT_DIR schemas              # include "player.fbs" starts here
    DEPENDENCIES
        Engine::Core::CoreSchemas        # libraries whose schemas these include
)

protobuf_cpp_library(                    # grpc_cpp_library() adds the services
    TARGET AddressBookProtos
    PROTOS
        proto/addressbook.proto
    PROTO_ROOT_DIR proto                 # import "addressbook.proto" starts here
)

embed_binary(                            # #include "logo_png.h": assets::logo_png_data, logo_png_size
    TARGET Logo
    FILES
        logo.png
    NAMESPACE assets
)
```

They need `find_package(flatbuffers CONFIG)`, `find_package(Protobuf)` and `find_package(gRPC)`, which
`targets_configure(DEPENDENCIES ...)` can do.

## A rule of your own

If a project makes the same kind of code in several places, wrap the two calls:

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
      <STEM>.h
      <STEM>.cpp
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

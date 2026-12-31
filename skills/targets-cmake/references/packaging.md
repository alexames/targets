# Packages

One call describes what `cmake --install` puts into a folder, what `cpack` puts into an archive, and what
other projects get from `find_package()`:

```cmake
# CMakeLists.txt
targets_package(
    NAME Engine
    BINARIES
        Engine::Player::Player
    LIBRARIES
        Engine::Audio::Mixer
        Engine::Formats::Formats
    DIRECTORIES
        Assets
    EXCLUDE
        "*.psd"
    LICENSE LICENSE
    ARCHIVES
        ZIP
)
```

```sh
cmake --install build --config Release --prefix out
cd build && cpack -C Release
```

| Argument | |
| --- | --- |
| `NAME` | The name for `find_package()`, and the first part of the labels in there. Required. |
| `BINARIES` | Programs, to `bin`. They bring their `DATA` and the shared libraries of the build, and so does a program under `DATA`, as `$<TARGET_FILE:Tool>`. A shared library here is a plugin. |
| `LIBRARIES` | Libraries for others, with their `PUBLIC` headers. List those that they need, too. |
| `FILES`, `DIRECTORIES` | Other files, to `share/<NAME>`. A rule stands for what it makes. `Assets/` with a slash installs only the contents. |
| `PROGRAMS` | Scripts to run, to `bin` |
| `INTO <folder>` | Inside of these lists: another folder for the entries after it, as in `BINARIES Player INTO tools Packer` |
| `EXCLUDE` | Patterns to leave out of `DIRECTORIES` |
| `DEPENDENCIES` | Packages that the config has to find, as in `"fmt 10 CONFIG"`. It finds the ones behind the libraries by itself, as `targets_configure(DEPENDENCIES)` names them. |
| `VERSION`, `COMPATIBILITY` | Default: the version of the project, and `SameMajorVersion`, or `SameMinorVersion` before 1.0 |
| `LICENSE`, `README` | Files, to `share/<NAME>` |
| `ARCHIVES` | Generators of CPack: `ZIP`, `TGZ`, `DEB`, `RPM`, `NSIS` |
| `RUNTIME_DEPENDENCIES AUTO` | Also install the shared libraries of other packages that the programs need, and the runtime library of Visual C++ |

- Everything for running a program has the component `Runtime`, and headers, import libraries and the
  config `Development`: `cmake --install build --component Runtime`.
- `targets_package_files(PACKAGE Engine FILES readme.txt DESTINATION docs)` adds files from another
  `CMakeLists.txt`.
- `targets_distribution()` describes archives with several packages, or an installer with a vendor and a
  description. Call it last, in the top-level file.
- `INSTALL` in `cpp_library()` or `cpp_binary()` is the short form for a project with few libraries. It
  puts the target into a package that is named after the project. `targets_package()` with that `NAME` adds
  to it. A library with `INSTALL` cannot be in a package of another name.
- For anything else, add a native `install()` beside it, with a relative `DESTINATION` and one of the two
  components. Archives leave out what has none.

Another project does not need Targets to use the libraries. The first part of the label is the name of
the package:

```cmake
find_package(Engine 1.2 CONFIG REQUIRED)
target_link_libraries(app PRIVATE Engine::Audio::Mixer)
```

To check a package, install it to an empty folder and compare the list of files with what you expect. Then
build a small project against it with `-DCMAKE_PREFIX_PATH=<folder>`.

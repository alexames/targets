# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- [What the rules do for you](docs/FEATURES.md) explains the checks of inputs and their limits, the caches
  and the defaults.
- [Writing your own rules](docs/CUSTOM_RULES.md) builds a rule like `flatbuffer_cpp_library` step by step. The
  reference has an example for every rule.
- A [website](https://alexames.github.io/targets/) with the documentation.
- Configuring warns about variables of the shell that change compiles, such as `CL`, `LINK` or `CPATH`.
- `targets_get_imports()` tells which directories a directory imports.

### Changed

- **Breaking:** Directories that import each other in a circle are an error. Before, that depended on the order
  of their targets.

### Fixed

- With `TEST_DISCOVERY PRE_TEST`, two runs of `ctest` that start at the same time in one build directory no
  longer register tests twice.

## [0.16.1] - 2026-12-29

### Fixed

- Including a header that a schema rule no longer makes, because its schema is gone, is an error again. With
  0.16.0, the one from an earlier build was used (#184).
- The switches of `targets_configure`, and `-DTARGETS_<setting>`, also take the other words that CMake has
  for on and off, such as `Y` or `IGNORE`, and any positive whole number (#186).
- On Linux and macOS, `targets_package` keeps the permission to execute a tool that a program has as `DATA`
  and that comes from a package in the build directory, such as one of vcpkg (#187).

## [0.16.0] - 2026-12-29

### Added

- `genrule()` runs a tool to make files, as in Bazel: once, or once for each file of a list, with
  names of outputs that follow the inputs. The tool can be a Python or CMake script, a program of
  the project or an interpreter with its script. Rules can make folders whose files only the tool
  knows, and use dependency files. See [Generating files](docs/GENERATED_FILES.md) (#153).
- The name of a rule that makes files can stand among `SOURCES` and `DATA`, in
  `targets_resources`, and among the inputs of another rule. Labels such as
  `MyProject::Shaders::Compiled` import the directory (#154).
- `targets_configure` covers every project setting: `HEADER_DIR`, `DEFINITIONS`, `COPTS`,
  `LINKOPTS`, `DEPENDENCIES`, `EDIT_AND_CONTINUE`, `SCAN_FOR_MODULES`, `INCLUDE_CHECKS`,
  `TEST_FRAMEWORK` and `CACHE_BASE_DIR` are new. Switches take an optional `ON` or `OFF`, and
  `-DTARGETS_<setting>` overrides those for compiling, and some others, for one build tree (#158).
  `TESTING OFF` leaves out the tests of a project that another one embeds.
- `targets_configure(REPRODUCIBLE)` makes builds repeatable, also in another folder and with a compiler
  cache (#163).
- `flatbuffer_cpp_library`, `protobuf_cpp_library`, `grpc_cpp_library` and `embed_binary` accept
  the names of rules that make their files (#155).
- `flatbuffer_cpp_library(BINARY_SCHEMA_FLAGS)`, and the property `FLATBUFFERS_BINARY_SCHEMAS` with
  the paths of the binary schemas (#155).
- Platform keywords such as `WINDOWS` work in every list of files, options, definitions, packages and
  targets. `PRECOMPILE_HEADERS`, `SANITIZERS`, `SCHEMAS`, `PROTOS`, `FLAGS`, `targets_resources`,
  `embed_binary` and `set_folder_for_targets` did not know them.
- `targets_package` describes a whole package: `FILES`, `DIRECTORIES` and the files of rules,
  `INTO <folder>` for where they go, `EXCLUDE` for what to leave out, and `ARCHIVES` for `cpack`.
  `BINARIES` also takes plugins and programs of other packages. A call can add to the package that the
  rules with `INSTALL` make (#166).
- `targets_distribution(CONTACT)`, which `DEB` packages need.
- `DATA` and `targets_resources` take `$<TARGET_FILE:...>`, for plugins and for programs that another one
  starts. The shared libraries that these need come along, in the build and in packages.
- A skill for coding agents, [`targets-cmake`](skills/targets-cmake/SKILL.md), which covers rules,
  generated files, configuration, packages and errors. It is available as a plugin of Claude Code, with
  `gh skill install`, and through `targets_deploy_skills()`, which keeps it up to date in `.claude/skills`
  and `.agents/skills` (#174).
- A FlatBuffers example. CI runs the test suite with Ninja on Windows and with the oldest CMake and
  Python, and uses real schema compilers and Google Test (#171).
- `PRECOMPILE_HEADERS` of a library accepts `PUBLIC` and `PRIVATE`.
- The migration guide covers Bazel, and the reference has a complete signature for every function (#173).

### Changed

- **Breaking:** `cpp_binary` and `cpp_test` take plain lists. `PRIVATE` is now an error there, as
  `PUBLIC` already was, because nothing links an executable. Delete the keyword. Plain lists also
  work with 0.15.0 (#157).
- **Breaking:** rules use `CMAKE_CXX_STANDARD` when neither the rule nor `targets_configure` names
  a standard. They used to ignore it and compile as C++23. `CMAKE_CXX_EXTENSIONS` and
  `CMAKE_CXX_STANDARD_REQUIRED` count too (#159).
- **Breaking:** a package of a version before 1.0 only satisfies requests for the same minor version.
  `COMPATIBILITY` overrides this. Targets itself still satisfies requests for earlier 0.x versions
  (#169).
- `INSTALL` and `EXPORT` install the same files as `targets_package`. Programs bring their `DATA` and
  the shared libraries of the build, everything has the component `Runtime` or `Development`, and
  installed programs find their libraries (#167).
- `EXPORT_NAME` is all that follows the name of the package. The former names still work.
- Archives hold every component that `targets_package_files` adds to their packages.
- `targets_package_files` can come before `targets_package`. A package that nothing declares is an
  error, and so is a file that does not exist (#168).
- `targets_codegen` shares its implementation with `genrule()`. It leaves results alone that are
  equal to the previous ones, so Ninja does not rebuild what uses them, and messages of the tool
  name the real files.
- Results of `CACHEABLE` rules count for every configuration. Entries that no build has used for
  30 days are removed, and the shared libraries of a tool are part of the key.
  `targets_configure(CODEGEN_CACHE)` selects the folder or turns the cache off (#156).
- `NO_DEFAULT_FLAGS` no longer drops the standard of the project.
- A project that another one embeds leaves the parent's IDE folders and compiler cache alone.
- The debugger of Visual Studio starts a program in its own folder, where its `DATA` is. `WORKING_DIRECTORY`
  selects another one.
- A relative `WORKING_DIRECTORY` names a folder beside the `CMakeLists.txt`, if there is one of that name. It
  used to mean the build directory in any case.
- `cpp_test` warns when testing is not enabled at the end of a directory, since CTest would never run
  its tests.
- A list can be empty in every rule, such as `DEPENDENCIES ${optional}`. The C++ rules used to warn about
  this, and others stopped.
- Headers are included where they are instead of from copies in the build tree. Editing a
  header no longer runs CMake again, checkouts share compiler cache entries when the build
  tree is outside the source tree, and diagnostics, `__FILE__` and `compile_commands.json` name
  the real file (#146).
- The include checks take account of headers and dependencies declared for other platforms
  (#148), of libraries that plain CMake or a package provides inside the project (#149), and of what
  `target_link_libraries()` and `target_sources()` add. A changed target is checked again together
  with those that depend on it, not the whole project.
- The include checks look up names in the order of the compiler. They report an undeclared file that
  hides a declared header or one of the standard library, and name the file and line of an include.
- Compiles start faster. The include check reads a small policy per target and skips the virtual
  environment or Microsoft Store alias in front of `TARGETS_PYTHON`, and ccache 4.8 and later
  gets its settings without a second process (#151).
- `CCACHE_BASEDIR` defaults to the closest directory that holds both the source and the build
  tree, so checkouts with a build tree beside the sources share entries too.
- `targets_enable_compiler_cache()` leaves a launcher alone that the user or the project set, for C and
  C++ separately.
- `targets_configure()` warns when it is called in a function, where its settings have no effect, and
  when a rule comes before it.
- `LTO` asks once whether the toolchain supports it, and not again for each target and each configure.
- RelWithDebInfo builds under MSVC are cached. The debug format is replaced in the flags of a
  directory, so cl no longer warns about each file (D9025) (#162). With CMake 3.25 and `CMP0141 NEW`,
  the same goes for `/ZI`.
- Helper targets have the IDE folder `Targets` (#150).
- `DATA` and `targets_resources` copy only what changed. A build without a change took 2.9s for a
  folder of 400 files and now takes 0.1s, or nothing for single files. A copy that a test changed
  is restored, and one that is no longer declared is removed (#164).
- The schema rules and `embed_binary` run their tools like `genrule()` and make their library like
  `cpp_library()`. `flatc` and `protoc` find only declared schemas, an edited schema does not run
  CMake again, and the libraries get the C++ standard, definitions and options of the project
  (#155).
- `targets_deploy_claude_skills()` writes the new skill and removes the two that it replaces. The
  installed copy is in `share/targets/skills`, and no longer in `share/targets/claude`.
- A dependency that is declared later in the same file, or not at all, has a message that says so.
- Two versions of Targets in one build are an error. They used to replace each other's functions.
- Mistakes that went unnoticed stop CMake: a file under `DATA` that does not exist, a word in a list that
  is almost the name of an argument, such as `DEPENDENCY`, a `SOURCE_ROOT` without a folder, unknown
  arguments of `find_targets()`, and a folder that this or `import_all()` cannot find. `CXX_STANDARD`,
  `WARNINGS` and `WERROR` of an `INTERFACE` library, which have no effect, give a warning.
- `targets_import_all()` leaves out build directories, directories that the project adds by itself, and what
  a project in a folder of its own has not added.
- `targets_package()` stops if it cannot tell from which package a target comes that an exported library
  needs. `DEPENDENCIES` names it. For `INSTALL`, this is a warning.
- `cmake_regenerate.py` lists the dependencies that no include needs instead of taking them out. `--prune`
  takes them out. `--namespace` is optional.
- `cpp_test` warns if two programs have a Google Test case of the same name, because CTest gives both the
  settings of one.
- `embed_binary` reads the files during the build instead of when CMake runs, so it notices edits.
  An edit recompiles one file and nothing that includes the header (#152).

### Fixed

- With CMake older than 3.29, `cpp_test` finds the cases of Google Test. It used to register none, and
  `ctest` failed with `<target>_NOT_BUILT` (#179).
- With CMake 3.31.0, `cpp_test` no longer registers most cases of a long Google Test program twice
  (#180).
- With Ninja on Windows, a program keeps up with its DLLs. After an edit that left the exports of
  a DLL alone, the program ran the old code, and so did rules whose tool it was (#178).
- On Windows, linking no longer fails now and then because two programs of one folder copy the same DLL
  beside them at the same time.
- `COMPILER_CACHE OFF` removes the launcher of an earlier configure, and `AUTO` and `REQUIRED`
  update it when ccache moves or a setting changes (#160).
- With MSVC and ccache 4.12.2 up to 4.14, which can mix up the headers of two checkouts, a build
  tree no longer shares its cache entries (#161).
- With MSVC and ccache before 4.14.4, builds no longer get old objects after an edit of a header that is
  precompiled or behind an indented `#include`.
- Builds with sccache no longer get old objects either: with MSVC after an edit of a header behind an
  indented `#include`, and with GCC after an edit of a precompiled header.
- sccache before 0.11, and before 0.20 with MSVC, is no longer used, because it can miss edits of headers.
  A warning says so.
- A build directory that uses sccache takes ccache once that is installed.
- With clang-cl and ccache, a build directory that is made again no longer stops because of a precompiled
  header from the cache.
- Targets that use C++ modules compile without the compiler cache, which used to give them objects for
  an older module.
- With MSVC and ccache, compiles in a folder such as `C:\Users\José` no longer stop with
  `Illegal byte sequence`.
- `WARNINGS`, `WERROR`, `SANITIZERS`, `LTO` and libraries that have only headers work in projects
  without C++.
- `COPTS` can make exceptions from `WARNINGS`, `WERROR` and `SANITIZERS`, such as
  `-Wno-unused-parameter`. The options used to come first, so Clang ignored that.
- With clang-cl, `WARNINGS strict` gives `/W4`. It used to turn on every warning that Clang has.
  `SANITIZERS` is left out with a warning, because such programs failed to link.
- `LTO` works in projects with `cmake_minimum_required()` before 3.9.
- `cmake -DTARGETS_...` wins over a variable of the project that has one of the names from before 0.16.
- Programs that link a static library with `SANITIZERS` get the option for the linker, too. They used to
  fail to link with GCC and Clang.
- `NO_WERROR` and `NO_LTO` win over `CMAKE_COMPILE_WARNING_AS_ERROR` and
  `CMAKE_INTERPROCEDURAL_OPTIMIZATION`.
- `SOVERSION` works without `VERSION`. It used to be ignored.
- A relative `NAMESPACE_ROOT` starts at the `CMakeLists.txt`. It used to have no effect.
- `SCAN_FOR_MODULES` works in projects whose `cmake_minimum_required()` names a version before 3.28.
- `/utf-8`, `/W4` and `/WX` are no longer passed to the assembler of MSVC, which does not know them. The
  options for warnings and sanitizers of GCC and Clang do not reach assembler files either.
- With Visual Studio and Ninja Multi-Config, `ctest -C <configuration>` runs the test cases of that
  configuration. It used to take the list of the one that was built last.
- `cpp_test(ARGS)` and `targets_test(COMMAND)` take arguments with semicolons, empty ones, and words such as
  `COMMAND`. For Google Test, the first two need CMake 3.31. A list in quotes, as in `ARGS "${arguments}"`,
  is therefore one argument. Leave out the quotes to pass each entry by itself. For flags of Google Test,
  a message says so.
- `INCLUDES`, `PRECOMPILE_HEADERS` and `DEPENDENCIES` take generator expressions with several entries, such
  as `"$<$<CONFIG:Debug>:Core;Tracing>"`.
- Builds with Make and Visual Studio no longer copy the `DATA` of a target twice at the same time.
- Cache variables with common names, such as `name`, no longer get into the results of the rules.
- A library whose only `PRIVATE` files are not for the compiler, such as a `.natvis` file, configures.
- Libraries with nothing to compile build in deep folders on Windows. The path of their object used to
  repeat the one where Targets is installed, which could make it too long.
- `SOURCES` accepts `$<TARGET_OBJECTS:...>`. All lists of files and folders take conditions around relative
  paths and around several entries, such as `"$<IF:$<CONFIG:Debug>,trace.cpp;buffer.cpp,stub.cpp>"`.
- `PRECOMPILE_HEADERS_REUSE_FROM` works in Debug builds with MSVC. The rules used to fail there.
- Builds keep working after an update has replaced the Python interpreter, for example with Homebrew.
- On Windows, Python no longer has to be on `PATH`. vcpkg builds ports with a `PATH` of its own, so it did not
  find a Python that is installed for one user only.
- `PROPERTIES` takes values that are empty or lists, such as `PROPERTIES PREFIX ""`. They used to be an
  error or to end up as another property.
- Precompiled headers no longer fail the include check on Windows with Ninja (#147), and neither do the
  files of `AUTOMOC`.
- The include check understands raw strings, quote characters and continued lines.
- A header that only some configurations have, such as `$<$<CONFIG:Debug>:trace.h>`, can be included in the
  code for these. The include check used to stop the builds of the others.
- The include check no longer prints GCC's advice about include guards (#150).
- MSVC builds under a path with non-ASCII characters no longer fail the include check.
- The include check accepts a file by another case where the file system does, also on Windows drives
  in WSL.
- Users of a package can include a public header by each name that `HEADER_DIR` and `INCLUDES PUBLIC`
  give it. The package has it by the longest one, so two libraries can each have a `types.h` in a folder of
  their own. A header that no public directory holds is an error. It used to be left out silently.
- `targets_package` includes shared libraries that its targets get after the call, or that a later directory
  declares. The programs used to lack them, without a message.
- The config of a package finds the external packages that its libraries need. Without them,
  `find_package` failed in projects that did not find them first (#165). This includes the package behind a
  shared library that only another shared library uses, because the linker on Linux asks for it.
- `targets_package(RUNTIME_DEPENDENCIES AUTO)` no longer ships `kernel32.dll` and other DLLs of
  Windows, and takes the runtime library of Visual C++ from the folder that Visual Studio has for it. It no
  longer stops if several programs use the same DLL of another package.
- `targets_package(DEPENDENCIES)` takes ranges of versions, such as `"fmt 10...<12 CONFIG"`, and
  `RUNTIME_SEARCH_DIRS` takes relative folders.
- Scripts in the `DIRECTORIES` of a package stay executable.
- A package holds all files of an Emscripten program. It used to lack the `.wasm` file.
- A library without public headers can be used from a package that has no `include` folder.
- `LICENSE LICENSE` and `README README` work. The usage text for vcpkg is valid again and comes with every
  port, and the test suite builds the complete examples of the documentation (#170).
- `targets_validate(NO_ABSOLUTE_INSTALL_PATHS)` reports library files, too, and `NO_UNRESOLVED_DEPENDENCIES`
  knows the libraries that another directory has found with `find_package()`.
- `add_subdirectory()` and FetchContent no longer add the examples, tests and installation of Targets
  to the project, and `include(Targets)` works afterwards (#172).
- `cmake_file_sync.py` follows `git mv` for entries without quotes, into subfolders, for names with letters
  such as é, in submodules, in large changes, and under `DATA` and `PRECOMPILE_HEADERS`. It used to remove
  them or to leave the old name. It takes out an entry only if git shows that its file is gone, not if the
  file was never there. It changes nothing if git does not work, because it would take renamed files for
  deleted ones.
- `cmake_regenerate.py` keeps dependencies that it cannot judge, such as targets of other rules, lists with
  platform keywords, and all of a target that it cannot read completely. It leaves calls alone that need no
  change, keeps comments and the order, and no longer breaks calls on one line. It does not guess the
  targets of a package any more, reports headers that several targets offer, and finds the labels of
  libraries with `NAMESPACE_ROOT` and in embedded projects. It takes out a label only if git shows that its
  library is gone, and only asks whether to add a library that some platforms or an `if()` leave out. Its
  `--include-dir <folder>` needs `=<target>` now. It used to take the name of the folder for the target.
- Both scripts know `targets_configure(HEADER_DIR ...)`, and leave alone what only CMake can tell, calls in
  a function of the project, files that git ignores or has not checked out, such as those of a submodule,
  and a `CMakeLists.txt` with conflict marks. They are also much faster.
- `targets_import_all()` and `find_targets()` find the directories of a project whose path contains
  brackets, such as `app [v2]`.
- Platform keywords such as `WINDOWS` work in every directory that loads Targets by itself, not only
  in the first one.
- `embed_binary` accepts empty files, reports two files that would get the same name, and gives its
  library an alias and an IDE folder (#152). A `NAMESPACE` such as `game::assets` compiles as C++14.
- Schemas can import others from `IMPORT_DIRS`. `protobuf_cpp_library` used to refuse all of them.
- A `flatbuffer_cpp_library` finds what the schemas of its dependencies include, also if those have a
  `SCHEMA_ROOT_DIR` of their own.
- Schemas with a long comment no longer crash CMake, and imports in single quotes are found.
- On Windows, a batch file as `TOOL` gets arguments with `&`, `|`, `<`, `>` and `^` as they are.
- `ENVIRONMENT` takes names such as `ProgramFiles(x86)`.
- `targets_test` takes names with spaces together with `DEPENDENCIES`.

## [0.15.0] - 2026-12-20

### Changed

- Keep rule outputs, generator scratch files and
  default skills deployment in the configured binary tree. Relative inventory
  and embedding paths now resolve under the current binary directory.
  Use an explicit
  absolute `DESTINATION` to deploy skills into the checkout.
- Share cacheable generator outputs across workspaces by default. On macOS the
  cache now uses the user Library/Caches directory.
- Prevent FlatBuffers schemas outside their source root from escaping the output
  directories. Run schema generators from the build tree.
  See [build output locations](docs/API.md#build-output-locations).

## [0.14.0] - 2026-12-18

### Added

- `targets_codegen(CACHEABLE)` shares outputs and byproducts across workspaces
  and coordinates simultaneous requests for the same files.
- `targets_audit` scans available C++ inputs across the build. The
  `targets_get_file_owner` query reports registered owners.

### Breaking changes

- C++ rules require declared project headers and direct dependencies with
  appropriate visibility. `INSTALL` now publishes declared headers instead of
  entire include trees. Schema rules validate imports.
- C++ checks and generic code generation require host Python 3. Generic
  generators run with staged inputs, explicit outputs and a limited environment.
- Tests get individual default working directories. Google Test must be
  provisioned locally. See the [upgrade checklist](docs/MIGRATION.md#upgrading-from-0130).

## [0.13.0] - 2026-12-17

### Added

- Optional project configuration, target inspection, custom rules and test frameworks.
- Explicit packages, install components, CPack distribution and relocatable SDKs.
- Optional Python maintenance tools and Claude Code skills.
- A legacy keyword switch for existing C++ rules with newly reserved literal values.

### Changed

- DATA staging refreshes assets on incremental builds.
- Multi-directory exports retain their build-tree aliases. Existing first-directory
  spellings remain available where unambiguous. Multiple sets share a package config.

### Fixed

- `cpp_library` preserves explicit zero values for `VERSION` and `SOVERSION` (#93).

## [0.12.0] - 2026-08-24

### Added

- A `cmake-floor` CI job configures and builds the examples with the exact CMake version the
  project declares as its minimum. Every other job installs the newest release, so nothing
  tested the floor; whatever the examples reach that needs more than it now fails a job
  ([#83]).
- `SOURCES` now accepts `PUBLIC` and `PRIVATE` groups, the grammar every other list argument
  already uses. `PUBLIC` entries are the target's interface and resolve against `HEADER_DIR`;
  `PRIVATE` entries are its implementation and resolve against `SOURCE_DIR`; platform
  sentinels nest inside a visibility group, as they do for `DEPENDENCIES`. This is the split
  `SOURCES` and `HEADERS` already were -- the two lists differed by base directory, and those
  base directories are the private and public roots -- now spelled so that it says so, which
  is what stops a private header being filed under `HEADERS` and resolved against the wrong
  root ([#66]).
- `TARGETS_WARN_ALL_LEGACY_SOURCES` reports every call still on the deprecated spelling
  instead of only the first of a configure, naming the `CMakeLists.txt` lines left to
  migrate ([#66]).

### Changed

- The comments and docstrings across the shipped CMake modules were audited against the
  project's comment standard. Every reference to a closed issue is gone, with the reason it
  pointed at written into the comment where the comment did not already carry it; the public
  rules now document their defaults, what they store, and every condition that fails a
  configure. `README.md` presents what the rules buy a reader rather than an inventory of
  what ships, and `docs/API.md` presents the current `SOURCES` grammar as the grammar rather
  than teaching a migration to it ([#83]).
- Targets no longer creates `INTERFACE` libraries. A library with public files and no private
  translation unit is given the shipped `dummy.cpp` placeholder and built as `STATIC` (or
  `SHARED` when asked), exactly as a library with no files at all already was. This keeps
  dependency propagation commutative: a consumer sees the same usage requirements from a
  library however it reached it, instead of the target's kind deciding what depending on it
  means ([#79]).

  Downstream, such a target changes kind. Consumers now link an archive containing one empty
  translation unit, which changes link order, `--as-needed` behavior, and what
  `$<TARGET_FILE:...>` and `install(TARGETS)` resolve to for those targets. An installed
  header-only library now ships a `.lib`/`.a` and exports an import location rather than usage
  requirements alone.

  Every argument now applies to a header-only library, because it now has the compile step and
  the built artifact they describe: the `PRIVATE` `INCLUDES`/`DEFINITIONS`/`DEPENDENCIES`,
  `COPTS`, `LINKOPTS`, `DATA`, `VERSION`/`SOVERSION`, `PRECOMPILE_HEADERS`, `UNITY_BUILD`,
  `EXPORT_HEADER`, `WINDOWS_EXPORT_ALL_SYMBOLS`, and the `WARNINGS`/`WERROR`/`SANITIZERS`/`LTO`
  hygiene knobs. The configure-time warning that used to name each of these as ignored is
  gone: nothing is ignored any more, so the warning could only fire on a case that no longer
  exists ([#13], [#79]).

  `CXX_STANDARD` is correspondingly a setting on the target rather than a requirement
  propagated to consumers. A header-only library no longer carries `cxx_std_<N>` as an
  `INTERFACE` compile feature, so a consumer that needs a particular standard to compile those
  headers must ask for it, as it already must for every other library's headers ([#79]).

  A translation unit listed under `SOURCES PUBLIC` is now compiled. Before, a library whose
  only source sat there resolved to INTERFACE and that source was never built; it is now
  handed to `add_library`, which is what `PUBLIC` has always meant -- "resolved against
  `HEADER_DIR`, part of the interface", not "not compiled" ([#79]).

  `SHARED` on a header-only library is honored rather than contradictory: it builds the
  placeholder into a shared library. On Windows a library that exports nothing produces no
  import library, so linking one there needs `WINDOWS_EXPORT_ALL_SYMBOLS` or a real exported
  symbol ([#79]).

- Whether a library is header-only is now decided by whether any `PRIVATE` entry is a
  translation unit, rather than by whether `SOURCES` was given at all. A library with public
  files that lists private headers and no source file is header-only; before, the private
  header made it a compiled library with nothing to compile, which CMake then failed to give
  a link language.
  Every other shape is unchanged. The decision now selects whether the target is given the
  `dummy.cpp` placeholder rather than what kind of target it is ([#66], [#79]).
- `targets_enable_compiler_cache()` now reports a missing cache binary with a `WARNING`
  instead of a `STATUS` message, and the text says how to fix it. The caller asked for a
  cache and did not get one, the resulting build compiles everything uncached while still
  reporting success, and a configure is a one-time act whose result persists for the life of
  the build tree -- so a status line among a hundred others is not enough notice. The most
  common cause is a shell whose `PATH` predates the ccache install, which no amount of
  correct configuration on the machine fixes. `REQUIRED` still turns the same case into a
  `FATAL_ERROR`.
- `cpp_binary` and `cpp_test` imply `PRIVATE` on every list that takes a visibility --
  `SOURCES`, `INCLUDES`, `DEFINITIONS`, `DEPENDENCIES`, `COPTS` and `LINKOPTS`. Nothing links
  a leaf target, so it has no consumer for a public entry to reach, and the keyword could
  only ever take one value. A test lists its sources and its dependencies and stops:

  ```cmake
  cpp_test(
      TARGET WidgetTest
      SOURCES
          WidgetTest.cpp
      DEPENDENCIES
          MyProject::UI::Widgets
  )
  ```

  An explicit `PRIVATE` ahead of the whole list stays legal, so one spelling reads on both a
  library and a leaf target. `PUBLIC` on a leaf target is now a configure error rather than a
  keyword that parses and means nothing: it named an interface no target could consume, and
  under `SOURCES` it also moved the base directory to `HEADER_DIR`, silently, for files that
  reach no one. A leaf target's files all resolve against `SOURCE_DIR` now, and `HEADER_DIR`
  is still on its own include path. A list that opens bare and names `PRIVATE` partway
  through is rejected, as its library counterpart already was: the entries ahead of the
  keyword have no reading that keeps them. This can reject a declaration that configured
  before, so it warrants a minor version bump ([#67]).

  `cpp_library` is unchanged: every entry still requires its keyword, an entry before the
  first one is still an error, and a bare `SOURCES` list is still the deprecated spelling. A
  bare `SOURCES` list on a leaf target is not that spelling and reports nothing ([#67]).

- A library must offer consumers something. One that declares no public files, no
  dependencies, no `PUBLIC` entry under `INCLUDES`, `DEFINITIONS`, `COPTS` or `LINKOPTS`, and
  no source file of its own is now a configure error: it archives only the placeholder
  translation unit, so a target that links it is unaffected. Two shapes stay legal because
  they do reach a consumer -- private translation units, whose object code is a contribution
  in itself, and dependencies of any visibility, since a static library's private dependency
  still arrives on the consumer's link line. Every test reads the declared arguments rather
  than the platform-filtered result, so a cross-platform declaration is accepted on every
  platform. This can reject a declaration that configured before, so it warrants a minor
  version bump ([#82]).

### Deprecated

- A bare `SOURCES` list and the `HEADERS` argument. Both keep working and keep resolving
  exactly what they resolve today; a call using either reports itself through CMake's own
  deprecation machinery, so `-Wno-deprecated` silences it and `-Werror=deprecated` makes it a
  configure error. Only the first such call of a configure is reported -- a project with
  hundreds of targets would otherwise bury every other message -- and
  `-DTARGETS_WARN_ALL_LEGACY_SOURCES=ON` names the rest. A `SOURCES` list is one spelling or
  the other, decided by its first entry: opening bare and naming an access keyword later is a
  configure error, as is passing grouped `SOURCES` and `HEADERS` in one call ([#66]).

### Fixed

- The shipped `dummy.cpp` placeholder now resolves from any directory scope. `cpp_target.cmake`
  guards its body with `include_guard(GLOBAL)`, so the body runs in the first directory scope
  that includes Targets and nowhere else; the placeholder path was read at call time from a
  variable that body set, which a sibling directory including Targets for itself never sees.
  Every rule that needs the placeholder failed there with a path that had lost its root. The
  path is now derived inside the function from its own module directory ([#79]).
- `flatbuffer_cpp_library`, `protobuf_cpp_library`, `grpc_cpp_library`, and `embed_binary`
  now carry the same target-wide settings as `cpp_library`/`cpp_binary`/`cpp_test`:
  `CXX_SCAN_FOR_MODULES OFF`, and on MSVC `/utf-8` plus the Debug debug-information format
  that a compiler launcher can cache. Each of these rules built its target with its own
  `add_library()`, so nothing applied in `cpp_target` ever reached it. The gap is not
  theoretical for module scanning: these rules do not default the standard to 23, but a
  project-wide `CMAKE_CXX_STANDARD` of 20 or later puts their targets in scanning range, and
  so does any dependency carrying an `INTERFACE` compile feature such as `cxx_std_23`, which
  raises the standard its consumers are compiled at regardless of their own `CXX_STANDARD`
  ([#70]).
- The settings every compiled target carries moved into one shared helper that all four
  creation sites call, and a new `common_target_defaults_coverage` test reads the shipped
  CMake sources and fails on any rule that creates a compiled target without calling it. A
  rule added later cannot silently miss them again ([#70]).
- A target that opts into `LTO` now compiles in Debug on MSVC. `cl.exe` rejects `/GL`
  together with the `/ZI` that `TARGETS_MSVC_EDIT_AND_CONTINUE` injects into Debug builds
  (`D8016`): whole-program optimization defers code generation to link time, leaving nothing
  in the object file for an edit to be spliced into. Of the two, whole-program optimization
  is what the target asked for, so `/ZI` is no longer injected into a target carrying
  `INTERPROCEDURAL_OPTIMIZATION`, read per configuration the way CMake reads it --
  `INTERPROCEDURAL_OPTIMIZATION_DEBUG` wherever it has a value, the plain property otherwise.
  Debug keeps the `.pdb` debug info CMake gives it by default,
  `TARGETS_MSVC_EDIT_AND_CONTINUE` is unchanged, and every target without whole-program
  optimization still gets edit-and-continue. The `Build Examples` CI job now builds the examples in Debug as well as
  Release, which is where this went unseen ([#84]).

## [0.11.0] - 2026-08-23

### Added

- `targets_enable_compiler_cache()`: points `CMAKE_C_COMPILER_LAUNCHER` and
  `CMAKE_CXX_COMPILER_LAUNCHER` at ccache (or sccache), wrapped in `cmake -E env` so
  `CCACHE_BASEDIR` and `CCACHE_NOHASHDIR` travel in the build rules instead of the
  developer's exported environment -- which is what lets two checkouts of the same sources
  share cache entries with no per-machine setup. It refuses to wire anything under a
  generator that would ignore the launcher (Visual Studio and Xcode among them; only the
  Makefile generators and Ninja run one), because a build that caches nothing while
  reporting success is worse than an uncached build. `PROGRAM` picks the binary, `BASE_DIR`
  overrides the rewrite root (default `CMAKE_SOURCE_DIR`), and `REQUIRED` turns a missing
  binary into a configure error.

- CI installs ccache on all three test-suite runners, and the CTest suite gains
  `compiler_cache_cross_checkout`: a build-mode test that compiles one source from two
  separate checkouts against a single cache and asserts the second build was served from
  the entry the first build stored. The rest of the compiler-cache coverage asserts on
  launcher properties, which every generator accepts whether or not it runs one, so only
  a real compile distinguishes a working cache from a silently ignored launcher. A
  missing ccache, Ninja, or MSVC developer environment is reported as a skip.

### Changed

- `cpp_library`, `cpp_binary`, and `cpp_test` now set `CXX_SCAN_FOR_MODULES OFF` on the
  compiled targets they create. Because they default to C++23, CMP0155 otherwise made CMake
  dependency-scan every translation unit for module imports; Targets offers no way to declare a
  module interface unit, so the scan never found one, and its cost cannot be served from a
  compile cache. A target that genuinely uses modules re-enables scanning with
  `set_target_properties(<t> PROPERTIES CXX_SCAN_FOR_MODULES ON)`, a consumer who sets
  `CMAKE_CXX_SCAN_FOR_MODULES` keeps their choice, and the new `TARGETS_SCAN_FOR_MODULES`
  option restores CMake's own default project-wide.
- On MSVC, Debug targets now get embedded debug info (`/Z7`, through
  `MSVC_DEBUG_INFORMATION_FORMAT Embedded`) instead of edit-and-continue (`/ZI`) whenever a
  compiler launcher is configured. ccache refuses any translation unit compiled with `/Zi` or
  `/ZI` -- the debug info lands in a shared `.pdb` that a cache hit cannot reproduce -- so a
  Debug build cached nothing at all. The launcher outranks `TARGETS_MSVC_EDIT_AND_CONTINUE`,
  whose `ON` cannot be told apart from its default; with no launcher configured, `/ZI` is
  injected exactly as before. Other configurations keep CMake's default debug format, and a
  project that sets `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT` keeps its own. Where the format
  comes from `CMAKE_CXX_FLAGS_DEBUG` instead of the property (CMake older than 3.25, or
  `CMP0141 OLD`), `/Z7` is appended to override it.

## [0.10.1] - 2026-07-03

### Fixed

- `cpp_test`: Google Test acquisition now makes the `GTest::*` targets globally visible, so
  test targets defined across multiple sibling directories all link `GTest::gtest_main`. The
  lazy acquisition added in 0.10.0 created the imported targets in only the first directory
  that called `cpp_test()` (behind a run-once guard), so multi-directory projects failed to
  generate with "GTest::gtest_main ... not found" ([#62]).

## [0.10.0] - 2026-07-03

This release hardens the core rules, adds installation/export support, expands the
code-generation and toolchain-hygiene surface, and brings the continuous-integration
suite up to full coverage across Linux, macOS, and Windows.

### Added

- Installation and export support: `cpp_library` can now install and export its targets
  so downstream projects consume them via `find_package(Targets CONFIG)` with an
  `install_export` example demonstrating the producer/consumer flow ([#20]).
- SHARED-library ergonomics on Windows: automatic export-header generation and DLL
  staging next to dependent binaries ([#21]).
- Toolchain-hygiene options — `WARNINGS`, `WERROR`, `SANITIZERS`, and `LTO` — that
  translate to the appropriate per-compiler flags ([#23]).
- Protobuf and gRPC code-generation rules alongside the existing FlatBuffers rule ([#26]).
- Bazel-parity target attributes: `DATA`, `COPTS`, `LINKOPTS`, `SIZE`, `TIMEOUT`,
  `LABELS`, and `ARGS` ([#27]).
- A full CI test suite that configures, builds, and runs the CTest suite on all three
  operating systems ([#24]).
- A `cpp_test` guard that fails the test run when a test binary registers zero GoogleTest
  cases at runtime (rather than silently passing); opt out with `ALLOW_NO_TESTS` ([#28]).
- Project documentation: this `CHANGELOG.md`, a `CONTRIBUTING.md` guide, and the `LICENSE`
  is now installed alongside the package config in the CMake install tree ([#19]).

### Fixed

- `embed_binary` aborted on every call due to an invalid `list()` expression ([#1]).
- The in-repo vcpkg port produced a layout that broke `find_package(Targets)`; it now
  matches the working `configure_package_config_file` layout ([#2]).
- Google Test is acquired lazily (at first `cpp_test` use) instead of at include time, so
  offline configures with no tests no longer fail ([#3]).
- Rules now validate arguments and reject unknown/unparsed arguments with clear errors
  instead of silently dropping entries ([#4]).
- MSVC `/ZI` and `/SAFESEH:NO` are no longer applied unconditionally — they no longer
  de-optimize Release builds or break ARM64 ([#5]).
- `source_group(TREE ...)` no longer hard-errors for generated or out-of-root sources in
  out-of-source builds ([#6]).
- The `dummy.cpp` fallback path is corrected and no longer flips header-only libraries to
  STATIC ([#7]).
- Namespace aliases, IDE folders, and auto-import key off the enclosing project rather
  than `CMAKE_PROJECT_NAME`, so embedded subprojects work ([#8]).
- Test wiring honors `BUILD_TESTING` and no longer relies on directory-scoped
  `enable_testing()` ([#9]).
- FetchContent-acquired Google Test no longer leaks into the consumer's install tree ([#10]).
- The version is now defined in a single source of truth shared across the CMake modules
  and package manifests ([#11]).
- Platform sentinel words can be escaped with a `LITERAL` marker so they can be used as
  ordinary tokens ([#12]).
- The INTERFACE (header-only) branch no longer drops `PRIVATE` items, `FOLDER`, `VERSION`,
  `PROPERTIES`, PCH, and unity settings ([#13]).
- Declaring a target as both `STATIC` and `SHARED` now raises a clear error ([#14]).
- `cpp_test` argument parsing handles its full argument set correctly ([#15]).

### Changed

- CI: replaced deprecated Node 20 actions and disabled the broken GitHub Actions binary
  cache to stabilize builds.
- Documentation reconciled with the implementation, including `cpp_test` and
  platform-conditional entry docs ([#16], [#17], [#18]).

### Removed

- Stale, private-project-specific artifacts `SUMMARY.md` and `INTEGRATION_GUIDE.md` ([#19]).

[Unreleased]: https://github.com/alexames/targets/compare/v0.16.1...HEAD
[0.16.1]: https://github.com/alexames/targets/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/alexames/targets/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/alexames/targets/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/alexames/targets/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/alexames/targets/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/alexames/targets/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/alexames/targets/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/alexames/targets/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/alexames/targets/compare/v0.9.0...v0.10.0

[#1]: https://github.com/alexames/targets/issues/1
[#2]: https://github.com/alexames/targets/issues/2
[#3]: https://github.com/alexames/targets/issues/3
[#4]: https://github.com/alexames/targets/issues/4
[#5]: https://github.com/alexames/targets/issues/5
[#6]: https://github.com/alexames/targets/issues/6
[#7]: https://github.com/alexames/targets/issues/7
[#8]: https://github.com/alexames/targets/issues/8
[#9]: https://github.com/alexames/targets/issues/9
[#10]: https://github.com/alexames/targets/issues/10
[#11]: https://github.com/alexames/targets/issues/11
[#12]: https://github.com/alexames/targets/issues/12
[#13]: https://github.com/alexames/targets/issues/13
[#14]: https://github.com/alexames/targets/issues/14
[#15]: https://github.com/alexames/targets/issues/15
[#16]: https://github.com/alexames/targets/issues/16
[#17]: https://github.com/alexames/targets/issues/17
[#18]: https://github.com/alexames/targets/issues/18
[#19]: https://github.com/alexames/targets/issues/19
[#20]: https://github.com/alexames/targets/issues/20
[#21]: https://github.com/alexames/targets/issues/21
[#23]: https://github.com/alexames/targets/issues/23
[#24]: https://github.com/alexames/targets/issues/24
[#26]: https://github.com/alexames/targets/issues/26
[#27]: https://github.com/alexames/targets/issues/27
[#28]: https://github.com/alexames/targets/issues/28
[#62]: https://github.com/alexames/targets/issues/62
[#66]: https://github.com/alexames/targets/issues/66
[#67]: https://github.com/alexames/targets/issues/67
[#70]: https://github.com/alexames/targets/issues/70
[#79]: https://github.com/alexames/targets/issues/79
[#82]: https://github.com/alexames/targets/issues/82
[#83]: https://github.com/alexames/targets/issues/83
[#84]: https://github.com/alexames/targets/issues/84

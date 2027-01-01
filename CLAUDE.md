# CLAUDE.md

Guidance for Claude Code (and human contributors) working in this repository.

## What this project is

**Targets** is a CMake library (no compiled runtime code) that provides
declarative, Bazel-like build rules for C++ projects on top of idiomatic modern CMake.
It ships as CMake modules under [`cmake/`](cmake/) and the Python scripts in
[`tools/`](tools/) that builds run. Consumers `include(Targets)` (or
`find_package(Targets)`) and then call rules like `cpp_library`, `cpp_binary`, `cpp_test`,
`genrule`, and `targets_package`.

### Design goals (keep changes aligned with these)

1. **Declarative** — one call fully describes a target.
2. **Work with CMake, not around it** — rules expand to ordinary targets/properties; a
   user can still apply any `target_*` command afterward. Don't reinvent what CMake does
   natively.
3. **Consistent `PUBLIC`/`PRIVATE` visibility** across `INCLUDES`, `DEFINITIONS` and
   `DEPENDENCIES` of a library. Executables take plain lists.
4. **IDE-first** — source groups and `FOLDER` organization are set up automatically.
5. **Distributable** via vcpkg and `find_package`.
6. **Hermetic and cached** — inputs are declared and checked, and every output is in the
   build tree.

When adding features, prefer options that read declaratively and translate to standard
CMake. Reject anything that fights CMake idioms or merely duplicates a one-line native
call.

## Repository map

- `cmake/Targets.cmake` loads modules. The installed config loads the same entry point.
- `cmake/core/project.cmake` handles directory defaults and project queries. Project
  configuration is optional. Use the enclosing PROJECT_NAME for aliases.
- `cmake/core/cpp_target.cmake` implements the C++ rules. Library SOURCES PUBLIC
  resolves under HEADER_DIR, PRIVATE under SOURCE_DIR. Header-only defaults to a
  compiled static library over dummy.cpp. Explicit INTERFACE is opt-in.
- `cmake/core/platform_parser.cmake` selects platform buckets after visibility parsing.
  LITERAL escapes a sentinel. Keep script-mode parser coverage host independent.
- `cmake/core/cpp_test.cmake` acquires Google Test lazily. Keep BUILD_TESTING=OFF
  offline. The keywords of all C++ rules are in one table in cpp_target.cmake.
- `cmake/core/genrule.cmake` implements genrule and what other rules make of its name. The
  schema rules under cmake/codegen and `embed_binary` run their tools through it and create
  their library with cpp_library. The steps run in `tools/run_generator.py`.
- `cmake/core/inputs.cmake` checks includes with `tools/check_inputs.py` (a scan per target)
  and `tools/compile_checked.py` (a launcher per compile). `check_includes.cmake` adds ordinary targets to
  the scan, and `Inputs.presumed()` in the first script tells whose their headers are.
- `cmake/core/rules.cmake` contains targets_test, validation and helpers for custom rules.
- `cmake/dependencies/` implements same-project import and discovery.
- `cmake/core/resources.cmake` handles data staging.
- `cmake/core/install_export.cmake` installs targets for INSTALL and EXPORT and for
  `targets_package`, which lives in package.cmake together with archives. Each installs at the
  call. What needs the whole project happens at its end: package_config.cmake describes the
  packages and writes one config for each. `install_dlls.cmake` runs during the installation.
- `cmake/utils/` contains binary embedding, compiler caching and maintenance helpers.
- `tools/` contains the scripts that builds run, and their tests.
- `docs/API.md` documents the public API, with a signature for each function. `docs/FEATURES.md` explains
  the checks, caches and defaults, and `docs/CUSTOM_RULES.md` has a complete rule that a test builds. Keep README, the
  guides, the skill in `skills/targets-cmake` and examples current. `tests/published` compares
  the signatures with the rules, checks links and calls, and builds the complete examples.
- `mkdocs.yml` and `website/` make a website of README.md and `docs/`. List a new page under `nav`.
- `CMakeLists.txt` installs the modules, tools, skills and docs. The overlay port
  in ports/targets uses that installation and vcpkg config fixup. Exercise both the
  direct install and the port with a consumer when changing the layout.

## Verification

Build outside the checkout in a scratch directory. Run the full test suite with examples
disabled for an offline configure. Exercise examples separately with a matching toolchain.

```sh
cmake -S . -B "$scratch/build" -DTARGETS_BUILD_EXAMPLES=OFF -DTARGETS_BUILD_TESTS=ON
ctest --test-dir "$scratch/build" -C Release --output-on-failure
python -B -m unittest discover -s tools
```

CI covers Windows (Visual Studio and Ninja), Linux, macOS, the minimum versions of CMake and
Python, and real schema compilers and Google Test. Guard newer features. Preserve native CMake
behavior.

## Conventions

- **Branches:** every change lands on a dedicated branch — never commit directly to
  `main`. Name it by the work's type: `bug/…` for bug-label issues, `feature/…` for
  enhancement-label issues, `doc/…` for documentation. Follow the existing
  `bug/issue-<n>-<slug>` pattern where an issue number applies. Open a PR and merge it;
  do not push to `main` directly.
- **Indentation:** 2 spaces; lowercase command names; `endfunction()`/`endif()` closers.
- **Private helpers:** prefix `_targets_`. Public API is unprefixed (`cpp_library`, etc.).
- **Parsed-arg prefix:** `args` for `cpp_target`; keep new rules consistent.
- **Properties:** read them with `_targets_property()`, which takes the arguments of
  `get_property()`. That command lets a cache variable show through if there is no such property.
- **Examples** in the documentation put every value of a list argument, such as `SOURCES` or `DEPENDENCIES`,
  on a line of its own below the keyword. The same goes for `PUBLIC`, `PRIVATE` and platform keywords. An
  argument with a single value stays on one line with it.
- **Always quote paths** and use `IN LISTS` in `foreach` to tolerate empty elements.
- **Validate inputs** with clear `FATAL_ERROR` messages naming the rule and argument.
- **Version:** Keep cmake/TargetsVersion.cmake, both vcpkg manifests and the release
  tag synchronized. Up to 1.0, change defaults and remove old names without a transition: the owner
  is the only user. There is no changelog until then.

## When you add a new rule

1. Put it in the right `cmake/<category>/` dir and `include()` it from `Targets.cmake`.
2. Use `include_guard(GLOBAL)` and `cmake_parse_arguments(PARSE_ARGV 0 args ...)`.
3. Validate required args + reject unknown args (`args_UNPARSED_ARGUMENTS`).
4. Add an example under `examples/` and a test under `tests/` (script-mode if possible,
   else configure-mode assertions).
5. Document it in `docs/API.md`, and in `README.md` and the skill if it is for everybody.
6. Make sure it's exercised by CI on all three OSes.

# CLAUDE.md

Guidance for Claude Code (and human contributors) working in this repository.

## What this project is

**Targets** is a pure-CMake library (no compiled runtime code) that provides
declarative, Bazel-like build rules for C++ projects on top of idiomatic modern CMake.
Everything ships as CMake modules under [`cmake/`](cmake/). Consumers `include(Targets)`
(or `find_package(Targets)`) and then call rules like `cpp_library`, `cpp_binary`,
`cpp_test`, and `flatbuffer_cpp_library`.

### Design goals (keep changes aligned with these)

1. **Declarative** — one call fully describes a target.
2. **Work with CMake, not around it** — rules expand to ordinary targets/properties; a
   user can still apply any `target_*` command afterward. Don't reinvent what CMake does
   natively.
3. **Consistent `PUBLIC`/`PRIVATE` visibility** across `INCLUDES`, `DEFINITIONS` and
   `DEPENDENCIES` of a library. Executables take plain lists.
4. **IDE-first** — source groups and `FOLDER` organization are set up automatically.
5. **Distributable** via vcpkg and `find_package`.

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
  offline. Check the forwarded keyword tables when changing cpp_target.
- `cmake/core/rules.cmake` contains test, generation and custom-rule helpers.
  Schema-specific generation lives under cmake/codegen.
- `cmake/dependencies/` implements same-project import and discovery.
- `cmake/core/resources.cmake` handles data staging. Legacy INSTALL and EXPORT live
  in install_export.cmake. Explicit packages and distribution live in package.cmake.
- `cmake/utils/` contains binary embedding, compiler caching and maintenance helpers.
- `tools/` contains optional Python scripts. Check keyword coverage on API changes.
- `docs/API.md` documents the public API. Keep README and examples current.
- `CMakeLists.txt` installs the modules, tools, skills and reference. The overlay port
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

CI covers Windows, Linux, macOS and a separate CMake 3.20 floor build. Guard newer
features. Preserve native CMake behavior and existing rule defaults.

## Conventions

- **Branches:** every change lands on a dedicated branch — never commit directly to
  `main`. Name it by the work's type: `bug/…` for bug-label issues, `feature/…` for
  enhancement-label issues, `doc/…` for documentation. Follow the existing
  `bug/issue-<n>-<slug>` pattern where an issue number applies. Open a PR and merge it;
  do not push to `main` directly.
- **Indentation:** 2 spaces; lowercase command names; `endfunction()`/`endif()` closers.
- **Private helpers:** prefix `_targets_`. Public API is unprefixed (`cpp_library`, etc.).
- **Parsed-arg prefix:** `args` for `cpp_target`; keep new rules consistent.
- **Always quote paths** and use `IN LISTS` in `foreach` to tolerate empty elements.
- **Validate inputs** with clear `FATAL_ERROR` messages naming the rule and argument.
- **Version:** Keep cmake/TargetsVersion.cmake, both vcpkg manifests and the release
  tag synchronized. Defer incompatible defaults to a separately reviewed release.

## When you add a new rule

1. Put it in the right `cmake/<category>/` dir and `include()` it from `Targets.cmake`.
2. Use `include_guard(GLOBAL)` and `cmake_parse_arguments(PARSE_ARGV 0 args ...)`.
3. Validate required args + reject unknown args (`args_UNPARSED_ARGUMENTS`).
4. Add an example under `examples/` and a test under `tests/` (script-mode if possible,
   else configure-mode assertions).
5. Document it in `README.md` and `docs/API.md`.
6. Make sure it's exercised by CI on all three OSes.

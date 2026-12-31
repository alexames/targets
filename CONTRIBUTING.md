# Contributing to Targets

Issues and pull requests are welcome. Please open an issue before you start on a larger change, so that
we can agree on the approach.

Targets consists of CMake modules and a few Python scripts that they run during a build. There is
nothing to compile.

## Layout

| Folder | |
| --- | --- |
| `cmake/Targets.cmake` | Loads all modules. `find_package(Targets)` ends up here, too. |
| `cmake/core/` | The C++ rules, `genrule()`, settings, packages, and the checks |
| `cmake/codegen/` | Rules for FlatBuffers, Protobuf and gRPC |
| `cmake/dependencies/` | Labels, and which directories take part |
| `cmake/utils/` | Compiler cache, `embed_binary()`, and maintenance |
| `tools/` | Python scripts that run during a build, others for maintenance, and their tests |
| `docs/` | The reference and the guides |
| `skills/` | The skill for coding agents |
| `mkdocs.yml`, `website/` | What makes the website out of the README and `docs/` |
| `examples/` | A small project for each feature |
| `tests/` | The test suite |
| `ports/targets/` | The port for vcpkg |

`cpp_library()`, `cpp_binary()` and `cpp_test()` share `_targets_add_cpp_target()`, which creates every
compiled target. The rules that generate code use `genrule()` and `cpp_library()`.

## Design goals

1. **Declarative.** One call describes a target completely, with named arguments.
2. **Work with CMake, not around it.** Rules make ordinary targets and properties, so that
   `target_*()` commands still work afterwards. Do not repeat what CMake does in one line.
3. **Hermetic.** Everything that a rule reads is declared, and everything that it writes is in the build
   directory.
4. **Consistent.** The same word means the same in every rule. `PUBLIC` and `PRIVATE` are for
   libraries, and programs take plain lists.
5. **For IDEs, too.** Folders and source groups need no extra work.
6. **Easy to get**, with vcpkg and `find_package()`.

## Building and testing

Build outside of the repository:

```sh
cmake -S . -B ../targets-build
cmake --build ../targets-build --config Release
ctest --test-dir ../targets-build -C Release --output-on-failure -j 8
python -B -m unittest discover -s tools
```

- `-DTARGETS_BUILD_EXAMPLES=OFF` leaves out the examples, and `-DTARGETS_BUILD_TESTS=OFF` the tests. Without
  the examples, nothing needs a network connection.
- The tests are listed in `tests/CMakeLists.txt`. Most of them configure a small project in
  `tests/integration` and check its targets, or look for an error message. Those with a `run.cmake`
  also build and change it. Tests in `tests/unit` need no compiler, and run with `cmake -P`.
- `ctest -R <pattern>` runs some of them.
- The documentation is tested as well: links, signatures and examples. The complete examples are
  built. They begin with a comment that names their file. What the text does not show is in
  `tests/published`.

The website shows the same files. A push to `main` publishes it. To look at it before that:

```sh
pip install -r website/requirements.txt
mkdocs serve --strict
```

CI runs all of this on Linux, macOS and Windows, there with Visual Studio and with Ninja, and with
the oldest CMake and Python that Targets supports. One job replaces the stand-ins with real schema
compilers and Google Test.
It also uses the installation and the port in a separate project.

## Branches and pull requests

- Never commit to `main`. Start a branch from an up-to-date `main`, and open a pull request.
- Name it after the kind of change and the issue, such as `bug/issue-14-static-shared-exclusive`:
  - `bug/` for fixes
  - `feature/` for new rules or features
  - `doc/` for documentation
  - `refactor/` for changes inside
  - `test/` for tests
- Keep commits small. Everything should work after each of them.
- Describe a pull request under **Summary**, **Changes** and **Testing**, and name the issue that it
  resolves: `Closes #<N>`.

## Conventions

- Indent by 2 spaces. Write commands in lower case, and `endfunction()` and `endif()` without
  arguments.
- Names of private functions start with `_targets_`.
- Modules start with `include_guard(GLOBAL)`, and `cmake/Targets.cmake` includes them. Only the first
  directory that loads Targets sees variables of a module, so put constants into functions.
- Parse arguments with `cmake_parse_arguments(PARSE_ARGV 0 ...)`. Stop with a `FATAL_ERROR` if a required
  one is missing or an unknown one is left over, and name the rule, the target and the argument.
- Quote paths, and write `foreach(... IN LISTS ...)`.
- Check the version before you use a feature that CMake 3.20 does not have.

## Adding a rule

1. Put it into the fitting folder below `cmake/`, and include it from `cmake/Targets.cmake`.
2. Add an example, and tests for what it does and for its errors.
3. Describe it in `docs/API.md` with its signature and a table of its arguments, and mention it in the
   README and the skill if it is for everybody.
4. Add it to the [changelog](CHANGELOG.md).

A change of an existing rule needs the last three as well.

## License

Your contributions are licensed under the [MIT License](LICENSE) of the project.

# Errors

Messages name the rule, the target and the argument, and usually say what to do. This table is for the
ones whose cause is less obvious. `...` stands for the names in them.

## Includes

The build checks each `#include` of a project file, see `INCLUDE_CHECKS` in
[configuration.md](configuration.md). `cmake --build build --target targets_audit` reports all at once.

| Message | What to do |
| --- | --- |
| `requires a direct PRIVATE dependency on` ... | Add the library to `DEPENDENCIES PRIVATE` of the target. It may be linked already, through another library. It still has to be listed, because the file includes it directly. |
| `requires a direct PUBLIC dependency on` ... | The include is in a `PUBLIC` header. Add the library to `DEPENDENCIES PUBLIC`, or move the include into a `.cpp` file if the header does not need it. |
| `requires a direct dependency on` ... | The same for a program or test, whose list is plain. |
| `undeclared file` ... | Add the header to `SOURCES` of the target that it belongs to. If it is a leftover that hides a declared header of the same name, delete it. If a rule `does not make it any more`, the rule no longer lists the schema or file behind it. Remove the include, or list that again. |
| `ambiguous include, of` ... | Two dependencies declare a header of this name. Include it with more of its path, or depend on only one of them. |
| `takes the place of the standard header` ... | The folder of this file is on the include path, so the compiler takes it for a header of C++ or the system. Rename it, or keep the headers in a folder without it. Windows and macOS ignore case: `VERSION` hides `<version>`. |
| `private file` ... `belongs to` ... | It is under `SOURCES PRIVATE` of another target. Use what that target has under `PUBLIC`. Make the file `PUBLIC` only if it is meant for others. |
| `public header includes its own private file` ... | Whoever uses the public header needs the other one, too. Move it to `PUBLIC`, or the include into a `.cpp` file. |
| `is declared for another platform or configuration` | The file is behind a keyword such as `WINDOWS`, or in a condition such as `$<$<CONFIG:Debug>:...>`. List it for this one, too, or put the include into code for the other one. |

## Declarations

| Message | What to do |
| --- | --- |
| `unrecognized argument(s)`, `unexpected arguments` | A misspelled argument, or a second value for one that takes a single value. Check the version of Targets if the argument is in this skill. |
| `which is probably meant as the keyword` ... | Correct the word. If it is a value, write `LITERAL` in front of it. |
| `there is a target of that name already` | The name of a target is unique in the whole build. Choose another one. |
| `as data, which does not exist` | Check the path, which is relative to the `CMakeLists.txt`. If a rule makes the file, move that rule up. |
| `both have a test called` ... | CTest tells tests apart by their names alone. Rename one of them. |
| `Nothing links an executable, so its lists take no visibility` | Remove `PUBLIC` and `PRIVATE` from this `cpp_binary()` or `cpp_test()`. |
| `ahead of the first PUBLIC or PRIVATE` | Put one of them in front of the first entry of a library's list. |
| `offers consumers nothing` | The library has no public file, dependency or setting, and nothing to compile. Usually its sources are missing. |
| `declares no target` ... | A label under `DEPENDENCIES` is wrong, or the target comes later in the same file. Move it up. |
| `Directory does not exist` | The part of the label between project and target has to be a directory below `SOURCE_ROOT`. |
| `Circular dependency detected`, `directories import each other in a circle` | Two or more directories depend on each other. Move what both need into a third one, or everything into one. |
| `which makes files and no library` | A `genrule()` is under `DEPENDENCIES`. List it under `SOURCES` or `DATA`. |
| `This build loads two versions of Targets` | Projects that are embedded in others bring their own copies. Use the same version in all of them. |
| `testing is not enabled in` ... | Add `TESTING` to `targets_configure()`. |
| `Targets never downloads test frameworks` | Provide Google Test as a package, for example in `vcpkg.json`, or choose another `FRAMEWORK`. |
| `is declared already and does not get these settings` | Call `targets_configure()` before the first rule. |

## Generated files

| Message | What to do |
| --- | --- |
| `but there is no file` ... `and no rule of that name so far` | Move the `genrule()` above its use, or write the label of a rule in another directory. |
| The tool does not find a file that exists | Add it to `INPUTS`. Pass it as `<INPUT>` or with its full path. |
| `the tool wrote files that the rule does not declare` | Add them to `OUTPUTS` or `BYPRODUCTS`, or use `OUTPUT_DIRECTORIES`. |
| `the tool did not make` ... | The tool has to write to the path that it gets as `<OUTPUT>`. |
| ... `and so does` ... | Two inputs, or two rules, give the same name of an output. Add `<DIRECTORY>` or `<NAME>` to it, or make the file with one rule, whose `ARGUMENTS` can have conditions. |
| `The rule` ... `is in a condition` ... | The name of a rule stands alone in a list. Put the generator expression around the files under its `OUTPUTS`. |
| `has the unknown placeholder` ... | A misspelled word between angle brackets. The message lists the known ones. |
| `imports the undeclared schema` ... | Add the schema to the same rule, or its library to `DEPENDENCIES`. |

## Packages

| Message | What to do |
| --- | --- |
| `which requires unexported target` ... | An installed library links a library of the project that is not installed. Add it to `LIBRARIES`, or `INSTALL` to its rule. If the libraries have `INSTALL`, CMake itself reports a target "that is not in any export set". |
| `but the project sees no target of that name` | A dependency of an installed library is misspelled, or a `find_package()` is missing. If only another directory finds the package, name it under `DEPENDENCIES` of `targets_package()`. |
| `it is not known which package that comes from` | Find the package with `targets_configure(DEPENDENCIES "fmt CONFIG")`, or name it under `DEPENDENCIES` of `targets_package()`. The second way also helps if a project around this one has found it first. If the message names several targets of one package, name it once for each. |
| `but no PUBLIC include directory of the library holds it` | A public header is outside of `HEADER_DIR`. Move it, or add its directory to `INCLUDES PUBLIC`. |
| `which has INSTALL or EXPORT and so belongs to the package` ... | Remove `INSTALL` or `EXPORT` from the rule, or give `targets_package()` the `NAME` of the project. |
| `has two files for` ... | Two programs have different `DATA` files of one name. Remove `INSTALL` from the rule of one of them, and give it a folder with `INTO` in `targets_package()`. |
| `but no targets_package() has that NAME` | Check the spelling of `PACKAGE` in `targets_package_files()`. |

## Builds that are not cached

| Symptom | Cause |
| --- | --- |
| `generator ignores compiler launchers` | Visual Studio and Xcode cannot use ccache. Configure with `-G Ninja`. |
| `no compiler cache was found on PATH` | Install ccache or sccache, and configure again. |
| `are not cached, because they use C++ modules` | ccache does not notice a change of an imported module. Keep the modules in a target of their own that few others link. |
| `are not cached, because clang-cl refuses precompiled headers of an earlier build` | This concerns clang-cl with ccache. Nothing to do, unless the target would rather be cached than have `PRECOMPILE_HEADERS`. |
| `are not cached, because sccache misses changes of their precompiled headers` | This concerns GCC only. ccache or Clang can be used instead, or the target can do without `PRECOMPILE_HEADERS`. |
| `sccache` ... `can miss edits of headers, so this build` | Install a newer sccache, as the warning says, or ccache. |
| `checkouts share no entries of sccache` | Install ccache if checkouts should share entries. |
| ccache reports misses in a second checkout | Its build directory has to be in the same place relative to the sources, such as `build` in both. |
| A `genrule()` runs in each new checkout | Add `CACHEABLE` if its result depends only on its inputs. |

# Authoring custom target rules

See [script_bundle](../examples/custom_rule/CMakeLists.txt) for a script collection
with a native interface target. Parse with cmake_parse_arguments(PARSE_ARGV ...)
and reject unexpected arguments before creating targets.

1. Use `targets_filter_platforms(result ...)` for file lists. Apply native
   source_group to files rooted in the same tree.
2. Use `targets_split_visibility(LIBRARY DEFINITIONS ...)` for grouped usage
   requirements. It fills PUBLIC_DEFINITIONS and PRIVATE_DEFINITIONS after
   platform filtering. EXECUTABLE accepts implicit private values.
3. Create the native target. Apply target_* commands with appropriate scopes.
4. Call `targets_identity(name)` to derive the folder and project-relative alias.
   Utility targets only get a folder because CMake cannot alias them.
5. Call `targets_register(name SCRIPT)` to include the rule in project queries.
   Use targets_codegen for output-based code generation.

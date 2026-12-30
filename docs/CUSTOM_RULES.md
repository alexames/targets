# Rules that create other targets

Most rules of your own come down to a [`genrule()`](GENERATED_FILES.md) that makes files and a
`cpp_library()` that uses them. [Your own rules](GENERATED_FILES.md#your-own-rules) shows how to wrap
the two in a function. This page is about the rest: a function that creates a native target of a
kind that Targets does not know. [`examples/custom_rule`](https://github.com/alexames/targets/blob/main/examples/custom_rule/CMakeLists.txt)
is a complete one, for a collection of scripts.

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

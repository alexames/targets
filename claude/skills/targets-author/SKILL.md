---
name: targets-author
description: Create or edit Targets CMake rules for C++ libraries, applications, tests, and generated sources.
---

Read [the rule model](../targets-model.md) before editing. Locate the owning
CMakeLists.txt and inspect a sibling rule for directory and namespace conventions.
Determine which headers consumers include and which dependencies those headers expose.

Use one declaration per target. For example, with Include/math/api.hpp and math.cpp

```cmake
cpp_library(TARGET Math
  SOURCES PUBLIC math/api.hpp PRIVATE math.cpp
  DEPENDENCIES PUBLIC fmt::fmt)
```

Use cpp_binary for a program and cpp_test for a test. Keep test-only dependencies
on the test. For generated files, prefer the existing schema rules when they match.
Build the affected target and run its tests using the project's configured toolchain.

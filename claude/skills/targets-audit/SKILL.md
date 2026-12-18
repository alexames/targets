---
name: targets-audit
description: Review Targets CMake declarations for visibility, path, dependency, runtime data and installation defects.
---

Read [the rule model](../targets-model.md). Compare declared files with the
resolved source and header roots for each active platform. Trace includes in
public headers to public dependencies. Check generated files and private test
fixtures separately. Verify aliases against the enclosing project.

For packaging changes, move an installation and build a separate consumer with
find_package. Check runtime data without relying on the producer working directory.
Report each finding with its location, practical consequence, and smallest fix.
Distinguish observed failures from platform-specific risks.

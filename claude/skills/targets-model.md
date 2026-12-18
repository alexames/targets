# Targets rule model

- SOURCES PUBLIC resolves from HEADER_DIR (default Include). SOURCES PRIVATE
  resolves from SOURCE_DIR (default the calling directory). Keep private headers
  private. Legacy HEADERS always exposes files.
- Library usage lists group values under PUBLIC and PRIVATE. A dependency required
  to compile a public header is public. Executables and tests imply PRIVATE.
- Use COPTS, LINKOPTS, DEFINITIONS, INCLUDES, DATA and PROPERTIES where applicable.
  Put platform buckets inside visibility groups, unconditional entries first.
- Keep native CMake for empty property values, option-dependent settings,
  conditional properties, compiler-specific generator expressions and custom
  post-build work that a rule cannot express.

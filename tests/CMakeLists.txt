# Tests for Targets library

add_test(NAME codegen_reject_typo COMMAND "${CMAKE_COMMAND}"
  "-Drepo=${PROJECT_SOURCE_DIR}" -Dtypo=ON
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/codegen_cache"
  -B "${CMAKE_CURRENT_BINARY_DIR}/codegen_typo")
set_tests_properties(codegen_reject_typo PROPERTIES
  PASS_REGULAR_EXPRESSION "unknown CACCHEABLE flag")

add_test(NAME codegen_cache_cross_checkout COMMAND "${CMAKE_COMMAND}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/codegen_cache"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/codegen_cache/run.cmake")

# Script-mode unit tests (pure CMake, no compiler required).
add_test(
  NAME parse_platforms
  COMMAND "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_parse_platforms.cmake"
)

# A trailing LITERAL escape marker with no value must FATAL_ERROR.
# Same script, driven with -DSCENARIO=escape_error; passes iff the diagnostic
# is emitted.
add_test(
  NAME parse_platforms_escape_error
  COMMAND "${CMAKE_COMMAND}" -DSCENARIO=escape_error
    -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_parse_platforms.cmake"
)
set_tests_properties(parse_platforms_escape_error PROPERTIES
  PASS_REGULAR_EXPRESSION "escape marker 'LITERAL'")

# Configure-mode integration tests: each configures a small project that exercises a
# rule and asserts the result. A non-zero configure exit (e.g. a FATAL_ERROR) fails
# the test.

# include(Targets) with zero cpp_test() calls must not acquire Google Test
# Configures offline-clean: no network access.
add_test(
  NAME cpp_test_lazy_gtest_configure
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_lazy_gtest"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_lazy_gtest"
)

# Argument validation for a library, whose every visibility-taking list requires the keyword.
# Values placed before the first PUBLIC/PRIVATE keyword, and unknown or misspelled keywords,
# must produce a FATAL_ERROR rather than being silently dropped. Each rejection scenario halts
# on its own "was accepted" message if the call goes through, and the FAIL expression matches
# that: a PASS expression alone makes CTest ignore the exit code, so a diagnostic demoted to a
# warning would otherwise still print the wording the PASS expression looks for.
add_test(
  NAME cpp_target_pre_keyword_rejected
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=pre_keyword
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_pre_keyword"
)
set_tests_properties(cpp_target_pre_keyword_rejected PROPERTIES
  PASS_REGULAR_EXPRESSION "lists[ \t\r\n]+DEPENDENCIES[ \t\r\n]+ahead[ \t\r\n]+of[ \t\r\n]+the[ \t\r\n]+first[ \t\r\n]+PUBLIC"
  FAIL_REGULAR_EXPRESSION "was[ \t\r\n]+accepted")

add_test(
  NAME cpp_target_unknown_arg_rejected
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=unknown_arg
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_unknown_arg"
)
set_tests_properties(cpp_target_unknown_arg_rejected PROPERTIES
  PASS_REGULAR_EXPRESSION "unrecognized argument"
  FAIL_REGULAR_EXPRESSION "was[ \t\r\n]+accepted")

# The fully-qualified form configures cleanly and splits visibility as declared. Every
# assertion in that scenario names it ("valid: ..."), which its own halt does not, so the FAIL
# expression tells a tripped assertion from the halt the PASS expression is looking for.
add_test(
  NAME cpp_target_valid_visibility
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=valid
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_valid"
)
set_tests_properties(cpp_target_valid_visibility PROPERTIES
  PASS_REGULAR_EXPRESSION "VALID_OK"
  FAIL_REGULAR_EXPRESSION "valid:")

# The banner message(DEPRECATION) prints. Matching the banner rather than the message text
# is what proves a report is the kind -Werror=deprecated promotes to a configure error; the
# text alone would match a STATUS message just as well. CMake 4.4 renamed it -- "CMake
# Deprecation Warning at" became "CMake Warning (deprecated) at" when CMP0218 reworked
# diagnostics -- so an expression carrying one spelling tests nothing on half the CMake
# versions this project supports.
set(_targets_deprecation_banner
  "CMake[ \t]+(Deprecation[ \t]+Warning|Warning[ \t]+[(]deprecated[)])[ \t]+at")

# SOURCES spelling. SOURCES takes either PUBLIC/PRIVATE groups or the deprecated
# bare list, told apart by its first entry; anything between the two is rejected. Each
# negative scenario halts with its own "was accepted" message if the call it makes goes
# through, and the FAIL expression matches that -- a PASS expression alone makes CTest ignore
# the exit code, so a diagnostic demoted from FATAL_ERROR to a warning would otherwise still
# print the wording the PASS expression looks for. CMake word-wraps both, so the phrases are
# matched with whitespace-tolerant separators.
add_test(
  NAME cpp_target_sources_mixed_spelling_rejected
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sources_mixed
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_sources_mixed"
)
set_tests_properties(cpp_target_sources_mixed_spelling_rejected PROPERTIES
  PASS_REGULAR_EXPRESSION "lists[ \t\r\n]+SOURCES[ \t\r\n]+ahead[ \t\r\n]+of[ \t\r\n]+the[ \t\r\n]+first[ \t\r\n]+PUBLIC"
  FAIL_REGULAR_EXPRESSION "was[ \t\r\n]+accepted")

add_test(
  NAME cpp_target_sources_grouped_with_headers_rejected
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sources_grouped_with_headers
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_grouped_headers"
)
set_tests_properties(cpp_target_sources_grouped_with_headers_rejected PROPERTIES
  PASS_REGULAR_EXPRESSION "two[ \t\r\n]+spellings[ \t\r\n]+of[ \t\r\n]+the[ \t\r\n]+same"
  FAIL_REGULAR_EXPRESSION "was[ \t\r\n]+accepted")

# The deprecated spelling has to keep working unchanged, and has to say it is deprecated.
# Both facts come from one scenario, read by two tests. Every assertion in that scenario
# names it ("sources_legacy: ..."), which its own halt does not, so the FAIL expression
# tells a tripped assertion from the halt the PASS expression is looking for.
add_test(
  NAME cpp_target_sources_legacy_configures
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sources_legacy
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_sources_legacy"
)
set_tests_properties(cpp_target_sources_legacy_configures PROPERTIES
  PASS_REGULAR_EXPRESSION "LEGACY_SOURCES_OK"
  FAIL_REGULAR_EXPRESSION "sources_legacy:")

add_test(
  NAME cpp_target_sources_legacy_deprecated
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sources_legacy
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_legacy_deprecated"
)
set_tests_properties(cpp_target_sources_legacy_deprecated PROPERTIES
  PASS_REGULAR_EXPRESSION "${_targets_deprecation_banner}[^\n]*cpp_target[.]cmake"
  FAIL_REGULAR_EXPRESSION "sources_legacy:")

# How many reports a configure produces, which is the point of the once-per-configure guard
# and is what a CTest regex cannot tell: a regex says a report appeared, not that a consumer
# with hundreds of targets got one rather than hundreds. The script drives two configures of
# a two-legacy-target scenario -- one plain, one with TARGETS_WARN_ALL_LEGACY_SOURCES=ON --
# and counts the banners in each. Its assertions are all FATAL_ERROR, so the exit code
# decides and no PASS expression may be attached.
add_test(
  NAME cpp_target_legacy_warning_volume
  COMMAND "${CMAKE_COMMAND}"
    "-DFIXTURE_DIR=${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    "-DWORK_DIR=${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_legacy_warning_volume"
    -P "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation/legacy_warning_volume.cmake"
)

# The grouped spelling reaches the same place and must not report itself deprecated, so the
# deprecation banner joins the tripped-assertion phrase in the FAIL expression.
add_test(
  NAME cpp_target_sources_grouped
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sources_grouped
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_arg_validation"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_arg_validation_sources_grouped"
)
set_tests_properties(cpp_target_sources_grouped PROPERTIES
  PASS_REGULAR_EXPRESSION "GROUPED_SOURCES_OK"
  FAIL_REGULAR_EXPRESSION "sources_grouped:;${_targets_deprecation_banner}")


# Source grouping robustness. A generated source/header in
# an out-of-source build tree (outside SOURCE_DIR/HEADER_DIR) must not fail configuration:
# source_group(TREE ...) errors on out-of-root files, so those files are grouped flat
# instead. The build dir is a sibling of the source dir here, so the generated files are
# genuinely out of root; configuration must complete cleanly (exit 0). Before the fix the
# out-of-root source_group made configuration exit non-zero and this test fails.
add_test(
  NAME cpp_target_source_group_out_of_root
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=out_of_root
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_source_group"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_source_group"
)

# The two grouping roots are also the two base directories: a PRIVATE entry
# resolves against SOURCE_DIR and a PUBLIC one against HEADER_DIR. The fixture asserts the
# resolved paths, and the files it names exist under one base only, so a swap makes
# generation fail on a missing source. The exit code decides, hence no PASS expression.
add_test(
  NAME cpp_target_source_group_visibility_base_dirs
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=visibility_base_dirs
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_source_group"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_source_group_base_dirs"
)

# The IDE groups those files land in. source_group() leaves nothing a configure-time
# assertion can read, so this drives its own configure and reads the .vcxproj.filters file --
# which only a Visual Studio generator writes. The outer generator is reused because it is
# the Visual Studio known to be installed.
if(CMAKE_GENERATOR MATCHES "Visual Studio")
  add_test(
    NAME cpp_target_source_group_ide_groups
    COMMAND "${CMAKE_COMMAND}"
      "-DFIXTURE_DIR=${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_source_group"
      "-DWORK_DIR=${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_source_group_ide_groups"
      "-DTEST_GENERATOR=${CMAKE_GENERATOR}"
      -P "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_source_group/ide_source_groups.cmake"
  )
endif()

# The placeholder translation unit cpp_target() injects. A library with nothing
# of its own to compile -- HEADERS but no SOURCES, or neither -- must be a STATIC library
# carrying the shipped dummy.cpp. A FATAL_ERROR in any assertion fails the test.
add_test(
  NAME cpp_target_dummy_source
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_dummy_source"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_dummy_source"
)

# The placeholder must resolve from any directory scope. cpp_target.cmake runs its body only
# in the first scope that includes Targets, so a sibling directory that includes Targets for
# itself -- what every example does -- sees none of the variables that body set.
add_test(
  NAME cpp_target_dummy_source_sibling_scope
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_dummy_source_sibling_scope"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_dummy_source_sibling_scope"
)

# MSVC compile/link flag scoping. /ZI must never be
# injected as an unconditional (Release-reaching) option and /SAFESEH:NO must not reach
# non-x86 architectures, while /utf-8 stays unconditional. A FATAL_ERROR in any assertion
# fails the test. On non-MSVC toolchains the flags are absent and the test still passes.
add_test(
  NAME cpp_target_msvc_flags_default
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_msvc_flags"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_msvc_flags_default"
)

# Same project with the edit-and-continue opt-out: /ZI must be absent in every form.
add_test(
  NAME cpp_target_msvc_flags_no_edit_continue
  COMMAND "${CMAKE_COMMAND}"
    -DTARGETS_MSVC_EDIT_AND_CONTINUE=OFF
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_msvc_flags"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_msvc_flags_no_edit_continue"
)

# Embedded-subproject namespace derivation. An outer
# project(Outer) embeds an inner project(Inner) that calls cpp_library() under its own
# Source/Core tree. The alias and IDE folder must be derived from the enclosing project
# (Inner::Core::InnerLib, folder "Inner/Core"), not the top-level CMAKE_PROJECT_NAME
# (Outer). A FATAL_ERROR in any assertion fails the test.
add_test(
  NAME cpp_target_embedded_subproject
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_embedded_subproject"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_embedded_subproject"
)

# BUILD_TESTING opt-out and include-time side effects.
# cpp_test.cmake used to call enable_testing() at module-include time (directory-scoped,
# so tests were dropped when Targets was first included from a subdirectory) and ignored
# the standard CTest BUILD_TESTING option. With BUILD_TESTING=OFF, cpp_test() must create
# no target and acquire no Google Test; and a bare include(Targets) must not enable
# testing as a side effect. Each scenario prints a sentinel on success.
add_test(
  NAME cpp_test_build_testing_off
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=off
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_build_testing"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_build_testing_off"
)
set_tests_properties(cpp_test_build_testing_off PROPERTIES
  PASS_REGULAR_EXPRESSION "BUILD_TESTING_OFF_OK")

add_test(
  NAME cpp_test_no_enable_testing_side_effect
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=no_side_effect
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_build_testing"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_build_testing_no_side_effect"
)
set_tests_properties(cpp_test_no_enable_testing_side_effect PROPERTIES
  PASS_REGULAR_EXPRESSION "NO_SIDE_EFFECT_OK")

# A missing framework must fail locally without downloading source.
add_test(
  NAME cpp_test_install_gtest_hygiene
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_install_gtest"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_install_gtest"
)
set_tests_properties(cpp_test_install_gtest_hygiene PROPERTIES
  PASS_REGULAR_EXPRESSION "cpp_test requires a provisioned GTest package")

# What cpp_target applies to a header-only library. It is a compiled target like any other,
# so the settings that describe a compile step or a built artifact all mean something on it:
# "apply" covers the ones that reach the target itself, "private_applies" the PRIVATE
# usage-requirements that reach its own compile step without leaking to consumers. Neither
# sets PASS_REGULAR_EXPRESSION, so the exit code decides: any FATAL_ERROR assertion in the
# scenario fails the test.
add_test(
  NAME cpp_target_header_only_apply
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=apply
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_header_only_semantics"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_header_only_semantics_apply"
)

add_test(
  NAME cpp_target_header_only_private_applies
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=private_applies
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_header_only_semantics"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_header_only_semantics_private"
)

# Library linkage selection. STATIC and SHARED are
# mutually exclusive; passing both used to silently build SHARED instead of erroring
# (executables already rejected the same contradiction). The "conflict" scenario passes
# iff the FATAL_ERROR is emitted; the "shared" and "default" scenarios assert the
# preserved behavior (SHARED -> SHARED_LIBRARY, no flag -> STATIC_LIBRARY) and halt with a
# sentinel the harness matches.
add_test(
  NAME cpp_library_static_shared_conflict
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=conflict
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_conflict"
)
set_tests_properties(cpp_library_static_shared_conflict PROPERTIES
  PASS_REGULAR_EXPRESSION "STATIC and SHARED cannot both be specified")

add_test(
  NAME cpp_library_shared_type
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=shared
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_shared"
)
set_tests_properties(cpp_library_shared_type PROPERTIES
  PASS_REGULAR_EXPRESSION "SHARED_OK")

add_test(
  NAME cpp_library_default_type
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=default
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_default"
)
set_tests_properties(cpp_library_default_type PROPERTIES
  PASS_REGULAR_EXPRESSION "DEFAULT_OK")

# A translation unit under SOURCES PUBLIC. PUBLIC says where an entry resolves and that
# consumers see it; it never meant the file is left out of the build.
add_test(
  NAME cpp_library_public_translation_unit
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=public_translation_unit
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_public_translation_unit"
)
set_tests_properties(cpp_library_public_translation_unit PROPERTIES
  PASS_REGULAR_EXPRESSION "PUBLIC_TU_OK"
  FAIL_REGULAR_EXPRESSION "public_translation_unit:")

# SHARED on a header-only library. Nothing about having no translation unit of its own makes
# a library's linkage contradictory, so the rule does not second-guess the request: it builds
# the placeholder TU into a shared library. What that library exports is the caller's problem
# (on Windows, a library exporting nothing produces no import library for consumers to link).
add_test(
  NAME cpp_library_shared_header_only_type
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=shared_header_only
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_shared_header_only"
)
set_tests_properties(cpp_library_shared_header_only_type PROPERTIES
  PASS_REGULAR_EXPRESSION "SHARED_HEADER_ONLY_OK"
  FAIL_REGULAR_EXPRESSION "shared_header_only:")

# Whether a library is given the placeholder TU, under the PUBLIC/PRIVATE spelling. The decision is made on whether any PRIVATE entry is a translation unit, so these two
# calls differ in one private file: one is given the placeholder and one must not be. Each
# scenario names itself in its assertions ("grouped_header_only: ...") but not in its halt, so
# the FAIL expression tells a tripped assertion from the halt the PASS expression looks for.
add_test(
  NAME cpp_library_grouped_header_only_type
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=grouped_header_only
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_grouped_header_only"
)
set_tests_properties(cpp_library_grouped_header_only_type PROPERTIES
  PASS_REGULAR_EXPRESSION "GROUPED_HEADER_ONLY_OK"
  FAIL_REGULAR_EXPRESSION "grouped_header_only:")

add_test(
  NAME cpp_library_grouped_static_type
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=grouped_static
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_type"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_type_grouped_static"
)
set_tests_properties(cpp_library_grouped_static_type PROPERTIES
  PASS_REGULAR_EXPRESSION "GROUPED_STATIC_OK"
  FAIL_REGULAR_EXPRESSION "grouped_static:")

# cpp_test() FOLDER/PROPERTIES robustness. cpp_test() used
# to re-parse only TARGET/FOLDER/WORKING_DIRECTORY over the full argument list, naming none
# of the multi-value keywords, so tokens were mis-associated by argument order and the
# default-folder decision used a truthiness check that broke on falsey-but-valid folder
# names. cpp_test() now parses the full cpp_target signature and delegates FOLDER/PROPERTIES
# to cpp_target. Each scenario places FOLDER/PROPERTIES after a multi-value list (the
# previously-broken ordering) and asserts the resulting target properties; the sentinel is
# matched by PASS_REGULAR_EXPRESSION and any FATAL_ERROR assertion fails the test.
add_test(
  NAME cpp_test_default_folder
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=default_folder
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_folder"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_folder_default"
)
set_tests_properties(cpp_test_default_folder PROPERTIES
  PASS_REGULAR_EXPRESSION "DEFAULT_FOLDER_OK")

add_test(
  NAME cpp_test_falsey_folder
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=falsey_folder
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_folder"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_folder_falsey"
)
set_tests_properties(cpp_test_falsey_folder PROPERTIES
  PASS_REGULAR_EXPRESSION "FALSEY_FOLDER_OK")

add_test(
  NAME cpp_test_explicit_folder
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=explicit_folder
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_folder"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_folder_explicit"
)
set_tests_properties(cpp_test_explicit_folder PROPERTIES
  PASS_REGULAR_EXPRESSION "EXPLICIT_FOLDER_OK")

# Install/export rule generation. cpp_library(... INSTALL
# EXPORT ...) must make the target export-safe (public include dirs wrapped in
# BUILD/INSTALL_INTERFACE) and generate the install(TARGETS)/install(EXPORT)/package-config
# rules. Configuring runs the generate step too, so CMake validates the emitted
# install(EXPORT) at generate time; a leaked source path would make generation fail. The
# exit code decides: any FATAL_ERROR (from the project's assertions or from generation)
# fails the test. The full install -> find_package -> link -> run round trip is exercised
# by the install-export CI job against tests/consume_install.
add_test(
  NAME cpp_library_install_export
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_install_export"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_install_export"
)

# SHARED-library export ergonomics. EXPORT_HEADER must wire
# up GenerateExportHeader (visibility presets + the generated header's dir on the PUBLIC
# include path); WINDOWS_EXPORT_ALL_SYMBOLS must set the matching target property; the two
# strategies together, or either on an executable, must FATAL_ERROR. Each positive scenario
# asserts target properties and halts before generation with a sentinel; the negative
# scenarios pass iff the diagnostic is emitted. CXX is enabled (GenerateExportHeader probes
# the compiler), so these run where a C++ toolchain is available.
add_test(
  NAME cpp_library_export_header
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=export_header
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_export_header"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_export_header_header"
)
set_tests_properties(cpp_library_export_header PROPERTIES
  PASS_REGULAR_EXPRESSION "EXPORT_HEADER_OK")

add_test(
  NAME cpp_library_export_all_symbols
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=export_all_symbols
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_export_header"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_export_header_all"
)
set_tests_properties(cpp_library_export_all_symbols PROPERTIES
  PASS_REGULAR_EXPRESSION "EXPORT_ALL_OK")

add_test(
  NAME cpp_library_export_conflict
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=conflict
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_export_header"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_export_header_conflict"
)
set_tests_properties(cpp_library_export_conflict PROPERTIES
  PASS_REGULAR_EXPRESSION "mutually[ \t\r\n]+exclusive")

add_test(
  NAME cpp_library_export_on_executable
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=on_executable
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_export_header"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_export_header_on_exe"
)
set_tests_properties(cpp_library_export_on_executable PROPERTIES
  PASS_REGULAR_EXPRESSION "apply only to[ \t\r\n]+libraries")

# Opt-in toolchain hygiene: WARNINGS / WERROR / SANITIZERS / LTO. Each knob is
# OFF by default and, when opted into, injects compiler-gated flags (via CXX_COMPILER_ID
# generator expressions) into COMPILE_OPTIONS/LINK_OPTIONS or sets the
# INTERPROCEDURAL_OPTIMIZATION property. Each scenario asserts the expected result and halts
# before generation with a sentinel matched by PASS_REGULAR_EXPRESSION; the negative
# scenarios pass iff the expected diagnostic is emitted. The "default" scenario proves no
# knob changes an opt-out target.
add_test(
  NAME cpp_target_hygiene_default
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=default
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_default"
)
set_tests_properties(cpp_target_hygiene_default PROPERTIES
  PASS_REGULAR_EXPRESSION "DEFAULT_OK")

add_test(
  NAME cpp_target_hygiene_warnings_strict
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=warnings_strict
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_warnings_strict"
)
set_tests_properties(cpp_target_hygiene_warnings_strict PROPERTIES
  PASS_REGULAR_EXPRESSION "WARNINGS_STRICT_OK")

add_test(
  NAME cpp_target_hygiene_warnings_off
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=warnings_off
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_warnings_off"
)
set_tests_properties(cpp_target_hygiene_warnings_off PROPERTIES
  PASS_REGULAR_EXPRESSION "WARNINGS_OFF_OK")

add_test(
  NAME cpp_target_hygiene_warnings_invalid
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=warnings_invalid
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_warnings_invalid"
)
set_tests_properties(cpp_target_hygiene_warnings_invalid PROPERTIES
  PASS_REGULAR_EXPRESSION "is not a valid level")

add_test(
  NAME cpp_target_hygiene_werror
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=werror
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_werror"
)
set_tests_properties(cpp_target_hygiene_werror PROPERTIES
  PASS_REGULAR_EXPRESSION "WERROR_OK")

add_test(
  NAME cpp_target_hygiene_sanitizers
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=sanitizers
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_sanitizers"
)
set_tests_properties(cpp_target_hygiene_sanitizers PROPERTIES
  PASS_REGULAR_EXPRESSION "SANITIZERS_OK")

# LTO enables CXX (check_ipo_supported probes the compiler), so this scenario needs a C++
# toolchain like the MSVC-flags test. It asserts the property is ON when IPO is supported
# and skipped otherwise, so it is robust across toolchains.
add_test(
  NAME cpp_target_hygiene_lto
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=lto
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_lto"
)
set_tests_properties(cpp_target_hygiene_lto PROPERTIES
  PASS_REGULAR_EXPRESSION "LTO_OK")

# A header-only library compiles the placeholder TU, so the hygiene knobs describe a compile
# step it really has and must land on it.
add_test(
  NAME cpp_target_hygiene_header_only
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=header_only
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_header_only"
)
set_tests_properties(cpp_target_hygiene_header_only PROPERTIES
  PASS_REGULAR_EXPRESSION "HYGIENE_HEADER_ONLY_OK"
  FAIL_REGULAR_EXPRESSION "header_only:")

add_test(NAME cpp_target_hygiene_clang_cl COMMAND "${CMAKE_COMMAND}" -DSCENARIO=clang_cl
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_hygiene"
  -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_hygiene_clang_cl")
set_tests_properties(cpp_target_hygiene_clang_cl PROPERTIES
  PASS_REGULAR_EXPRESSION "With clang-cl, CMake.*That was one warning"
  FAIL_REGULAR_EXPRESSION "ACCEPTED;With clang-cl.*With clang-cl")

# protobuf_cpp_library / grpc_cpp_library codegen rules. These configure-mode
# scenarios run with NO protoc or gRPC plugin installed (CI has neither), so they never
# invoke code generation. Argument validation (missing TARGET/PROTOS, unknown keyword) and
# the point-of-use "tool not found" diagnostics pass iff the expected FATAL_ERROR is emitted.
# The "wiring" scenarios fake protoc/plugin discovery via the executable variables, assert
# the resulting custom-command wiring and target shape, and halt before generation with a
# sentinel. The real end-to-end codegen path is exercised by the guarded
# examples/codegen_protobuf example when protobuf is available.
add_test(
  NAME protobuf_cpp_library_missing_target
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=missing_target
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_missing_target"
)
set_tests_properties(protobuf_cpp_library_missing_target PROPERTIES
  PASS_REGULAR_EXPRESSION "TARGET must be provided")

add_test(
  NAME protobuf_cpp_library_missing_protos
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=missing_protos
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_missing_protos"
)
set_tests_properties(protobuf_cpp_library_missing_protos PROPERTIES
  PASS_REGULAR_EXPRESSION "PROTOS must be provided")

add_test(
  NAME protobuf_cpp_library_unknown_arg
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=unknown_arg
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_unknown_arg"
)
set_tests_properties(protobuf_cpp_library_unknown_arg PROPERTIES
  PASS_REGULAR_EXPRESSION "unrecognized argument")

add_test(
  NAME protobuf_cpp_library_no_protoc
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=no_protoc
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_no_protoc"
)
set_tests_properties(protobuf_cpp_library_no_protoc PROPERTIES
  PASS_REGULAR_EXPRESSION "protoc not found")

add_test(
  NAME grpc_cpp_library_no_plugin
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=no_grpc_plugin
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_no_grpc_plugin"
)
set_tests_properties(grpc_cpp_library_no_plugin PROPERTIES
  PASS_REGULAR_EXPRESSION "grpc_cpp_plugin not found")

add_test(
  NAME protobuf_cpp_library_wiring
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=wiring
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_wiring"
)
set_tests_properties(protobuf_cpp_library_wiring PROPERTIES
  PASS_REGULAR_EXPRESSION "WIRING_OK")

add_test(
  NAME grpc_cpp_library_wiring
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=grpc_wiring
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/protobuf_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/protobuf_cpp_library_grpc_wiring"
)
set_tests_properties(grpc_cpp_library_wiring PROPERTIES
  PASS_REGULAR_EXPRESSION "GRPC_WIRING_OK")

# flatbuffer_cpp_library source grouping robustness. Like
# cpp_target, the rule fed generated headers, schema sources, and binary schemas
# straight to source_group(TREE ...), which SEND_ERRORs on any file outside its root -- so a
# schema resolving out of SCHEMA_ROOT_DIR (out-of-source build tree or a `..`-relative schema)
# failed configuration. flatc is faked with CMAKE_COMMAND (CI has no FlatBuffers toolchain), the
# schema is written into the build tree so all three source groups see out-of-root files, and a
# clean configure (exit 0) proves those files are grouped flat instead of aborting. No
# PASS_REGULAR_EXPRESSION: the underlying error is a non-fatal SEND_ERROR, so only the exit code
# is trustworthy (mirroring cpp_target_source_group_out_of_root above).
add_test(
  NAME flatbuffer_cpp_library_source_group_out_of_root
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/flatbuffer_cpp_library"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/flatbuffer_cpp_library_source_group_out_of_root"
)

# Per-target COPTS / LINKOPTS and the DATA attribute. COPTS/LINKOPTS carry
# PUBLIC/PRIVATE visibility and the same platform buckets as DEFINITIONS and must land in
# COMPILE_OPTIONS/LINK_OPTIONS (PUBLIC also in the INTERFACE_* variants) with platform
# filtering; DATA must configure its staging cleanly for a file and a directory.
# All three reach a header-only library too. Each positive scenario asserts the result and
# halts before generation with a sentinel matched by PASS_REGULAR_EXPRESSION; the runtime DATA
# staging is proven end-to-end by the examples/data_files example in CI.
add_test(
  NAME cpp_target_copts
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=copts
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_copts"
)
set_tests_properties(cpp_target_copts PROPERTIES
  PASS_REGULAR_EXPRESSION "COPTS_OK")

add_test(
  NAME cpp_target_linkopts
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=linkopts
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_linkopts"
)
set_tests_properties(cpp_target_linkopts PROPERTIES
  PASS_REGULAR_EXPRESSION "LINKOPTS_OK")

add_test(
  NAME cpp_target_properties
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=properties
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_properties"
)
set_tests_properties(cpp_target_properties PROPERTIES
  PASS_REGULAR_EXPRESSION "PROPERTIES_OK")

add_test(
  NAME cpp_target_empty_values
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=empty_values
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_empty_values"
)
set_tests_properties(cpp_target_empty_values PROPERTIES
  PASS_REGULAR_EXPRESSION "EMPTY_VALUES_OK")

add_test(
  NAME cpp_target_property_without_value
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=property_without_value
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_property_without_value"
)
set_tests_properties(cpp_target_property_without_value PROPERTIES
  PASS_REGULAR_EXPRESSION "has PREFIX under PROPERTIES[ \n]+without a value")

add_test(
  NAME cpp_target_data_stage
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=data_stage
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_data_stage"
)
set_tests_properties(cpp_target_data_stage PROPERTIES
  PASS_REGULAR_EXPRESSION "DATA_STAGE_OK")

add_test(
  NAME cpp_target_options_header_only
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=header_only
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_options"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_options_header_only"
)
set_tests_properties(cpp_target_options_header_only PROPERTIES
  PASS_REGULAR_EXPRESSION "OPTS_HEADER_ONLY_OK"
  FAIL_REGULAR_EXPRESSION "header_only:")

# cpp_test() Bazel-parity test attributes: SIZE / TIMEOUT / LABELS / ARGS / DATA.
# These are applied to the CTest tests gtest_discover_tests registers; since discovery is a
# build-time step, the scenarios stub gtest_discover_tests to capture the exact arguments
# cpp_test passes it and assert the wiring (TIMEOUT from TIMEOUT/SIZE, LABELS, EXTRA_ARGS from
# ARGS, and the DATA-driven working directory). Each positive scenario halts with a sentinel
# matched by PASS_REGULAR_EXPRESSION; bad_size passes iff the invalid-size diagnostic fires.
add_test(
  NAME cpp_test_timeout
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=timeout
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_timeout"
)
set_tests_properties(cpp_test_timeout PROPERTIES
  PASS_REGULAR_EXPRESSION "TIMEOUT_OK")

add_test(
  NAME cpp_test_size
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=size
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_size"
)
set_tests_properties(cpp_test_size PROPERTIES
  PASS_REGULAR_EXPRESSION "SIZE_OK")

add_test(
  NAME cpp_test_size_override
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=size_override
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_size_override"
)
set_tests_properties(cpp_test_size_override PROPERTIES
  PASS_REGULAR_EXPRESSION "SIZE_OVERRIDE_OK")

add_test(
  NAME cpp_test_labels
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=labels
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_labels"
)
set_tests_properties(cpp_test_labels PROPERTIES
  PASS_REGULAR_EXPRESSION "LABELS_OK")

add_test(
  NAME cpp_test_args
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=args
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_args"
)
set_tests_properties(cpp_test_args PROPERTIES
  PASS_REGULAR_EXPRESSION "ARGS_OK")

add_test(
  NAME cpp_test_data_workdir
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=data_workdir
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_data_workdir"
)
set_tests_properties(cpp_test_data_workdir PROPERTIES
  PASS_REGULAR_EXPRESSION "DATA_WORKDIR_OK")

add_test(
  NAME cpp_test_arg_order
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=arg_order
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_arg_order"
)
set_tests_properties(cpp_test_arg_order PROPERTIES
  PASS_REGULAR_EXPRESSION "ARG_ORDER_OK")

add_test(
  NAME cpp_test_bad_size
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=bad_size
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_bad_size"
)
set_tests_properties(cpp_test_bad_size PROPERTIES
  PASS_REGULAR_EXPRESSION "is not a valid size")

# Empty-suite guard. A cpp_test whose binary registers zero GoogleTest cases must
# make `ctest` fail rather than silently pass. Because discovery is a build-time step, cpp_test
# emits the zero-count check into the generated CTest include file that CTest runs at test time;
# the "no_tests_guard" scenario asserts that file registers an always-failing test (its
# EXISTENCE, so CI stays green), and "allow_no_tests" asserts ALLOW_NO_TESTS suppresses the guard
# while still applying per-test properties. Each halts with a sentinel matched below.
add_test(
  NAME cpp_test_no_tests_guard
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=no_tests_guard
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_no_tests_guard"
)
set_tests_properties(cpp_test_no_tests_guard PROPERTIES
  PASS_REGULAR_EXPRESSION "NO_TESTS_GUARD_OK")

add_test(
  NAME cpp_test_allow_no_tests
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=allow_no_tests
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_attributes"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_attributes_allow_no_tests"
)
set_tests_properties(cpp_test_allow_no_tests PROPERTIES
  PASS_REGULAR_EXPRESSION "ALLOW_NO_TESTS_OK")

# Multi-directory Google Test visibility. Lazy GTest
# acquisition runs once per configure behind a global run-once guard, but the plain
# find_package(GTest) it used created a directory-scoped GTest::gtest_main imported target. Any
# cpp_test() in a directory OTHER than the one that first acquired GTest then failed at GENERATE
# time with "links to GTest::gtest_main but the target was not found". This project
# add_subdirectory's two sibling directories, each defining a cpp_test; a plain configure runs
# the generate step too, so exit 0 proves both directories can link the now globally-promoted
# GTest::gtest_main. A fake FindGTest supplies non-global imported GTest targets (no network, no
# real Google Test); the exit code decides, so no PASS_REGULAR_EXPRESSION. LANGUAGES CXX is
# needed to reproduce the real link path and is covered by each CI runner's default compiler --
# the project only configures and generates, it is never built.
add_test(
  NAME cpp_test_multidir_gtest_visibility
  COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_test_multidir"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_test_multidir"
)

# C++20 module-scanning suppression. cpp_target defaults to C++23, which under CMP0155 NEW makes
# CMake dependency-scan every translation unit for module imports; Targets can declare no module
# interface unit, so that scan never finds one. The fixture needs CMP0155 to be NEW, so it
# declares cmake_minimum_required(VERSION 3.28) and these tests are registered only when the
# CMake running them is that new -- on an older one the inner configure would abort before
# reaching a single assertion.
#
# The default scenario asserts CXX_SCAN_FOR_MODULES reads back OFF on a cpp_library and a
# cpp_binary and then configures and generates to the end, so the exit code decides. The two
# override scenarios assert that asking for scanning wins -- project-wide via
# TARGETS_SCAN_FOR_MODULES (which leaves the property unset for CMP0155 to decide) and via
# CMake's own CMAKE_CXX_SCAN_FOR_MODULES variable (which sets it). Both halt before generation
# with the sentinel matched below, because whether CMake can then actually scan depends on the
# generator.
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.28)
  add_test(
    NAME cpp_target_scan_for_modules_default
    COMMAND "${CMAKE_COMMAND}"
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_scan_for_modules"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_scan_for_modules_default"
  )

  add_test(
    NAME cpp_target_scan_for_modules_opt_in
    COMMAND "${CMAKE_COMMAND}"
      -DTARGETS_SCAN_FOR_MODULES=ON
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_scan_for_modules"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_scan_for_modules_opt_in"
  )
  set_tests_properties(cpp_target_scan_for_modules_opt_in PROPERTIES
    PASS_REGULAR_EXPRESSION "SCAN_FOR_MODULES_OVERRIDE_OK")

  add_test(
    NAME cpp_target_scan_for_modules_cmake_variable
    COMMAND "${CMAKE_COMMAND}"
      -DCMAKE_CXX_SCAN_FOR_MODULES=ON
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_scan_for_modules"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_scan_for_modules_cmake_variable"
  )
  set_tests_properties(cpp_target_scan_for_modules_cmake_variable PROPERTIES
    PASS_REGULAR_EXPRESSION "SCAN_FOR_MODULES_OVERRIDE_OK")
endif()

# targets_enable_compiler_cache(). The rule must refuse to claim success where a compiler
# launcher would be dropped, and must carry the ccache settings that make cross-checkout hits
# possible in the build rules rather than the ambient environment.
#
# The scenarios up to the Ninja search are generator-independent: a missing cache binary is
# resolved before any generator question is asked, and a misspelled keyword never gets that
# far. Each pairs its PASS expression with a FAIL expression, because a PASS expression alone
# makes CTest ignore the exit code -- and a rule that merely warned where it should have
# failed would still print the wording the PASS expression looks for.
add_test(
  NAME compiler_cache_required_missing
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=required_missing
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_required_missing"
)
set_tests_properties(compiler_cache_required_missing PROPERTIES
  PASS_REGULAR_EXPRESSION "REQUIRED,[ \t\r\n]+but[ \t\r\n]+no[ \t\r\n]+compiler[ \t\r\n]+cache"
  FAIL_REGULAR_EXPRESSION "did[ \t\r\n]+not[ \t\r\n]+fail")

# The same missing binary without REQUIRED must configure and generate to the end with the
# launchers left unset, so the exit code decides -- and it can only decide while no PASS
# expression is attached, which is why the warning that same run prints is asserted by the
# separate test below instead of here.
add_test(
  NAME compiler_cache_optional_missing
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=optional_missing
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_optional_missing"
)

# The PASS expression matches CMake's own "CMake Warning at ... compiler_cache.cmake" banner
# rather than the message text, because the text alone would match just as well if the rule
# were demoted to a STATUS message. Spelling out the "at" excludes the "CMake Warning (dev)
# at" banner an AUTHOR_WARNING would print, which -Wno-dev suppresses entirely.
add_test(
  NAME compiler_cache_optional_missing_warns
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=optional_missing
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_optional_missing_warns"
)
set_tests_properties(compiler_cache_optional_missing_warns PROPERTIES
  PASS_REGULAR_EXPRESSION "CMake[ \t]+Warning[ \t]+at[^\n]*compiler_cache[.]cmake"
  FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error")

# Declining must clear only what this rule wired in. A launcher the project set for itself
# has to survive, or enabling the rule would disarm a distcc setup on any machine without
# ccache installed.
add_test(
  NAME compiler_cache_foreign_launcher_kept
  COMMAND "${CMAKE_COMMAND}"
    "-DCMAKE_CXX_COMPILER_LAUNCHER=${CMAKE_COMMAND}"
    -DSCENARIO=foreign_launcher_kept
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_foreign_launcher_kept"
)

add_test(
  NAME compiler_cache_unknown_arg
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=unknown_arg
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_unknown_arg"
)
set_tests_properties(compiler_cache_unknown_arg PROPERTIES
  PASS_REGULAR_EXPRESSION "unrecognized[ \t\r\n]+argument"
  FAIL_REGULAR_EXPRESSION "was[ \t\r\n]+accepted")

# Only the Makefile generators and Ninja run a compiler launcher, so the scenarios that
# assert one was set have to name such a generator instead of inheriting the default -- on
# Windows the default is Visual Studio, which the rule deliberately refuses. Visual Studio
# ships a Ninja that is not on PATH, and CMAKE_GENERATOR_INSTANCE points at the installation
# whenever the outer build uses a Visual Studio generator; in CI, lukka/get-cmake installs
# Ninja alongside CMake on all three runners. Without a Ninja none of the scenarios below can
# be expressed, and none are registered.
find_program(TARGETS_TEST_NINJA
  NAMES ninja ninja-build
  HINTS "${CMAKE_GENERATOR_INSTANCE}/Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja"
  DOC "Ninja used by the compiler-cache tests to get a launcher-running generator")
if(TARGETS_TEST_NINJA)
  add_test(
    NAME compiler_cache_launcher_set
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=launcher_set
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_launcher_set"
  )

  add_test(
    NAME compiler_cache_base_dir
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=base_dir
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_base_dir"
  )

  # A launcher wired into a build tree outlives the configure that wired it, so a later
  # configure of the same tree that finds no cache binary must drop it rather than leave the
  # build pointing at a program that may no longer exist. These two share one build tree and
  # are ordered by the fixture: the first wires a launcher in, the second asks for a program
  # that does not exist and asserts nothing survived.
  add_test(
    NAME compiler_cache_stale_seed
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=launcher_set
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_stale"
  )
  set_tests_properties(compiler_cache_stale_seed PROPERTIES
    FIXTURES_SETUP compiler_cache_stale)

  add_test(
    NAME compiler_cache_stale_cleared
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=optional_missing
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_stale"
  )
  set_tests_properties(compiler_cache_stale_cleared PROPERTIES
    FIXTURES_REQUIRED compiler_cache_stale)

  # Registered only where case-insensitive paths make a BASE_DIR case mismatch possible; the
  # exit code decides.
  if(WIN32)
    add_test(
      NAME compiler_cache_base_dir_case_normalized
      COMMAND "${CMAKE_COMMAND}"
        -G Ninja
        "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
        -DSCENARIO=base_dir_case_normalized
        -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
        -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_base_dir_case_normalized"
    )
  endif()

  # The two ways a cache can be wired in and still never hit, which the rule warns about
  # rather than leaving silent: a BASE_DIR the sources are not under, and sccache, whose checkouts
  # share no entries. Both keep the launcher -- the cost is hits, not
  # correctness -- so the PASS expression proves the warning fired and the FAIL expression
  # keeps a tripped assertion from hiding behind it.
  add_test(
    NAME compiler_cache_base_dir_outside
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=base_dir_outside
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_base_dir_outside"
  )
  set_tests_properties(compiler_cache_base_dir_outside PROPERTIES
    PASS_REGULAR_EXPRESSION "is[ \t\r\n]+not[ \t\r\n]+a[ \t\r\n]+prefix[ \t\r\n]+of[ \t\r\n]+the[ \t\r\n]+source"
    FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error")

  add_test(
    NAME compiler_cache_base_dir_sibling_prefix
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=base_dir_sibling_prefix
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_base_dir_sibling_prefix"
  )
  set_tests_properties(compiler_cache_base_dir_sibling_prefix PROPERTIES
    PASS_REGULAR_EXPRESSION "is[ \t\r\n]+not[ \t\r\n]+a[ \t\r\n]+prefix[ \t\r\n]+of[ \t\r\n]+the[ \t\r\n]+source"
    FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error")

  add_test(
    NAME compiler_cache_sccache_message
    COMMAND "${CMAKE_COMMAND}"
      -G Ninja
      "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DSCENARIO=sccache_message
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_sccache_message"
  )
  set_tests_properties(compiler_cache_sccache_message PROPERTIES
    PASS_REGULAR_EXPRESSION "share[ \t\r\n]+no[ \t\r\n]+entries[ \t\r\n]+of[ \t\r\n]+sccache"
    FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error")

  foreach(scenario versions sccache search precompiled namespace layouts modes embedded former
      default_base_dir no_compiler)
    add_test(NAME compiler_cache_${scenario} COMMAND "${CMAKE_COMMAND}"
      -G Ninja "-DCMAKE_MAKE_PROGRAM=${TARGETS_TEST_NINJA}" -DSCENARIO=${scenario}
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_${scenario}")
  endforeach()
endif()

# The compiler-cache tests above assert that a launcher was wired; this one compiles, which
# is the only way to tell a cache that hits from a launcher a generator accepted and dropped.
#
# Registered unconditionally: a machine lacking ccache, Ninja, or a developer environment
# gets a skip, which is visible in the CTest report, where a test omitted at configure time
# is not. The script's assertions are all FATAL_ERROR, so the exit code decides -- a
# PASS_REGULAR_EXPRESSION here would make CTest ignore that exit code.
foreach(variant "inside inside Debug OFF" "beside beside RelWithDebInfo OFF"
    "reproducible inside RelWithDebInfo ON")
  separate_arguments(variant)
  list(GET variant 0 name)
  list(GET variant 1 layout)
  list(GET variant 2 config)
  list(GET variant 3 reproducible)
  add_test(
    NAME compiler_cache_cross_checkout_${name}
    COMMAND "${CMAKE_COMMAND}"
      "-DTARGETS_CMAKE_DIR=${CMAKE_CURRENT_LIST_DIR}/../cmake"
      "-DFIXTURE_DIR=${CMAKE_CURRENT_LIST_DIR}/integration/cache_cross_checkout/fixture"
      "-DSHARED_INCLUDE_SRC=${CMAKE_CURRENT_LIST_DIR}/integration/cache_cross_checkout/shared_include"
      "-DWORK_DIR=${CMAKE_CURRENT_BINARY_DIR}/integration/cache_cross_checkout_${name}"
      -DTEST_GENERATOR=Ninja
      "-DTEST_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
      -DLAYOUT=${layout}
      -DCONFIG=${config}
      -DREPRODUCIBLE=${reproducible}
      -P "${CMAKE_CURRENT_LIST_DIR}/integration/cache_cross_checkout/cross_checkout.cmake"
  )
  set_tests_properties(compiler_cache_cross_checkout_${name} PROPERTIES
    SKIP_REGULAR_EXPRESSION "TARGETS_TEST_SKIP")
endforeach()

foreach(cache ccache sccache)
  add_test(NAME compiler_cache_edits_${cache} COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
    "-DWORK_DIR=${CMAKE_CURRENT_BINARY_DIR}/edits_${cache}" -DCACHE=${cache}
    -DTEST_GENERATOR=Ninja "-DTEST_MAKE_PROGRAM=${TARGETS_TEST_NINJA}"
    -P "${CMAKE_CURRENT_LIST_DIR}/integration/cache_edits/run.cmake")
  set_tests_properties(compiler_cache_edits_${cache} PROPERTIES
    SKIP_REGULAR_EXPRESSION "TARGETS_TEST_SKIP")
endforeach()

# The guard itself, against a real Visual Studio generator rather than a simulated one. The
# outer generator is reused because it is the Visual Studio known to be installed.
if(CMAKE_GENERATOR MATCHES "Visual Studio")
  add_test(
    NAME compiler_cache_generator_guard
    COMMAND "${CMAKE_COMMAND}"
      -G "${CMAKE_GENERATOR}"
      -DSCENARIO=generator_guard
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/compiler_cache"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/compiler_cache_generator_guard"
  )
  set_tests_properties(compiler_cache_generator_guard PROPERTIES
    PASS_REGULAR_EXPRESSION "ignores[ \t\r\n]+compiler[ \t\r\n]+launchers"
    FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error")
endif()

# MSVC Debug debug-information format. A compile cache rejects a translation unit whose debug
# info lands in a shared .pdb (/Zi, /ZI), so a configured compiler launcher has to move Debug
# to the embedded format (/Z7) -- and has to leave the edit-and-continue behavior alone where
# no launcher is configured. Every assertion is a FATAL_ERROR, so the exit code decides and
# no scenario needs a PASS expression that would make CTest ignore it. The scenarios run on
# every toolchain: off MSVC they assert none of these flags leaked there.
add_test(
  NAME cpp_target_debug_format_no_launcher
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=no_launcher
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_no_launcher"
)

# CMP0141 left OLD, so CMake puts the debug format in the flags of the directory, where it has
# to be replaced. The stripped variant removes it first, and must not get it back.
add_test(
  NAME cpp_target_debug_format_launcher_flags
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=launcher_flags
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_flags"
)

add_test(
  NAME cpp_target_debug_format_launcher_flags_stripped
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=launcher_flags_stripped
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_flags_stripped"
)

# The scenarios that need CMP0141 NEW, where MSVC_DEBUG_INFORMATION_FORMAT is the route.
# Registered only when the CMake running them knows that policy, since the fixture sets it
# explicitly. Besides the property itself they pin the two ways the override stands down: a
# format the project named for itself is kept, while TARGETS_MSVC_EDIT_AND_CONTINUE=OFF is
# not an opt-out, having only ever governed /ZI.
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.25)
  foreach(scenario property user_format)
    add_test(NAME cpp_target_debug_format_${scenario} COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=${scenario} -DDEBUG_FORMAT_POLICY=NEW
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_${scenario}")
  endforeach()

  add_test(
    NAME cpp_target_debug_format_launcher_property
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=launcher_property
      -DDEBUG_FORMAT_POLICY=NEW
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_property"
  )

  add_test(
    NAME cpp_target_debug_format_launcher_user_format
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=launcher_user_format
      -DDEBUG_FORMAT_POLICY=NEW
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_user_format"
  )

  add_test(
    NAME cpp_target_debug_format_launcher_edit_and_continue_off
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=launcher_edit_and_continue_off
      -DDEBUG_FORMAT_POLICY=NEW
      -DTARGETS_MSVC_EDIT_AND_CONTINUE=OFF
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_edit_and_continue_off"
  )

  # LTO under a launcher on the property route, where the format the property names is the
  # one in force and nothing is appended over it.
  add_test(
    NAME cpp_target_debug_format_launcher_lto_property
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=launcher_lto_property
      -DDEBUG_FORMAT_POLICY=NEW
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_lto_property"
  )
endif()

# /GL and /ZI cannot appear on one compile line, so one of the two has to stand down: the
# LTO target keeps interprocedural optimization and gives up edit-and-continue, while the
# library beside it keeps both of its own settings. The launcher variant pins that a compile
# cache configured on top of LTO still leaves exactly one debug format in force. Every
# assertion is a FATAL_ERROR, so the exit code decides.
add_test(
  NAME cpp_target_debug_format_lto
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=lto
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_lto"
)

add_test(
  NAME cpp_target_debug_format_launcher_lto
  COMMAND "${CMAKE_COMMAND}"
    -DSCENARIO=launcher_lto
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_debug_format"
    -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_target_debug_format_launcher_lto"
)

# A library must offer consumers something: public files, public dependencies, or public usage
# requirements. One with none of those and no translation unit of its own archives only the
# placeholder and cannot affect a consumer, so it is rejected. Object code with no exposed
# interface stays legal, so the private-translation-unit scenario pins that the rule does not
# over-reach. Each public surface is asserted on its own because each is an independent path
# to false-rejecting a working library.
#
# The rejection scenarios pair their PASS pattern with a FAIL pattern on a marker printed
# after the rule returns: a FATAL_ERROR never reaches it, so a diagnostic demoted to a
# warning fails the test instead of passing it.
foreach(_scenario inert_empty inert_private_header)
  add_test(
    NAME cpp_library_${_scenario}
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=${_scenario}
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_public_surface"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_public_surface_${_scenario}"
  )
  set_tests_properties(cpp_library_${_scenario} PROPERTIES
    PASS_REGULAR_EXPRESSION "offers consumers nothing"
    FAIL_REGULAR_EXPRESSION "REACHED_END")
endforeach()

foreach(_case
    "private_tu;PRIVATE_TU_OK"
    "public_file;PUBLIC_FILE_OK"
    "public_dependencies;PUBLIC_DEPENDENCIES_OK"
    "public_includes;PUBLIC_INCLUDES_OK"
    "public_definitions;PUBLIC_DEFINITIONS_OK"
    "public_copts;PUBLIC_COPTS_OK"
    "public_linkopts;PUBLIC_LINKOPTS_OK"
    "platform_public_file;PLATFORM_PUBLIC_FILE_OK"
    "platform_private_tu;PLATFORM_PRIVATE_TU_OK"
    "legacy_headers;LEGACY_HEADERS_OK"
    "platform_legacy_headers;PLATFORM_LEGACY_HEADERS_OK"
    "private_dependencies;PRIVATE_DEPENDENCIES_OK"
    "binary_nothing_public;BINARY_OK")
  list(GET _case 0 _scenario)
  list(GET _case 1 _marker)
  add_test(
    NAME cpp_library_${_scenario}
    COMMAND "${CMAKE_COMMAND}"
      -DSCENARIO=${_scenario}
      -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_library_public_surface"
      -B "${CMAKE_CURRENT_BINARY_DIR}/integration/cpp_library_public_surface_${_scenario}"
  )
  set_tests_properties(cpp_library_${_scenario} PROPERTIES
    PASS_REGULAR_EXPRESSION "${_marker}"
    FAIL_REGULAR_EXPRESSION "offers consumers nothing")
endforeach()

# Nothing links an executable, so its rules take plain lists and reject PUBLIC and PRIVATE. A
# library needs one of them for every value.
function(add_visibility_test name scenario pass)
  set(dir "${CMAKE_CURRENT_BINARY_DIR}/integration/visibility_${name}")
  add_test(NAME visibility_${name} COMMAND "${CMAKE_COMMAND}" "-DSCENARIO=${scenario}" ${ARGN}
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/cpp_target_visibility" -B "${dir}")
  set_tests_properties(visibility_${name} PROPERTIES PASS_REGULAR_EXPRESSION "${pass}")
endfunction()

add_visibility_test(accepted accepted VISIBILITY_OK)
set_tests_properties(visibility_accepted PROPERTIES
  FAIL_REGULAR_EXPRESSION "VISIBILITY_ASSERT;${_targets_deprecation_banner}")
add_visibility_test(headers headers VISIBILITY_OK)
set_tests_properties(visibility_headers PROPERTIES FAIL_REGULAR_EXPRESSION "VISIBILITY_ASSERT")
add_visibility_test(headers_deprecated headers
  "cpp_binary:[ \t\r\n]+'Headers'[ \t\r\n]+declares[ \t\r\n]+its[ \t\r\n]+files[ \t\r\n]+with[ \t\r\n]+HEADERS")
set_tests_properties(visibility_headers_deprecated PROPERTIES
  FAIL_REGULAR_EXPRESSION "VISIBILITY_ASSERT")

foreach(list SOURCES INCLUDES DEFINITIONS COMPILE_FEATURES COPTS LINKOPTS DEPENDENCIES
    PRECOMPILE_HEADERS)
  foreach(rule cpp_binary cpp_test)
    foreach(keyword PUBLIC PRIVATE)
      set(name ${rule}_${list}_${keyword})
      add_visibility_test(${name} keyword
        "${rule}:[ \t\r\n]+'Declared'[ \t\r\n]+lists[ \t\r\n]+${list}[ \t\r\n]+under[ \t\r\n]+${keyword}[.]"
        -DRULE=${rule} -DLIST=${list} -DKEYWORD=${keyword})
      set_tests_properties(visibility_${name} PROPERTIES FAIL_REGULAR_EXPRESSION "ACCEPTED")
    endforeach()
  endforeach()
  # A library still takes SOURCES without a keyword, as a deprecated spelling, and what it
  # precompiles is private by default.
  if(NOT list MATCHES "^(SOURCES|PRECOMPILE_HEADERS)$")
    add_visibility_test(cpp_library_${list} library
      "cpp_library:[ \t\r\n]+'Declared'[ \t\r\n]+lists[ \t\r\n]+${list}[ \t\r\n]+ahead[ \t\r\n]+of"
      -DLIST=${list})
    set_tests_properties(visibility_cpp_library_${list} PROPERTIES FAIL_REGULAR_EXPRESSION "ACCEPTED")
  endif()
endforeach()
add_visibility_test(late_keyword late_keyword
  "lists[ \t\r\n]+DEPENDENCIES[ \t\r\n]+under[ \t\r\n]+PRIVATE")
set_tests_properties(visibility_late_keyword PROPERTIES FAIL_REGULAR_EXPRESSION "ACCEPTED")
add_visibility_test(interface interface "has[ \t\r\n]+'Dependency'[ \t\r\n]+after[ \t\r\n]+INTERFACE")
set_tests_properties(visibility_interface PROPERTIES FAIL_REGULAR_EXPRESSION "ACCEPTED")

foreach(mode ON OFF)
  add_test(NAME package_roundtrip_legacy_${mode} COMMAND "${CMAKE_COMMAND}"
    "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/packages" "-Dlegacy=${mode}"
    -P "${CMAKE_CURRENT_LIST_DIR}/integration/roadmap/run.cmake")
endforeach()

set(scenarios on off)
if(NOT WIN32)
  list(APPEND scenarios sanitizers)
endif()
foreach(scenario IN LISTS scenarios)
  add_test(NAME configure_${scenario} COMMAND "${CMAKE_CTEST_COMMAND}"
    --build-and-test "${CMAKE_CURRENT_LIST_DIR}/integration/configure"
    "${CMAKE_CURRENT_BINARY_DIR}/configure_${scenario}"
    --build-generator "${CMAKE_GENERATOR}" --build-config Release
    --build-options -Dscenario=${scenario} -DCMAKE_BUILD_TYPE=Release
    --test-command "${CMAKE_CTEST_COMMAND}" -C Release --output-on-failure)
endforeach()
# Some settings have an effect on one system only. That is no reason for a warning elsewhere.
add_test(NAME configure_order COMMAND "${CMAKE_COMMAND}" -Dscenario=order
  -DTARGETS_MSVC_EDIT_AND_CONTINUE=OFF -DTARGETS_EDIT_AND_CONTINUE=OFF -DTARGETS_STAGE_RUNTIME_DLLS=OFF
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/configure"
  -B "${CMAKE_CURRENT_BINARY_DIR}/configure_order")
set_tests_properties(configure_order PROPERTIES
  PASS_REGULAR_EXPRESSION "'Fallback'[ \t\r\n]+is[ \t\r\n]+declared[ \t\r\n]+already"
  FAIL_REGULAR_EXPRESSION "CMake[ \t\r\n]+Error;not[ \t\r\n]+used")
add_test(NAME configure_cache COMMAND "${CMAKE_COMMAND}" -Dscenario=cache
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/configure"
  -B "${CMAKE_CURRENT_BINARY_DIR}/configure_cache")
# A scenario of a project in integration/ that has to stop with these words.
function(add_error_test project scenario message)
  add_test(NAME ${project}_${scenario} COMMAND "${CMAKE_COMMAND}" -Dscenario=${scenario}
    "-Drepo=${PROJECT_SOURCE_DIR}" -S "${CMAKE_CURRENT_LIST_DIR}/integration/${project}"
    -B "${CMAKE_CURRENT_BINARY_DIR}/${project}_${scenario}")
  string(REPLACE " " "[ \t\r\n]+" message "${message}")
  set_tests_properties(${project}_${scenario} PROPERTIES
    PASS_REGULAR_EXPRESSION "${message}" FAIL_REGULAR_EXPRESSION "ACCEPTED")
endfunction()
add_error_test(configure before_project "call project[(][)] first")
add_error_test(configure bad_switch "WERROR is 'sometimes'")
add_error_test(configure bad_choice "Use one of: PRE_TEST, POST_BUILD")
add_error_test(configure bad_cached_switch "TARGETS_WERROR is 'maybe' in the cache. Use ON or OFF.")
add_error_test(configure bad_cached_program "/bin/ccache' in the cache. Use one of: AUTO, REQUIRED, OFF")
add_error_test(configure bad_cache_mode
  "TARGETS_COMPILER_CACHE is 'ccache' in the cache. Use one of: AUTO, REQUIRED, OFF")
add_error_test(configure unknown "unexpected arguments: CXX_STANDRD, 20")
add_error_test(configure missing_value "missing values for CXX_STANDARD")
add_error_test(configure late_dependency "declares no target Late. Declare it above Early")
add_error_test(configure late_target_of_parent "declares no target Late. Declare it before the directories")
add_error_test(configure unknown_dependency "known/CMakeLists.txt declares no target Missing. Check the name")
# Only a warning, at the end of the directory.
add_error_test(configure in_function "does not have the settings of the call, because that is inside of a function")

add_test(NAME imports_valid COMMAND "${CMAKE_COMMAND}" -Dscenario=valid "-Drepo=${PROJECT_SOURCE_DIR}"
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/imports" -B "${CMAKE_CURRENT_BINARY_DIR}/imports_valid")
add_error_test(imports circle "A imports B/Inner: Second needs Imports::B::Inner::Middle")
add_error_test(imports unknown "there is no directory Nowhere in")
add_test(NAME environment_warning COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dgenerator=${CMAKE_GENERATOR}" "-Dcompiler=${CMAKE_CXX_COMPILER}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/environment"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/environment/run.cmake")
add_test(NAME genrule COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/genrule"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/genrule/run.cmake")
add_test(NAME genrule_details COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/genrule_details"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/genrule_details/run.cmake")
add_error_test(genrule_errors placeholder "unknown placeholder <OUTPU> under ARGUMENTS")
add_error_test(genrule_errors one_input "needs FOR_EACH, or exactly one file under INPUTS")
add_error_test(genrule_errors one_output "needs exactly one file under OUTPUTS")
add_error_test(genrule_errors stem "<STEM> under OUTPUTS, which needs FOR_EACH")
add_error_test(genrule_errors directory "files below the directory of the rule")
add_error_test(genrule_errors missing_input "nowhere.txt does not exist")
add_error_test(genrule_errors missing_script "nowhere.py does not exist")
add_error_test(genrule_errors folder_input "lists the folder")
add_error_test(genrule_errors made_folder "Name the rule that makes it instead: Folder")
add_error_test(genrule_errors semicolon "lists 'a;b.txt'. CMake cannot keep a name with a semicolon")
add_error_test(genrule_errors semicolon_output "lists 'a;b.txt' under OUTPUTS. CMake cannot keep")
add_error_test(genrule_errors library_input "Library under INPUTS, which is no file to read[.] Call Stack")
add_error_test(genrule_errors program_each
  "Program under FOR_EACH, which is no file to read. A program that the tool uses belongs under INPUTS")
add_error_test(genrule_errors custom_input
  "Custom under INPUTS, which is no file to read. List the full path of the file")
add_error_test(genrule_errors custom_data
  "Custom under DATA, which is no rule that makes files. List the full path of the file")
add_error_test(genrule_errors file_as_tool "write ./CMakeLists.txt")
add_error_test(genrule_errors other_directory "makes all of the folder [^,]+/around, but the build directory")
add_error_test(genrule_errors same_output "CMakeLists.h, and so does genrule: 'X' for")
add_error_test(genrule_errors same_output_each "CMakeLists.h, and so does genrule: 'X' for [^,]+CMakeLists.txt[.] Call Stack")
add_error_test(genrule_errors made_twice "header.h, and so does genrule: 'Header'")
add_error_test(genrule_errors made_twice_in_release "header.h, and so does genrule: 'Header'")
get_property(several GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(several)
  add_error_test(genrule_errors opposite_conditions
    "notes.txt, and so does genrule: 'ForDebug'. In a build directory with several configurations, a file needs one rule")
else()
  add_error_test(genrule_errors opposite_conditions "No other rule makes that in this configuration")
endif()
add_error_test(genrule_errors in_folder "another rule makes all of the folder")
add_error_test(genrule_errors around_file "makes all of the folder [^,]+, but another rule makes")
add_error_test(genrule_errors folder_each "OUTPUT_DIRECTORIES under FOR_EACH")
add_error_test(genrule_errors depfile_apart "uses DEPFILE without LOCAL")
add_error_test(genrule_errors depfile_untold "does not tell the tool where <DEPFILE> is")
add_error_test(genrule_errors local_cached "both LOCAL and CACHEABLE")
add_error_test(genrule_errors no_tool
  "cannot find its TOOL no-such-program. .*the project builds has to be declared before this rule")
add_error_test(genrule_errors library_tool "Library as its TOOL, which is no program")
add_error_test(genrule_errors long_tool "3 values under TOOL")
add_error_test(genrule_errors foreign_tool "needs a host tool or an emulator")
add_error_test(genrule_errors no_output "genrule requires TARGET, TOOL, and OUTPUTS")
add_error_test(genrule_errors environment "'NAME' under ENVIRONMENT")
add_error_test(genrule_errors ambiguous "write ./folder for the file")
add_error_test(genrule_errors dependency "Header under DEPENDENCIES, which makes files")
add_error_test(genrule_errors unknown_source "Headers under SOURCES, but there is no file")
add_error_test(genrule_errors unknown_data "Headers under DATA, but there is no file")
add_error_test(genrule_errors data_folder "lists the folder .*/folder under FILES. It belongs under")
add_error_test(genrule_errors data_target "there is no target Unknown so far")
add_error_test(genrule_errors library_source
  "Library under SOURCES, which is no rule that makes files. A library belongs under DEPENDENCIES")
add_error_test(genrule_errors folder_source "Folder under SOURCES, which has OUTPUT_DIRECTORIES")
foreach(kind input source header data resource file)
  add_error_test(genrule_errors conditional_${kind}
    "The rule Header is in a condition: .*put the condition around the files under its OUTPUTS")
endforeach()
add_error_test(genrule_errors language_of_library "embed_binary: 'X' is a library of C[+][+]. Add CXX to the")
add_error_test(genrule_errors language
  "Parser under SOURCES, which makes parser.c[.] .*does not use the language C[.] Add C to the LANGUAGES")
add_error_test(genrule_errors schema_rule "Header under SCHEMAS, which makes no such file")
add_error_test(genrule_errors schema_import "imports the undeclared schema .*/inner/common.proto. Declare it")
add_error_test(genrule_errors schema_misspelled "misspelled.proto imports comon.proto, which is in none of")
add_error_test(genrule_errors schema_prefix "Include b.fbs, the path below SCHEMA_ROOT_DIR")
add_error_test(genrule_errors schema_beside "Include inner/d.fbs, the path below SCHEMA_ROOT_DIR")
add_error_test(genrule_errors schema_outside "/b.fbs, which is outside of SCHEMA_ROOT_DIR")
add_error_test(genrule_errors embed_rule "Folder under FILES, which has OUTPUT_DIRECTORIES")
add_error_test(genrule_errors embed_missing "nowhere.bin does not exist")
add_error_test(genrule_errors embed_twice "which both become CMakeLists_txt. .*a NAMESPACE of its own")

add_error_test(rule_errors before_project "'Early' comes before project[(][)]. Call that first")
add_error_test(rule_errors folder "lists the folder folder under SOURCES. List its files")
add_error_test(rule_errors near_keyword "meant as the keyword COPTS. If not, write LITERAL COPT[.]")
add_error_test(rule_errors near_keyword_of_executable "which is probably meant as the keyword LINKOPTS")
add_error_test(rule_errors unknown_platform "The platforms are WINDOWS, LINUX, MACOS, ANDROID")
add_error_test(rule_errors platform_in_small_letters "The platforms are WINDOWS, LINUX, MACOS, ANDROID")
add_error_test(rule_errors bazel_label "a label of Bazel. Here it is Refused::audio::codecs::ogg")
add_error_test(rule_errors standard_of_interface "CXX_STANDARD has no effect. .* That was a warning")
add_error_test(rule_errors interface "Its SOURCES can only be PUBLIC headers")
add_error_test(rule_errors missing_data "which does not exist, and no rule before this one makes it")
add_error_test(rule_errors target_as_data "write [$]<TARGET_FILE:Tool>")
add_error_test(rule_errors data_of_objects "cannot have data. Its type is OBJECT_LIBRARY")
add_error_test(rule_errors resources_of_interface "cannot have data. Its type is INTERFACE_LIBRARY")
add_error_test(rule_errors literal "LITERAL is the last word of the list DEFINITIONS")
add_error_test(rule_errors gtest_arguments
  "argument '--gtest_shuffle;--gtest_repeat=2' under ARGS[.] A list in quotes is a single argument")
add_error_test(rule_errors gtest_condition "argument '[$]<[$]<CONFIG:Debug>:--gtest_shuffle;--gtest_repeat=2>'")
add_error_test(rule_errors gtest_and_other "argument '[$]<[$]<CONFIG:Debug>:--gtest_shuffle;mine>'")
add_error_test(rule_errors static_program "which cannot be marked STATIC or SHARED")
add_error_test(rule_errors import_elsewhere "Choose the folder with targets_configure[(]SOURCE_ROOT")
add_error_test(rule_errors no_source_root "targets_import_all: there is no directory")
add_error_test(rule_errors find_nowhere "find_targets: there is no folder")
add_error_test(rule_errors find_what "find_targets: unexpected arguments: folder")
add_error_test(rule_errors stray_switch "unexpected arguments: OFF")
add_error_test(rule_errors same_name "'Part': there is a target of that name already, in")
add_error_test(rule_errors same_name_of_rule "genrule: 'Part': there is a target of that name already")
add_test(NAME rule_details COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-DCMAKE_CTEST_COMMAND=${CMAKE_CTEST_COMMAND}" "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/rule_details"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/rule_details/run.cmake")

add_test(NAME gtest_discovery COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-DCMAKE_CTEST_COMMAND=${CMAKE_CTEST_COMMAND}" "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/gtest_discovery"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/gtest_discovery/run.cmake")

include("${PROJECT_SOURCE_DIR}/cmake/core/python.cmake")
_targets_python(python)
add_test(NAME unit_python COMMAND "${CMAKE_COMMAND}" "-Dpython=${python}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/unit_python" -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_python.cmake")

# The documentation: links, signatures and calls, and the complete examples.
add_test(NAME documentation COMMAND "${python}" -B -m unittest discover -s "${CMAKE_CURRENT_LIST_DIR}/published")
set_tests_properties(documentation PROPERTIES ENVIRONMENT "CMAKE_COMMAND=${CMAKE_COMMAND}")
add_test(NAME published_examples COMMAND "${CMAKE_COMMAND}" "-Dpython=${python}"
  "-DCMAKE_CTEST_COMMAND=${CMAKE_CTEST_COMMAND}" "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/published"
  -P "${CMAKE_CURRENT_LIST_DIR}/published/run.cmake")
add_test(NAME agent_skills COMMAND "${CMAKE_COMMAND}" "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/agent_skills"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/agent_skills/run.cmake")

add_test(NAME embedding COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/embedding"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/embedding/run.cmake")
add_test(NAME packaging COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/packaging"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/packaging/run.cmake")
add_test(NAME package_details COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/package_details"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/package_details/run.cmake")
add_test(NAME package_parts COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/package_parts"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/package_parts/run.cmake")
add_error_test(packaging_errors nothing "requires NAME, and LIBRARIES, BINARIES, FILES")
add_error_test(packaging_errors unknown_provider "Name the package under DEPENDENCIES, as in \"<package>")
add_error_test(packaging_errors misspelled_dependency
  "need Strange::think, but the project sees no target of that name. Check its spelling")
add_error_test(packaging_errors bad_dependency "invalid entry 'a[)]message[(]b' under DEPENDENCIES")
add_error_test(packaging_errors unknown_package "The packages of this build: Engine")
add_error_test(packaging_errors name "so it cannot contain /")
add_error_test(packaging_errors two_versions "has VERSION 2.1, but 2.0 in an earlier call")
add_error_test(packaging_errors two_projects "another project of this build, in .*, exports a")
add_error_test(packaging_errors split_dependency "has the entry '10' under DEPENDENCIES")
add_error_test(packaging_errors split_requirement "targets_configure has the entry '10' under")
add_error_test(packaging_errors both_ways "Core, which has INSTALL or EXPORT")
add_error_test(packaging_errors same_place "Engine has two files for share/Engine/core.cpp")
add_error_test(packaging_errors missing_file "nowhere.txt does not exist")
add_error_test(packaging_errors folder_as_file "It belongs under DIRECTORIES")
add_error_test(packaging_errors file_as_folder "It belongs under FILES")
add_error_test(packaging_errors target_as_file "Programs belong under BINARIES")
add_error_test(packaging_errors into_nothing "INTO without a folder under FILES")
add_error_test(packaging_errors into_empty "INTO without a folder under FILES. INTO [.] is the top")
add_error_test(packaging_errors into_outside "Name a folder inside the package")
add_error_test(packaging_errors into_last
  "INTO docs under FILES with no entry after it, .* That was a warning")
add_error_test(packaging_errors into_twice
  "INTO docs under FILES with no entry after it, .* That was a warning")
add_error_test(packaging_errors into_libraries "INTO under LIBRARIES")
add_error_test(packaging_errors unknown_target "there is no target of that name so far")
add_error_test(packaging_errors program_as_library "lists the program App under LIBRARIES")
add_error_test(packaging_errors foreign_library "Strange::thing under LIBRARIES, which comes from")
add_error_test(packaging_errors library_as_program "Core under BINARIES, which nothing can run")
add_error_test(packaging_errors rule_as_library "What a rule makes belongs under FILES")
add_error_test(packaging_errors hidden_header "so nobody could include the installed copy")
add_error_test(packaging_errors left_out "requires unexported target Base")
add_error_test(packaging_errors component "which is a keyword of install[(]TARGETS[)]")
add_error_test(packaging_errors scan "The only value is AUTO")
add_error_test(packaging_errors two_archives "targets_distribution[(]PACKAGES Engine Tools[)]")
add_error_test(packaging_errors own_cpack "calls include[(]CPack[)] itself")
add_error_test(packaging_errors two_distributions "is the second distribution of this build")
add_error_test(packaging_errors unknown_distribution "The packages so far: Engine")
add_error_test(packaging_errors absolute_library "other.lib in INTERFACE_LINK_LIBRARIES")
add_error_test(packaging_errors absolute_definition "/data in INTERFACE_COMPILE_DEFINITIONS")
add_error_test(packaging_errors unknown_component
  "nothing is installed with the component Tool. The components of this build: Runtime")
add_error_test(packaging_errors version "has the VERSION v1.2. find_package[(][)] compares numbers")
add_error_test(packaging_errors name_of_targets "These consist of letters, digits and")
add_error_test(packaging_errors empty_components
  "nothing is installed with the components Development, so there would be nothing in the archive")
add_error_test(packaging_errors data_elsewhere
  "data of Player, which has .*Other::tool>, but there is no target Other::tool here")
add_error_test(packaging_errors own_module
  "the module FindOdd.cmake belongs to this project.* That was a warning")
add_error_test(packaging_errors own_module_listed "No warning so far")
set_property(TEST packaging_errors_own_module_listed APPEND PROPERTY
  FAIL_REGULAR_EXPRESSION "FindOdd")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
  add_error_test(packaging_errors scan_nothing "need. This call has none")
endif()

add_test(NAME target_creation COMMAND "${CMAKE_COMMAND}"
  -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_target_creation.cmake")
add_test(NAME platform_lists COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/platform_lists"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/platform_lists/run.cmake")

add_test(NAME install_rules COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/install_rules"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/install_rules/run.cmake")

add_test(NAME cache_names COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/cache_names"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/cache_names/run.cmake")

add_test(NAME sources COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/sources"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/sources/run.cmake")

add_test(NAME schema_rules COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/schema_rules"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/schema_rules/run.cmake")

add_test(NAME shared_libraries COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/shared_libraries"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/shared_libraries/run.cmake")

add_test(NAME data_staging COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/staging"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/staging/run.cmake")
add_test(NAME branches COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/branches"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/branches/run.cmake")
add_test(NAME configurations COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/configurations"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/configurations/run.cmake")

add_test(NAME c_alone COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/c_alone"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/c_alone/run.cmake")
add_test(NAME package_names COMMAND "${CMAKE_COMMAND}"
  -S "${CMAKE_CURRENT_LIST_DIR}/integration/package_names"
  -B "${CMAKE_CURRENT_BINARY_DIR}/integration/package_names")
add_test(NAME expressions COMMAND "${CMAKE_COMMAND}" "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/expressions"
  -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_expressions.cmake")
add_test(NAME schema_imports COMMAND "${CMAKE_COMMAND}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/schema_imports"
  -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_schema_imports.cmake")
add_test(NAME path_names COMMAND "${CMAKE_COMMAND}"
  -P "${CMAKE_CURRENT_LIST_DIR}/unit/test_path_names.cmake")
foreach(config RelWithDebInfo Release)
  add_test(NAME reproducible_${config} COMMAND "${CMAKE_COMMAND}" "-Drepo=${PROJECT_SOURCE_DIR}"
    "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/reproducible_${config}" "-Dconfig=${config}"
    -P "${CMAKE_CURRENT_LIST_DIR}/integration/reproducible/run.cmake")
endforeach()

# These need the DLLs beside programs, which CMake knows since 3.21.
if(WIN32 AND CMAKE_VERSION VERSION_LESS 3.21)
  set_tests_properties(configure_on packaging package_parts shared_libraries reproducible_RelWithDebInfo
    reproducible_Release PROPERTIES DISABLED ON)
endif()

foreach(scenario valid cycle unresolved leak path bad_rule)
  add_test(NAME project_rules_${scenario} COMMAND "${CMAKE_COMMAND}"
    -S "${CMAKE_CURRENT_LIST_DIR}/integration/project_rules"
    -B "${CMAKE_CURRENT_BINARY_DIR}/project_rules_${scenario}" "-Dscenario=${scenario}")
endforeach()
set_tests_properties(project_rules_cycle PROPERTIES PASS_REGULAR_EXPRESSION "targets_validate: cycle")
set_tests_properties(project_rules_unresolved PROPERTIES PASS_REGULAR_EXPRESSION "requires unknown")
set_tests_properties(project_rules_leak PROPERTIES PASS_REGULAR_EXPRESSION "depends on test")
set_tests_properties(project_rules_path PROPERTIES PASS_REGULAR_EXPRESSION "absolute install path")
set_tests_properties(project_rules_bad_rule PROPERTIES PASS_REGULAR_EXPRESSION "script_bundle requires")

add_test(NAME strict_input_policy COMMAND "${CMAKE_COMMAND}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/input_policy"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/input_policy/run.cmake")

add_test(NAME binary_tree_outputs COMMAND "${CMAKE_COMMAND}"
  "-Dwork=${CMAKE_CURRENT_BINARY_DIR}/output_paths"
  -P "${CMAKE_CURRENT_LIST_DIR}/integration/output_paths/run.cmake")

# CTest does not look at the exit code of a test with PASS_REGULAR_EXPRESSION. Those that expect a
# word such as VALID_OK print it as a status message, or as their only error, which ends them before
# CMake generates anything. The others expect the message of an error. If nothing else says what they
# must not print, the error has to end CMake, and a warning with the same text is not enough.
get_property(names DIRECTORY PROPERTY TESTS)
foreach(name IN LISTS names)
  get_property(expected TEST ${name} PROPERTY PASS_REGULAR_EXPRESSION)
  get_property(refused TEST ${name} PROPERTY FAIL_REGULAR_EXPRESSION)
  if(expected MATCHES "^[A-Z_]+_OK$")
    set_property(TEST ${name} APPEND PROPERTY FAIL_REGULAR_EXPRESSION
      "CMake Error.*CMake Error" "CMake Error.*-- ${expected}"
      "-- ${expected}.*(CMake Error|Generate step failed)")
  elseif(expected AND NOT refused)
    set_property(TEST ${name} PROPERTY FAIL_REGULAR_EXPRESSION "CMake Warning at" "Configuring done")
  endif()
endforeach()

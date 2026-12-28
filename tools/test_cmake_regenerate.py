#!/usr/bin/env python3
"""
Unit tests for cmake_regenerate.py
"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from typing import List

from cmake_parser import (
    ALL_RULE_KEYWORDS,
    CPP_TARGET_FLAGS,
    CPP_TARGET_MULTI_VALUE,
    CPP_TARGET_SINGLE_VALUE,
    CppBinary,
    CppLibrary,
    FlatbuffersCppTarget,
    Statement,
    Token,
    parse,
    parse_arguments,
    parse_targets,
)
from vcpkg_scanner import _select_best_target, is_certain
from cmake_regenerate import (
    _find_dependencies_range,
    C_INCLUDE_RE,
    C_INCLUDE_ANGLE_RE,
    FBS_INCLUDE_RE,
    TargetRegistry,
    analyze_target_dependencies,
    find_cmake_lists,
    parse_cmake_directory,
    regenerate_target,
    parse_c_includes,
    parse_fbs_includes,
    write_cmake_lists,
)


# =============================================================================
# Include Parsing Tests
# =============================================================================

class TestCIncludeRegex(unittest.TestCase):
    """Tests for C_INCLUDE_RE regex."""

    def test_basic_include(self):
        """Should match basic #include statement."""
        match = C_INCLUDE_RE.match('#include "header.h"')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "header.h")

    def test_include_with_path(self):
        """Should match include with path."""
        match = C_INCLUDE_RE.match('#include "mylib/header.hpp"')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "mylib/header.hpp")

    def test_include_with_spaces(self):
        """Should match include with extra spaces."""
        match = C_INCLUDE_RE.match('#include   "spaced.h"')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "spaced.h")

    def test_angle_bracket_include_not_matched(self):
        """Should not match angle bracket includes."""
        match = C_INCLUDE_RE.match('#include <system.h>')
        self.assertIsNone(match)

    def test_non_include_line(self):
        """Should not match non-include lines."""
        match = C_INCLUDE_RE.match('int x = 5;')
        self.assertIsNone(match)


class TestFbsIncludeRegex(unittest.TestCase):
    """Tests for FBS_INCLUDE_RE regex."""

    def test_basic_include(self):
        """Should match basic flatbuffers include."""
        match = FBS_INCLUDE_RE.match('include "schema.fbs";')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "schema.fbs")

    def test_include_with_path(self):
        """Should match include with path."""
        match = FBS_INCLUDE_RE.match('include "types/common.fbs";')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "types/common.fbs")

    def test_include_without_semicolon(self):
        """Should not match without semicolon."""
        match = FBS_INCLUDE_RE.match('include "schema.fbs"')
        self.assertIsNone(match)


class TestParseCIncludes(unittest.TestCase):
    """Tests for parse_c_includes function."""

    def test_parses_includes(self):
        """Should parse all quote includes from file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cpp_file = Path(tmpdir) / "test.cpp"
            cpp_file.write_text('''
#include "header1.h"
#include <system.h>
#include "path/header2.hpp"

int main() {
    return 0;
}
''')
            result = parse_c_includes(cpp_file)
            self.assertEqual(result, ["header1.h", "system.h", "path/header2.hpp"])

    def test_empty_file(self):
        """Should return empty list for empty file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cpp_file = Path(tmpdir) / "empty.cpp"
            cpp_file.write_text('')
            result = parse_c_includes(cpp_file)
            self.assertEqual(result, [])

    def test_nonexistent_file(self):
        """Should return empty list for nonexistent file."""
        result = parse_c_includes(Path("/nonexistent/file.cpp"))
        self.assertEqual(result, [])

    def test_no_includes(self):
        """Should return empty list if no includes."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cpp_file = Path(tmpdir) / "noinc.cpp"
            cpp_file.write_text('int x = 5;')
            result = parse_c_includes(cpp_file)
            self.assertEqual(result, [])


class TestParseFbsIncludes(unittest.TestCase):
    """Tests for parse_fbs_includes function."""

    def test_parses_includes(self):
        """Should parse flatbuffers includes."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fbs_file = Path(tmpdir) / "test.fbs"
            fbs_file.write_text('''
include "types.fbs";
include "common/base.fbs";

table MyTable {
    field: int;
}
''')
            result = parse_fbs_includes(fbs_file)
            self.assertEqual(result, ["types.fbs", "common/base.fbs"])

    def test_empty_file(self):
        """Should return empty list for empty file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fbs_file = Path(tmpdir) / "empty.fbs"
            fbs_file.write_text('')
            result = parse_fbs_includes(fbs_file)
            self.assertEqual(result, [])

    def test_nonexistent_file(self):
        """Should return empty list for nonexistent file."""
        result = parse_fbs_includes(Path("/nonexistent/schema.fbs"))
        self.assertEqual(result, [])


# =============================================================================
# Target Registry Tests
# =============================================================================

class TestTargetRegistry(unittest.TestCase):
    """Tests for TargetRegistry class."""

class TestTargetRegistryRegisterTarget(unittest.TestCase):
    """Tests for TargetRegistry.register_target method."""

    def _make_statement(self) -> Statement:
        """Create a minimal Statement for testing."""
        # Token constructor order: Token(value, index, line, column)
        return Statement(
            name=Token('cpp_library', 0, 0, 0),
            paren_open=Token('(', 1, 0, 11),
            paren_close=Token(')', 2, 0, 12),
            arguments=[]
        )

    def test_register_cpp_library(self):
        """Should register a CppLibrary target."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path="Src/MyLib",
            target="MyLib",
            sources=["impl.cpp"],
            headers=["MyLib/header.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        registry.register_target(target)

        self.assertIn("MyLib", registry.targets)
        self.assertEqual(registry.targets["MyLib"], target)
        self.assertIn("MyLib/header.h", registry.header_to_target)

    def test_register_cpp_binary(self):
        """Should register a CppBinary target."""
        registry = TargetRegistry(namespace="Composer")
        target = CppBinary(
            cmake_lists_path="Tools",
            target="mytool",
            sources=["main.cpp"],
            headers=["util.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        registry.register_target(target)

        self.assertIn("mytool", registry.targets)
        self.assertIn("util.h", registry.header_to_target)

    def test_register_flatbuffer_target(self):
        """Should register a FlatbuffersCppTarget."""
        registry = TargetRegistry(namespace="Composer")
        target = FlatbuffersCppTarget(
            cmake_lists_path="Schemas",
            target="MySchema",
            schemas=["types.fbs"],
            dependencies=[],
            statement=self._make_statement()
        )

        registry.register_target(target)

        self.assertIn("MySchema", registry.targets)
        # Should register both .fbs and _generated.h
        self.assertIn("Schemas/types.fbs", registry.header_to_target)
        self.assertIn("Schemas/types_generated.h", registry.header_to_target)

    def test_registers_headers_as_parsed(self):
        """A header is unquoted where it is parsed, and never again."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path=None,
            target="QuotedLib",
            sources=[],
            headers=['[[quoted/header.h]]'],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        registry.register_target(target)

        self.assertIn("[[quoted/header.h]]", registry.header_to_target)
        self.assertNotIn("quoted/header.h", registry.header_to_target)


class TestTargetRegistryFindTarget(unittest.TestCase):
    """Tests for TargetRegistry.find_target_for_header method."""

    def _make_statement(self) -> Statement:
        """Create a minimal Statement for testing."""
        # Token constructor order: Token(value, index, line, column)
        return Statement(
            name=Token('cpp_library', 0, 0, 0),
            paren_open=Token('(', 1, 0, 11),
            paren_close=Token(')', 2, 0, 12),
            arguments=[]
        )

    def test_finds_registered_header(self):
        """Should find target for registered header."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path=None,
            target="MyLib",
            sources=[],
            headers=["mylib/api.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )
        registry.register_target(target)

        result = registry.find_target_for_header("mylib/api.h")
        self.assertEqual(result, target)

    def test_returns_none_for_unknown_header(self):
        """Should return None for unregistered header."""
        registry = TargetRegistry(namespace="Composer")
        result = registry.find_target_for_header("unknown/header.h")
        self.assertIsNone(result)

    def test_a_header_behind_a_variable_is_registered_verbatim(self):
        """A `${VAR}` is not expanded, so the name registered and the name
        looked up are the same unexpanded string. Nothing here resolves it:
        only CMake can, and a lookup that guessed would attribute a header to
        the wrong target.
        """
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path=None,
            target="GeneratedLib",
            sources=[],
            headers=["${GENERATED_DIR}/impl.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )
        registry.register_target(target)

        self.assertEqual(
            registry.find_target_for_header("${GENERATED_DIR}/impl.h"), target)


class TestTargetRegistryGetDependencyName(unittest.TestCase):
    """Tests for TargetRegistry.get_dependency_name method."""

    def _make_statement(self) -> Statement:
        """Create a minimal Statement for testing."""
        # Token constructor order: Token(value, index, line, column)
        return Statement(
            name=Token('cpp_library', 0, 0, 0),
            paren_open=Token('(', 1, 0, 11),
            paren_close=Token(')', 2, 0, 12),
            arguments=[]
        )

    def test_third_party_returns_target_name(self):
        """Should return just target name for third-party."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path=None,
            target="spdlog::spdlog",
            sources=[],
            headers=["spdlog/spdlog.h"],
            public_dependencies=[],
            private_dependencies=[],
            third_party=True,
            statement=self._make_statement()
        )

        result = registry.get_dependency_name(target)
        self.assertEqual(result, "spdlog::spdlog")

    def test_internal_target_with_path(self):
        """Should return full namespace path for internal target."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path="Core/Utils",
            target="Utilities",
            sources=[],
            headers=[],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        result = registry.get_dependency_name(target, namespace="MyApp")
        self.assertEqual(result, "MyApp::Core::Utils::Utilities")

    def test_internal_target_no_path(self):
        """Should return just target name if no path."""
        registry = TargetRegistry(namespace="Composer")
        target = CppLibrary(
            cmake_lists_path=None,
            target="RootLib",
            sources=[],
            headers=[],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        result = registry.get_dependency_name(target)
        self.assertEqual(result, "RootLib")


# =============================================================================
# Directory Scanning Tests
# =============================================================================

class TestFindCmakeLists(unittest.TestCase):
    """Tests for find_cmake_lists function."""

    def test_finds_cmake_files(self):
        """Should find all CMakeLists.txt files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create directory structure
            (root / "CMakeLists.txt").touch()
            (root / "src").mkdir()
            (root / "src" / "CMakeLists.txt").touch()
            (root / "src" / "lib").mkdir()
            (root / "src" / "lib" / "CMakeLists.txt").touch()
            (root / "build").mkdir()  # No CMakeLists

            result = find_cmake_lists(root)

            self.assertEqual(len(result), 3)
            result_strs = {str(p) for p in result}
            self.assertIn(str(root / "CMakeLists.txt"), result_strs)
            self.assertIn(str(root / "src" / "CMakeLists.txt"), result_strs)
            self.assertIn(str(root / "src" / "lib" / "CMakeLists.txt"), result_strs)

    def test_empty_directory(self):
        """Should return empty list for empty directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = find_cmake_lists(Path(tmpdir))
            self.assertEqual(result, [])

    def test_no_cmake_files(self):
        """Should return empty list if no CMakeLists.txt."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "src").mkdir()
            (root / "src" / "main.cpp").touch()

            result = find_cmake_lists(root)
            self.assertEqual(result, [])


# =============================================================================
# Integration Tests
# =============================================================================

class TestTargetRegistryIntegration(unittest.TestCase):
    """Integration tests for TargetRegistry with multiple targets."""

    def _make_statement(self) -> Statement:
        """Create a minimal Statement for testing."""
        # Token constructor order: Token(value, index, line, column)
        return Statement(
            name=Token('cpp_library', 0, 0, 0),
            paren_open=Token('(', 1, 0, 11),
            paren_close=Token(')', 2, 0, 12),
            arguments=[]
        )

    def test_multiple_targets(self):
        """Should handle multiple targets correctly."""
        registry = TargetRegistry(namespace="Composer")

        lib1 = CppLibrary(
            cmake_lists_path="Core",
            target="CoreLib",
            sources=["core.cpp"],
            headers=["Core/api.h", "Core/impl.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        lib2 = CppLibrary(
            cmake_lists_path="Utils",
            target="UtilsLib",
            sources=["utils.cpp"],
            headers=["Utils/helpers.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        registry.register_target(lib1)
        registry.register_target(lib2)

        self.assertEqual(len(registry.targets), 2)
        self.assertEqual(len(registry.header_to_target), 3)

        self.assertEqual(registry.find_target_for_header("Core/api.h"), lib1)
        self.assertEqual(registry.find_target_for_header("Utils/helpers.h"), lib2)

    def test_third_party_and_internal(self):
        """Should handle mix of third-party and internal targets."""
        registry = TargetRegistry(namespace="Composer")

        internal = CppLibrary(
            cmake_lists_path="App",
            target="MyApp",
            sources=["app.cpp"],
            headers=["App/app.h"],
            public_dependencies=[],
            private_dependencies=[],
            statement=self._make_statement()
        )

        third_party = CppLibrary(
            cmake_lists_path=None,
            target="spdlog::spdlog",
            sources=[],
            headers=["spdlog/spdlog.h"],
            public_dependencies=[],
            private_dependencies=[],
            third_party=True,
            statement=self._make_statement()
        )

        registry.register_target(internal)
        registry.register_target(third_party)

        # Internal should get full path
        self.assertEqual(
            registry.get_dependency_name(internal),
            "Composer::App::MyApp"
        )

        # Third-party should get just name
        self.assertEqual(
            registry.get_dependency_name(third_party),
            "spdlog::spdlog"
        )


class TestAnalyzeTargetDirectories(unittest.TestCase):
    """A target's files are read where HEADER_DIR and SOURCE_DIR put them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.registry = TargetRegistry(namespace="Composer", source_root=self.root)
        self._declare('Dep/CMakeLists.txt', '''
cpp_library(
    TARGET Dep
    SOURCES
        PUBLIC
            "Dep/Dep.hpp"
)
''')

    def _write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def _declare(self, relative: str, text: str) -> list:
        cmake_path = self._write(relative, text)
        return parse_cmake_directory(cmake_path, self.root, self.registry)[1]

    def test_a_list_directory_header_dir_keeps_its_dependency_public(self):
        lib = self._declare('Lib/CMakeLists.txt', '''
cpp_library(
    TARGET Lib
    HEADER_DIR "${CMAKE_CURRENT_LIST_DIR}"
    SOURCES
        PUBLIC
            "Lib.hpp"
)
''')[0]
        self._write('Lib/Lib.hpp', '#include "Dep/Dep.hpp"\n')

        found = analyze_target_dependencies(lib, self.registry)
        self.assertEqual((found.public, found.private), ({'Dep'}, set()))

    def test_a_source_dir_target_has_its_sources_read(self):
        lib = self._declare('Lib/CMakeLists.txt', '''
cpp_library(
    TARGET Lib
    SOURCE_DIR "Private"
    SOURCES
        PRIVATE
            "Lib.cpp"
)
''')[0]
        self._write('Lib/Private/Lib.cpp', '#include "Dep/Dep.hpp"\n')

        found = analyze_target_dependencies(lib, self.registry)
        self.assertEqual((found.public, found.private), (set(), {'Dep'}))

    def test_an_unresolvable_header_dir_keeps_the_declared_dependencies(self):
        lib = self._declare('Lib/CMakeLists.txt', '''
cpp_library(
    TARGET Lib
    HEADER_DIR "${SOMEWHERE}"
    SOURCES
        PUBLIC
            "Lib.hpp"
        PRIVATE
            "Lib.cpp"
    DEPENDENCIES
        PUBLIC
            Composer::Dep
)
''')[0]
        self._write('Lib/Include/Lib.hpp', '#include "Other/Other.hpp"\n')
        self._write('Lib/Lib.cpp', '')

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            regenerated, found = regenerate_target(lib, self.registry)
        self.assertIs(regenerated, lib)
        self.assertEqual(regenerated.public_dependencies, ['Composer::Dep'])
        self.assertEqual(found.unknown, set())
        self.assertIn('Lib: HEADER_DIR cannot be resolved', stderr.getvalue())

    def test_a_dependency_holding_a_reference_survives_a_rewrite(self):
        """No include can justify or retire what only a configure names, and
        the rewrite spells it as the one argument it was."""
        text = '''
cpp_library(
    TARGET Lib
    SOURCES
        PRIVATE
            "Lib.cpp"
    DEPENDENCIES
        PUBLIC
            Composer::${NAME}
        PRIVATE
            $<$<PLATFORM_ID:Windows>:Composer::Win>
            "$<$<CONFIG:Debug>:a b>"
            "$<$<PLATFORM_ID:Windows>:ws2_32;winmm>"
            "${LIBS}"
            ${WHOLE}
)
'''
        lib = self._declare('Lib/CMakeLists.txt', text)[0]
        self._write('Lib/Lib.cpp', '#include "Dep/Dep.hpp"\n')

        regenerated, _ = regenerate_target(lib, self.registry)
        cmake_path = self.root / 'Lib' / 'CMakeLists.txt'
        write_cmake_lists(cmake_path, parse(text).tokens,
                          [(lib, regenerated)], self.registry)

        rewritten_text = cmake_path.read_text(encoding='utf-8')
        rewritten = parse_targets(rewritten_text)[0]
        self.assertEqual(rewritten.public_dependencies, ['Composer::${NAME}'])
        self.assertEqual(sorted(rewritten.private_dependencies), sorted([
            self.registry.get_dependency_name(self.registry.targets['Dep']),
            '$<$<PLATFORM_ID:Windows>:Composer::Win>',
            '$<$<CONFIG:Debug>:a b>',
            '$<$<PLATFORM_ID:Windows>:ws2_32;winmm>',
            '${LIBS}',
            '${WHOLE}',
        ]))
        # This reader does not split at `;`, CMake does: only the spelling
        # shows whether the quotes that keep one argument survived.
        for written in ('"$<$<CONFIG:Debug>:a b>"',
                        '"$<$<PLATFORM_ID:Windows>:ws2_32;winmm>"',
                        '"${LIBS}"'):
            self.assertIn(written, rewritten_text)

    def test_a_schema_dependency_holding_a_reference_is_kept(self):
        schemas = self._declare('Schemas/CMakeLists.txt', '''
flatbuffer_cpp_library(
    TARGET Schemas
    SCHEMAS
        "Thing.fbs"
    DEPENDENCIES
        Composer::${NAME}
        ${PROJECT}_Base
)
''')[0]
        self._write('Schemas/Thing.fbs', '')

        regenerated, _ = regenerate_target(schemas, self.registry)
        self.assertEqual(sorted(regenerated.dependencies),
                         ['${PROJECT}_Base', 'Composer::${NAME}'])


class TestDependenciesRange(unittest.TestCase):
    """A rewrite of DEPENDENCIES replaces that block and nothing after it.

    The block ends where the next one opens. A keyword it does not end at is
    swallowed by the rewrite with every value under it, and a word it ends at
    too early leaves part of the old block behind the new one.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.registry = TargetRegistry(namespace="Composer", source_root=self.root)
        self.write('Dep/Include/Dep/Dep.hpp', '')
        dep = self.write('Dep/CMakeLists.txt',
                         'cpp_library(TARGET Dep SOURCES PUBLIC "Dep/Dep.hpp")\n')
        parse_cmake_directory(dep, self.root, self.registry)

    def range_values(self, text):
        """The values inside the DEPENDENCIES range of the first statement.

        Args:
            text: A script whose first statement is the call to read.

        Returns:
            The values of the tokens in the range, DEPENDENCIES included, or
            None when the call has no DEPENDENCIES.
        """
        script = parse(text)
        statement = script.statements[0]
        found = _find_dependencies_range(
            script.tokens, statement.paren_open.index,
            statement.paren_close.index)
        if found is None:
            return None
        return [token.value for token in script.tokens[found[0]:found[1]]]

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def rewrite(self, text, source='#include "Dep/Dep.hpp"\n'):
        """Regenerate the dependencies of the targets in the folder Lib.

        Args:
            text: Lib's CMakeLists.txt.
            source: Lib.cpp, which includes Dep by default.

        Returns:
            The file as write_cmake_lists leaves it.
        """
        cmake_path = self.write('Lib/CMakeLists.txt', text)
        self.write('Lib/Lib.cpp', source)
        self.write('Lib/App.cpp', '')
        tokens, self.parsed = parse_cmake_directory(cmake_path, self.root,
                                                    self.registry)
        write_cmake_lists(
            cmake_path, tokens,
            [(target, regenerate_target(target, self.registry)[0]) for target in self.parsed],
            self.registry)
        return cmake_path.read_text(encoding='utf-8')

    def test_every_rule_keyword_ends_the_block(self):
        for keyword in sorted(ALL_RULE_KEYWORDS - {'DEPENDENCIES'}):
            with self.subTest(keyword=keyword):
                self.assertEqual(
                    self.range_values(
                        f'cpp_test(TARGET T DEPENDENCIES a {keyword} x)'),
                    ['DEPENDENCIES', 'a'])

    def test_a_quoted_keyword_ends_the_block(self):
        self.assertEqual(
            self.range_values('cpp_library(TARGET T DEPENDENCIES a "COPTS" b)'),
            ['DEPENDENCIES', 'a'])

    def test_a_keyword_the_parser_does_not_know_ends_the_block(self):
        self.assertEqual(
            self.range_values(
                'cpp_library(TARGET T DEPENDENCIES a FUTURE_KEYWORD b)'),
            ['DEPENDENCIES', 'a'])

    def test_list_words_stay_inside_the_block(self):
        self.assertEqual(
            self.range_values('cpp_library(TARGET T DEPENDENCIES PUBLIC a '
                              'PRIVATE WINDOWS c DEFAULT d '
                              'LITERAL FOO e)'),
            ['DEPENDENCIES', 'PUBLIC', 'a', 'PRIVATE',
             'WINDOWS', 'c', 'DEFAULT', 'd', 'LITERAL', 'FOO', 'e'])

    def test_a_block_after_dependencies_survives_a_rewrite(self):
        for block in ('    COPTS\n        PRIVATE\n            /W4\n',
                      '    DATA\n        "runtime.json"\n'):
            with self.subTest(block=block.split()[0]):
                text = ('cpp_library(\n'
                        '    TARGET Lib\n'
                        '    SOURCES\n'
                        '        PRIVATE\n'
                        '            "Lib.cpp"\n'
                        '    DEPENDENCIES\n'
                        '        PRIVATE\n'
                        '            Composer::Gone\n'
                        + block + ')\n')
                rewritten = self.rewrite(text)
                self.assertTrue(rewritten.endswith(block + ')\n'), rewritten)
                self.assertNotIn('Composer::Gone', rewritten)
                self.assertEqual(parse_targets(rewritten)[0].private_dependencies,
                                 [self.registry.get_dependency_name(
                                     self.registry.targets['Dep'])])

    def test_an_executable_gets_a_plain_list(self):
        for rule in ('cpp_binary', 'cpp_test'):
            for keyword in ('', 'PRIVATE '):
                with self.subTest(rule=rule, keyword=keyword):
                    rewritten = self.rewrite(
                        f'{rule}(\n'
                        '    TARGET Main\n'
                        '    SOURCES Lib.cpp\n'
                        f'    DEPENDENCIES {keyword}Composer::Gone\n'
                        ')\n')
                    dependency = self.registry.get_dependency_name(
                        self.registry.targets['Dep'])
                    self.assertIn(
                        f'    DEPENDENCIES\n        {dependency}\n', rewritten)
                    self.assertNotIn('PRIVATE', rewritten)

    def test_the_layout_of_a_call_decides_that_of_the_block(self):
        dep = 'Composer::Dep::Dep'
        for text, expected in (
                # Nothing to add or remove leaves the text alone.
                (f'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE  {dep} )\n',
                 None),
                ('cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp)\n',
                 f'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE {dep})\n'),
                ('cpp_binary(TARGET Lib SOURCES Lib.cpp DATA pages.txt)\n',
                 f'cpp_binary(TARGET Lib SOURCES Lib.cpp DATA pages.txt DEPENDENCIES {dep})\n'),
                ('cpp_test(TARGET Lib DEPENDENCIES Composer::Gone SOURCES Lib.cpp)\n',
                 f'cpp_test(TARGET Lib DEPENDENCIES {dep} SOURCES Lib.cpp)\n'),
                ('cpp_binary(\n  TARGET Lib\n  SOURCES Lib.cpp\n  DEPENDENCIES Composer::Gone)\n',
                 f'cpp_binary(\n  TARGET Lib\n  SOURCES Lib.cpp\n  DEPENDENCIES\n      {dep})\n'),
                ('cpp_binary(\n  TARGET Lib\n  SOURCES Lib.cpp)\n',
                 f'cpp_binary(\n  TARGET Lib\n  SOURCES Lib.cpp\n  DEPENDENCIES\n      {dep})\n'),
                ('cpp_library(\n\tTARGET Lib\n\tSOURCES PRIVATE Lib.cpp # main\n)\n',
                 '\tDEPENDENCIES\n\t    PRIVATE\n'.join([
                     'cpp_library(\n\tTARGET Lib\n\tSOURCES PRIVATE Lib.cpp # main\n',
                     f'\t        {dep}\n)\n']))):
            with self.subTest(text=text):
                self.assertEqual(self.rewrite(text), expected or text)

    def test_a_block_that_gets_empty_goes(self):
        for text, expected in (
                ('cpp_binary(TARGET App SOURCES App.cpp DEPENDENCIES Composer::Gone)\n',
                 'cpp_binary(TARGET App SOURCES App.cpp)\n'),
                ('cpp_binary(\n  TARGET App\n  DEPENDENCIES\n    Composer::Gone\n  SOURCES App.cpp\n)\n',
                 'cpp_binary(\n  TARGET App\n  SOURCES App.cpp\n)\n'),
                ('cpp_binary(\n  TARGET App\n  SOURCES App.cpp\n  DEPENDENCIES Composer::Gone)\n',
                 'cpp_binary(\n  TARGET App\n  SOURCES App.cpp)\n')):
            with self.subTest(text=text):
                self.assertEqual(self.rewrite(text), expected)

    def test_a_dependency_that_includes_cannot_judge_stays(self):
        others = self.root / 'Other' / 'CMakeLists.txt'
        others.parent.mkdir()
        others.write_text('protobuf_cpp_library(TARGET Messages SCHEMAS m.proto)\n'
                          'add_library(Plain STATIC plain.cpp)\n', encoding='utf-8')
        parse_cmake_directory(others, self.root, self.registry)
        rewritten = self.rewrite(
            'cpp_library(\n    TARGET Lib\n    SOURCES PRIVATE Lib.cpp\n    DEPENDENCIES\n'
            '        PUBLIC fmt::fmt Composer::Other::Messages\n'
            '        PRIVATE ws2_32 Composer::Other::Plain Composer::Gone\n)\n')
        lib = parse_targets(rewritten)[0]
        # What stays keeps its order, which can matter to a linker.
        self.assertEqual(lib.public_dependencies, ['fmt::fmt', 'Composer::Other::Messages'])
        self.assertEqual(lib.private_dependencies,
                         ['ws2_32', 'Composer::Other::Plain', 'Composer::Dep::Dep'])

    def test_dependencies_for_some_platforms_stay_as_declared(self):
        for words in ('WINDOWS winlib::winlib', 'LITERAL WINDOWS'):
            text = f'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE {words})\n'
            stderr = io.StringIO()
            with self.subTest(words=words), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text), text)
            self.assertIn(f'its DEPENDENCIES hold {words.split()[0]}', stderr.getvalue())

    def test_a_target_of_the_same_file_has_its_bare_name(self):
        text = ('cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp)\n'
                'cpp_library(TARGET Mine HEADER_DIR . SOURCES PUBLIC Dep/Mine.hpp)\n')
        (self.root / 'Lib').mkdir()
        (self.root / 'Lib' / 'Lib.cpp').write_text('#include "Dep/Mine.hpp"\n', encoding='utf-8')
        cmake_path = self.root / 'Lib' / 'CMakeLists.txt'
        cmake_path.write_text(text, encoding='utf-8')
        tokens, targets = parse_cmake_directory(cmake_path, self.root, self.registry)
        regenerated, _ = regenerate_target(targets[0], self.registry)
        write_cmake_lists(cmake_path, tokens, [(targets[0], regenerated)], self.registry)
        self.assertIn('Lib.cpp DEPENDENCIES PRIVATE Mine)', cmake_path.read_text(encoding='utf-8'))

    def test_an_include_counts_however_it_is_written(self):
        text = 'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE Composer::Dep::Dep)\n'
        for include in ('\ufeff#include "Dep/Dep.hpp"', '#if 1\n  #  include <Dep/Dep.hpp>\n#endif',
                        '#include "../Dep/Include/Dep/Dep.hpp"', '#import "Dep/Dep.hpp"',
                        # An include directory can shorten the name.
                        '#include "Dep.hpp"'):
            stderr = io.StringIO()
            with self.subTest(include=include), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text, source=include + '\n'), text)
                self.assertEqual(stderr.getvalue(), '')

    def test_a_header_that_its_library_does_not_list_counts(self):
        text = 'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE Composer::Dep::Dep)\n'
        self.write('Dep/Include/Dep/New.hpp', '')
        self.assertEqual(self.rewrite(text, source='#include "Dep/New.hpp"\n'), text)
        self.assertNotIn('DEPENDENCIES', self.rewrite(text, source='#include "Dep/Nowhere.hpp"\n'))

    def test_a_precompiled_header_counts(self):
        self.write('Lib/pch.h', '#include "Dep/Dep.hpp"\n')
        for header in ('Dep/Dep.hpp', '<Dep/Dep.hpp>', 'pch.h'):
            text = (f'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp PRECOMPILE_HEADERS PRIVATE {header} '
                    'DEPENDENCIES PRIVATE Composer::Dep::Dep)\n')
            with self.subTest(header=header):
                self.assertEqual(self.rewrite(text, source=''), text)

    def test_nothing_is_removed_if_not_every_file_can_be_read(self):
        self.write('Lib/hidden.h', '#include "Dep/Dep.hpp"\n')
        for sources, source in (
                ('Lib.cpp ${MORE}', ''), ('Lib.cpp "$<$<CONFIG:Debug>:Debug.cpp>"', ''),
                ('Lib.cpp gone.cpp', ''), ('Lib.cpp Made', ''), ('Lib.cpp', '#include DEP_HEADER\n'),
                ('Lib.cpp', 'import widgets;\n'), ('Lib.cpp', '#include "hidden.h"\n')):
            text = (f'genrule(TARGET Made TOOL make.py OUTPUTS made.cpp)\n'
                    f'cpp_library(TARGET Lib SOURCES PRIVATE {sources} DEPENDENCIES PUBLIC Composer::Dep::Dep)\n')
            stderr = io.StringIO()
            with self.subTest(sources=sources, source=source), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text, source=source), text)
                self.assertIn('Lib: No include needs Composer::Dep::Dep, but this tool cannot tell what ',
                              stderr.getvalue())

    def test_each_of_two_calls_with_one_name_gets_its_own(self):
        self.write('Lib/Win.cpp', '')
        text = ('if(WIN32)\n  cpp_binary(TARGET App SOURCES Win.cpp)\nelse()\n'
                '  cpp_binary(TARGET App SOURCES Lib.cpp)\nendif()\n')
        self.assertEqual(self.rewrite(text),
                         text.replace('Lib.cpp)', 'Lib.cpp DEPENDENCIES Composer::Dep::Dep)'))

    def test_a_call_in_a_function_is_left_alone(self):
        text = ('function(add_tool name)\n'
                '  cpp_library(TARGET ${name}Lib SOURCES PRIVATE Lib.cpp)\nendfunction()\n'
                'my_library(NAME Other)\nadd_tool(Net)\n'
                'cpp_library(TARGET Lib SOURCES PRIVATE Lib.cpp DEPENDENCIES PRIVATE\n'
                '  Composer::Dep::Dep Composer::Lib::NetLib Composer::Lib::Other%s)\n')
        self.assertEqual(self.rewrite(text % ' Composer::Lib::Gone'), text.replace(
            'PRIVATE\n  Composer::Dep::Dep Composer::Lib::NetLib Composer::Lib::Other%s',
            'PRIVATE Composer::Dep::Dep Composer::Lib::NetLib Composer::Lib::Other'))

    def test_a_comment_in_the_block_keeps_it(self):
        for block in ('    # The order matters.\n    Composer::Gone\n', '    Composer::Gone  # Old\n'):
            text = f'cpp_binary(\n  TARGET App\n  SOURCES Lib.cpp\n  DEPENDENCIES\n{block})\n'
            stderr = io.StringIO()
            with self.subTest(block=block), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text), text)
                self.assertIn('App: its DEPENDENCIES hold a comment, so its dependencies are left as '
                              'declared. Add Composer::Dep::Dep. Remove Composer::Gone.',
                              stderr.getvalue())

    def test_targets_of_a_package(self):
        for package, targets, declared, expected in (
                # Nothing tells the name of the target.
                ('zlib', [], '', ''), ('zlib', [], 'ZLIB::ZLIB', 'ZLIB::ZLIB'),
                ('openssl', [], 'OpenSSL::SSL OpenSSL::Crypto', 'OpenSSL::SSL OpenSSL::Crypto'),
                # Any of several targets can have the header.
                ('abseil', ['absl::strings', 'absl::status'], '', ''),
                ('abseil', ['absl::strings', 'absl::status'], 'absl::status', 'absl::status'),
                ('fmt', ['fmt::fmt', 'fmt::fmt-header-only'], '', 'fmt::fmt'),
                ('fmt', ['fmt::fmt', 'fmt::fmt-header-only'], 'fmt::fmt-header-only',
                 'fmt::fmt-header-only')):
            with self.subTest(package=package, declared=declared):
                self.setUp()
                best = _select_best_target(targets, package)
                self.registry.register_target(CppLibrary(
                    cmake_lists_path=None, target=best, sources=[], headers=['some/header.h'],
                    public_dependencies=[], private_dependencies=[], third_party=True,
                    package=package, package_targets=targets,
                    guessed=not is_certain(best, targets, package)))
                text = 'cpp_binary(TARGET Lib SOURCES Lib.cpp%s)\n'
                before, after = (text % (names and ' DEPENDENCIES ' + names)
                                 for names in (declared, expected))
                self.assertEqual(self.rewrite(before, source='#include <some/header.h>\n'), after)
                _, found = regenerate_target(self.parsed[0], self.registry)
                self.assertEqual(bool(found.unnamed), not expected)

    def test_the_header_dir_of_the_project_counts(self):
        (self.root / 'CMakeLists.txt').write_text(
            'project(Composer)\ntargets_configure(HEADER_DIR .)\n', encoding='utf-8')
        library = self.root / 'Lib'
        library.mkdir()
        (library / 'Lib.hpp').write_text('#include "Dep/Dep.hpp"\n', encoding='utf-8')
        rewritten = self.rewrite('cpp_library(TARGET Lib SOURCES PUBLIC Lib.hpp PRIVATE Lib.cpp)\n')
        self.assertIn('DEPENDENCIES PUBLIC Composer::Dep::Dep)', rewritten)

    def test_the_range_holds_what_the_parse_assigns_to_dependencies(self):
        for call in ('DEPENDENCIES PUBLIC a PRIVATE b COPTS x',
                     'DEPENDENCIES a LITERAL FOO b',
                     'DEPENDENCIES a LITERAL',
                     'DEPENDENCIES a "COPTS" b',
                     'DEPENDENCIES a [[COPTS]] b',
                     'DEPENDENCIES a FUTURE_KEYWORD b',
                     'DEPENDENCIES PUBLIC # why\n a WINDOWS b DEFAULT c',
                     'DEPENDENCIES',
                     '"DEPENDENCIES" a'):
            with self.subTest(call=call):
                script = parse(f'cpp_library(TARGET T {call})')
                statement = script.statements[0]
                parsed = parse_arguments(
                    statement.arguments, CPP_TARGET_FLAGS,
                    CPP_TARGET_SINGLE_VALUE, CPP_TARGET_MULTI_VALUE,
                    strict=False).get('DEPENDENCIES')
                found = _find_dependencies_range(
                    script.tokens, statement.paren_open.index,
                    statement.paren_close.index)
                ranged = [] if found is None else [
                    token.index for token in script.tokens[found[0] + 1:found[1]]
                    if not token.value.startswith('#')]
                self.assertEqual(ranged,
                                 [token.index for token in parsed or []])

    def test_an_unknown_keyword_leaves_the_block_as_declared(self):
        """A dependency spelled like a keyword and a keyword this tool does
        not know read alike; either way the values after it are not the
        regenerated block's."""
        for ending in ('            X11\n            Composer::Dep::Dep\n',
                       '    FUTURE_KEYWORD\n        alpha\n'):
            with self.subTest(ending=ending.split()[0]):
                text = ('cpp_library(\n'
                        '    TARGET Lib\n'
                        '    SOURCES\n'
                        '        PRIVATE\n'
                        '            "Lib.cpp"\n'
                        '    DEPENDENCIES\n'
                        '        PUBLIC\n'
                        '            Composer::Gone\n'
                        + ending + ')\n')
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.assertEqual(self.rewrite(text), text)
                self.assertIn(
                    f'Lib: its DEPENDENCIES end at {ending.split()[0]}',
                    stderr.getvalue())

    def test_a_second_dependencies_block_leaves_the_call_as_declared(self):
        text = ('cpp_library(\n'
                '    TARGET Lib\n'
                '    DEPENDENCIES PRIVATE Composer::Gone\n'
                '    SOURCES PRIVATE "Lib.cpp"\n'
                '    DEPENDENCIES PRIVATE "${EXTRA_LIBS}"\n'
                ')\n')
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(self.rewrite(text), text)
        self.assertIn('Lib: it names DEPENDENCIES 2 times', stderr.getvalue())

    def test_a_schema_block_after_dependencies_survives_a_rewrite(self):
        cmake_path = self.root / 'Schemas' / 'CMakeLists.txt'
        cmake_path.parent.mkdir(parents=True)
        text = ('flatbuffer_cpp_library(\n'
                '    TARGET Schemas\n'
                '    SCHEMAS\n'
                '        "Thing.fbs"\n'
                '    DEPENDENCIES\n'
                '        Composer::Gone\n'
                '    FLAGS\n'
                '        --gen-object-api\n'
                ')\n')
        cmake_path.write_text(text, encoding='utf-8')
        (cmake_path.parent / 'Thing.fbs').write_text('', encoding='utf-8')
        tokens, targets = parse_cmake_directory(cmake_path, self.root,
                                                self.registry)
        regenerated, _ = regenerate_target(targets[0], self.registry)
        write_cmake_lists(cmake_path, tokens, [(targets[0], regenerated)],
                          self.registry)
        rewritten = cmake_path.read_text(encoding='utf-8')
        self.assertNotIn('Composer::Gone', rewritten)
        self.assertTrue(
            rewritten.endswith('    FLAGS\n        --gen-object-api\n)\n'),
            rewritten)

    def test_interface_library_kind_ends_a_dependency_block(self):
        self.assertEqual(
            self.range_values('cpp_library(TARGET Lib DEPENDENCIES PUBLIC dep INTERFACE)'),
            ['DEPENDENCIES', 'PUBLIC', 'dep'])



if __name__ == '__main__':
    unittest.main()

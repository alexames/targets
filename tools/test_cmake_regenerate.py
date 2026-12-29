#!/usr/bin/env python3
"""
Unit tests for cmake_regenerate.py
"""

import contextlib
import copy
import functools
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cmake_file_sync
import cmake_parser
import cmake_regenerate
from cmake_parser import (
    ALL_RULE_KEYWORDS,
    CPP_TARGET_FLAGS,
    CPP_TARGET_MULTI_VALUE,
    CPP_TARGET_SINGLE_VALUE,
    CppBinary,
    CppLibrary,
    FlatbuffersCppTarget,
    Project,
    parse,
    parse_arguments,
    parse_targets,
    write_cmake_file,
)
from vcpkg_scanner import _select_best_target
from cmake_regenerate import (
    _find_dependencies_range,
    FBS_INCLUDE_RE,
    TargetRegistry,
    analyze_target_dependencies,
    expand,
    find_cmake_lists,
    main,
    parse_cmake_directory,
    projects_around,
    regenerate_target,
    parse_fbs_includes,
    read_c_includes,
    write_cmake_lists,
)


# =============================================================================
# Include Parsing Tests
# =============================================================================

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


class TestReadCIncludes(unittest.TestCase):
    """Tests for read_c_includes function."""

    def read(self, text):
        """The names that a file with this text includes, and whether these are all."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.cpp"
            path.write_bytes(text.encode("utf-8"))
            names, complete = read_c_includes(path)
            return [include.name for include in names], complete

    def test_parses_includes(self):
        """Should tell each name once, in order."""
        self.assertEqual(self.read('''
#include "header1.h"
#include <system.h>
#include "path/header2.hpp"
#include <system.h>

int main() {
    return 0;
}
'''), (["header1.h", "system.h", "path/header2.hpp"], True))

    def test_file_without_includes(self):
        """Should return nothing for an empty file, and for one without includes."""
        self.assertEqual(self.read(''), ([], True))
        self.assertEqual(self.read('int x = 5;'), ([], True))

    def test_text_that_only_looks_like_an_include(self):
        """Should skip comments and raw strings."""
        self.assertEqual(self.read('/* such as\n  #include "comment.h"\n*/\n'
                                   'const char* text = R"(\n#include "text.h"\n)";\n'
                                   '#include "real.h" // and "other.h"\r\n'), (["real.h"], True))

    def test_an_include_that_only_a_compiler_knows(self):
        """Should say that a macro and a module are not all it can tell."""
        for text in ('#include CONFIG_HEADER', '#  include CONFIG_HEADER', 'import widgets;',
                     'export import :part;', 'import <vector>;'):
            with self.subTest(text=text):
                self.assertEqual(self.read('#include "a.h"\n' + text + '\n'), (["a.h"], False))
        self.assertEqual(self.read('#define HEADER "b.h"\n#include HEADER\n'), (["b.h"], True))
        self.assertEqual(self.read('// #include CONFIG_HEADER\nint important;\n'), ([], True))

    def test_nonexistent_file(self):
        """Should let the caller know."""
        with self.assertRaises(OSError):
            read_c_includes(Path("/nonexistent/file.cpp"))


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

def library(name, path=None, headers=(), kind=CppLibrary, **others):
    """A library, or another target, with these headers."""
    return kind(cmake_lists_path=path, target=name, sources=[], headers=list(headers),
                public_dependencies=[], private_dependencies=[], **others)


class TestTargetRegistry(unittest.TestCase):
    """Tests for the names and headers that TargetRegistry knows."""

    def test_register_targets(self):
        """Should find targets by header, by label and by plain name."""
        registry = TargetRegistry(namespace="Composer")
        core = library("CoreLib", "Core", ["Core/api.h", "Core/impl.h"])
        utils = library("UtilsLib", "Utils", ["Utils/helpers.h"])
        tool = library("mytool", "Tools", ["util.h"], CppBinary)
        for target in (core, utils, tool):
            registry.register_target(target)

        self.assertEqual(registry.targets, [core, utils, tool])
        self.assertEqual({header: targets for header, targets in registry.by_header.items()},
                         {"Core/api.h": [core], "Core/impl.h": [core],
                          "Utils/helpers.h": [utils], "util.h": [tool]})
        self.assertEqual(registry.meaning("Composer::Core::CoreLib"), [core])
        self.assertEqual(registry.meaning("UtilsLib"), [utils])
        self.assertEqual(registry.meaning("Composer::Core::UtilsLib"), [])

    def test_register_flatbuffer_target(self):
        """Should register both the schema and the header of a schema library."""
        registry = TargetRegistry(namespace="Composer")
        target = FlatbuffersCppTarget(cmake_lists_path="Schemas", target="MySchema",
                                      schemas=["types.fbs", "game/map.fbs"], dependencies=[])
        self.assertEqual(registry.get_headers(target), [
            "Schemas/types.fbs", "Schemas/game/map.fbs",
            "Schemas/types_generated.h", "Schemas/game/map_generated.h"])
        target.schema_root = "."
        target.include_prefix = "schemas"
        self.assertEqual(registry.get_headers(target), [
            "types.fbs", "game/map.fbs", "schemas/types_generated.h", "schemas/game/map_generated.h"])

    def test_registers_headers_as_parsed(self):
        """A header is unquoted where it is parsed, and never again. A variable stays as it is."""
        registry = TargetRegistry(namespace="Composer")
        registry.register_target(library("Lib", None, ["[[quoted/header.h]]", "${GENERATED_DIR}/impl.h"]))
        self.assertEqual(list(registry.by_header), ["[[quoted/header.h]]", "${GENERATED_DIR}/impl.h"])

    def test_export_header(self):
        """The header that EXPORT_HEADER makes has the name of the target."""
        self.assertEqual(TargetRegistry().get_headers(library("Plugin", "P", ["p.h"], export_header=True)),
                         ["p.h", "plugin_export.h"])


class TestLabels(unittest.TestCase):
    """The names by which other files call a target."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "Source" / "Core" / "Utils").mkdir(parents=True)

    def label(self, path, project=None, source_dir="Source", **others):
        """The label of the library Lib below the scanned directory."""
        registry = TargetRegistry(source_root=self.root / source_dir, namespace="Composer")
        return registry.label(library("Lib", path, project=project, **others))

    def project(self, name="App", source_root="Source"):
        """A project with the settings that matter for a label."""
        root = self.root / source_root if source_root else None
        return Project(self.root, name, root, None)

    def test_third_party_returns_target_name(self):
        """The target of a package keeps its name."""
        self.assertEqual(TargetRegistry(namespace="Composer").label(
            library("spdlog::spdlog", third_party=True)), "spdlog::spdlog")

    def test_folders_below_the_source_root(self):
        """The label has the name of the project and the folders below its source root."""
        self.assertEqual(self.label("Core/Utils"), "Composer::Core::Utils::Lib")
        self.assertEqual(self.label("Core/Utils", self.project()), "App::Core::Utils::Lib")
        self.assertEqual(self.label(None, self.project()), "App::Lib")
        # Which directory the script scans makes no difference.
        self.assertEqual(self.label("Source/Core", self.project(), "."), "App::Core::Lib")
        self.assertEqual(self.label("Utils", self.project(), "Source/Core"), "App::Core::Utils::Lib")

    def test_directory_outside_of_the_source_root(self):
        """The label then has no folders."""
        (self.root / "extra").mkdir()
        self.assertEqual(self.label("extra", self.project(), "."), "App::Lib")
        self.assertEqual(self.label("Core", self.project(source_root="missing")), "App::Lib")

    def test_what_only_cmake_can_tell(self):
        """The arguments of the script replace it."""
        self.assertEqual(self.label("Core", self.project(name=None)), "Composer::Core::Lib")
        self.assertEqual(self.label("Core", self.project(source_root=None)), "App::Core::Lib")

    def test_namespace_root(self):
        """NAMESPACE_ROOT says where the folders of the label start."""
        for root, expected in (("..", "App::Utils::Lib"), (".", "App::Lib"),
                               ("${CMAKE_CURRENT_SOURCE_DIR}/../..", "App::Core::Utils::Lib")):
            with self.subTest(root=root):
                self.assertEqual(self.label("Core/Utils", self.project(), namespace_root=root), expected)
        self.assertIn("$", self.label("Core", self.project(), namespace_root="${SOMEWHERE}"))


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
# Tests of Single Steps
# =============================================================================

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
        self.assertEqual((found.public, found.private), ({'Composer::Dep::Dep'}, set()))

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
        self.assertEqual((found.public, found.private), (set(), {'Composer::Dep::Dep'}))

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
set(WHOLE ws2_32)
set(LIBS "${WHOLE}" winmm)
set(NAME Other::Name)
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
            'Composer::Dep::Dep',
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
        # The labels that nothing declares are those of libraries that are gone.
        patch = mock.patch.object(TargetRegistry, 'why_unsure', return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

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

    def rewrite(self, text, source='#include "Dep/Dep.hpp"\n', prune=False):
        """Regenerate the dependencies of the targets in the folder Lib.

        Args:
            text: Lib's CMakeLists.txt.
            source: Lib.cpp, which includes Dep by default.
            prune: Whether to remove what no include needs.

        Returns:
            The file as write_cmake_lists leaves it.
        """
        cmake_path = self.write('Lib/CMakeLists.txt', text)
        self.write('Lib/Lib.cpp', source)
        self.write('Lib/App.cpp', '')
        registry = copy.deepcopy(self.registry)
        tokens, self.parsed = parse_cmake_directory(cmake_path, self.root, registry)
        write_cmake_lists(
            cmake_path, tokens,
            [(target, regenerate_target(target, registry, prune=prune)[0])
             for target in self.parsed],
            registry)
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
                        '            Composer::Gone::Gone\n'
                        + block + ')\n')
                rewritten = self.rewrite(text)
                self.assertTrue(rewritten.endswith(block + ')\n'), rewritten)
                self.assertNotIn('Composer::Gone::Gone', rewritten)
                self.assertEqual(parse_targets(rewritten)[0].private_dependencies,
                                 ['Composer::Dep::Dep'])

    def test_an_executable_gets_a_plain_list(self):
        for rule in ('cpp_binary', 'cpp_test'):
            for keyword in ('', 'PRIVATE '):
                with self.subTest(rule=rule, keyword=keyword):
                    rewritten = self.rewrite(
                        f'{rule}(\n'
                        '    TARGET Main\n'
                        '    SOURCES Lib.cpp\n'
                        f'    DEPENDENCIES {keyword}Composer::Gone::Gone\n'
                        ')\n')
                    self.assertIn('    DEPENDENCIES\n        Composer::Dep::Dep\n', rewritten)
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
                ('cpp_test(TARGET Lib DEPENDENCIES Composer::Gone::Gone SOURCES Lib.cpp)\n',
                 f'cpp_test(TARGET Lib DEPENDENCIES {dep} SOURCES Lib.cpp)\n'),
                ('cpp_binary(\n  TARGET Lib\n  SOURCES Lib.cpp\n  DEPENDENCIES Composer::Gone::Gone)\n',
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
                ('cpp_binary(TARGET App SOURCES App.cpp DEPENDENCIES Composer::Gone::Gone)\n',
                 'cpp_binary(TARGET App SOURCES App.cpp)\n'),
                ('cpp_binary(\n  TARGET App\n  DEPENDENCIES\n    Composer::Gone::Gone\n  SOURCES App.cpp\n)\n',
                 'cpp_binary(\n  TARGET App\n  SOURCES App.cpp\n)\n'),
                ('cpp_binary(\n  TARGET App\n  SOURCES App.cpp\n  DEPENDENCIES Composer::Gone::Gone)\n',
                 'cpp_binary(\n  TARGET App\n  SOURCES App.cpp)\n'),
                # The end of the call must not become a part of the comment.
                ('cpp_binary(\n  TARGET App\n  SOURCES App.cpp  # only\n  DEPENDENCIES Composer::Gone::Gone)\n',
                 'cpp_binary(\n  TARGET App\n  SOURCES App.cpp  # only\n)\n')):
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
            '        PRIVATE ws2_32 Composer::Other::Plain Composer::Gone::Gone\n)\n')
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
        self.assertNotIn('DEPENDENCIES', self.rewrite(text, source='#include "Dep/Nowhere.hpp"\n',
                                                     prune=True))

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
                ('Lib.cpp ICONS more.cpp', ''), ('Lib.cpp LITERAL ICONS WINDOWS win.cpp', ''),
                ('Lib.cpp ${MORE}', ''), ('Lib.cpp "$<$<CONFIG:Debug>:Debug.cpp>"', ''),
                ('Lib.cpp gone.cpp', ''), ('Lib.cpp Made', ''), ('Lib.cpp', '#include DEP_HEADER\n'),
                ('Lib.cpp', 'import widgets;\n'), ('Lib.cpp', '#include "hidden.h"\n')):
            text = (f'genrule(TARGET Made TOOL make.py OUTPUTS made.cpp)\n'
                    f'cpp_library(TARGET Lib SOURCES PRIVATE {sources} DEPENDENCIES PUBLIC Composer::Dep::Dep)\n')
            stderr = io.StringIO()
            with self.subTest(sources=sources, source=source), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text, source=source, prune=True), text)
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
                '  cpp_library(TARGET ${name}Lib SOURCES PRIVATE Lib.cpp)\nendfunction()\n')
        self.assertEqual(self.rewrite(text), text)

    def test_a_comment_in_the_block_keeps_it(self):
        for block in ('    # The order matters.\n    Composer::Gone::Gone\n', '    Composer::Gone::Gone  # Old\n'):
            text = f'cpp_binary(\n  TARGET App\n  SOURCES Lib.cpp\n  DEPENDENCIES\n{block})\n'
            stderr = io.StringIO()
            with self.subTest(block=block), contextlib.redirect_stderr(stderr):
                self.assertEqual(self.rewrite(text), text)
                self.assertIn('App: its DEPENDENCIES hold a comment, so its dependencies are left as '
                              'declared. Add Composer::Dep::Dep. Remove Composer::Gone::Gone.',
                              stderr.getvalue())

    def test_a_comment_behind_the_block_stays(self):
        text = ('cpp_binary(\n  TARGET App\n  SOURCES Lib.cpp\n  DEPENDENCIES\n      fmt::fmt\n{}'
                '  # std::format needs GCC >= 13 -> WINDOWS\n  COPTS -g\n)\n')
        self.assertEqual(self.rewrite(text.format('')), text.format('      Composer::Dep::Dep\n'))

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
                self.registry.register_target(library(
                    _select_best_target(targets, package), headers=['some/header.h'],
                    third_party=True, package=package, package_targets=targets))
                text = 'cpp_binary(TARGET Lib SOURCES Lib.cpp%s)\n'
                before, after = (text % (names and ' DEPENDENCIES ' + names)
                                 for names in (declared, expected))
                self.assertEqual(self.rewrite(before, source='#include <some/header.h>\n'), after)
                _, found = regenerate_target(self.parsed[0], self.registry)
                self.assertEqual(bool(found.unnamed), not expected)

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
                        '            Composer::Gone::Gone\n'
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
                '    DEPENDENCIES PRIVATE Composer::Gone::Gone\n'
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
                '        Composer::Gone::Gone\n'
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
        self.assertNotIn('Composer::Gone::Gone', rewritten)
        self.assertTrue(
            rewritten.endswith('    FLAGS\n        --gen-object-api\n)\n'),
            rewritten)

    def test_interface_library_kind_ends_a_dependency_block(self):
        self.assertEqual(
            self.range_values('cpp_library(TARGET Lib DEPENDENCIES PUBLIC dep INTERFACE)'),
            ['DEPENDENCIES', 'PUBLIC', 'dep'])


class TestWholeRuns(unittest.TestCase):
    """What the script makes of a small project, whose library Core has core/core.h."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.setup_project()

    def setup_project(self):
        self.write('CMakeLists.txt', 'project(App LANGUAGES CXX)\n')
        self.write('Source/Core/CMakeLists.txt',
                   'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n')
        self.write('Source/Core/Include/core/core.h', '')

    def write(self, name, text=''):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def read(self, name):
        return (self.root / name).read_text(encoding='utf-8')

    def git(self, *arguments):
        subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.com',
                        '-c', 'commit.gpgsign=false', *arguments],
                       cwd=self.root, check=True, capture_output=True)

    def commit(self):
        """Put all files into a commit, the first one of a repository."""
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'Files')

    def run_script(self, *arguments, source='Source'):
        """Run the script, and return what it prints."""
        cmake_parser._project_in.cache_clear()
        cmake_file_sync._find_not_checked_out.cache_clear()
        output = io.StringIO()
        command = ['cmake_regenerate.py', '--source-dir', str(self.root / source), '--write', *arguments]
        with mock.patch('sys.argv', command), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            self.status = main()
        return output.getvalue().replace('\\', '/').replace(self.root.as_posix() + '/', '')

    def check(self, before, after=None, *arguments, main='#include "core/core.h"\n', says='',
              name='Source/Player/CMakeLists.txt', source='Source'):
        """Run the script on a program, and check what it writes and prints.

        Args:
            before: The CMakeLists.txt of the program, or only what follows its sources.
            after: The same afterwards, or None if it stays.
            arguments: More arguments for the script.
            main: The text of its main.cpp.
            says: What the output has to contain. If this is empty, it must not have any of the
                lists for the author.
            name: The file to write.
            source: The directory to scan.
        """
        def whole(text):
            return text if '(' in text else f'cpp_binary(TARGET Player SOURCES main.cpp{text})\n'

        self.write(name, whole(before))
        self.write('Source/Player/main.cpp', main)
        output = self.run_script(*arguments, source=source)
        self.assertEqual(self.read(name), whole(before if after is None else after), output)
        if says:
            self.assertIn(says, output)
        else:
            self.assertNotIn('  Source/', output)
            self.assertNotIn('Warning', output)
        return output

    # ---- Names

    def test_a_missing_dependency_is_added(self):
        self.check('', ' DEPENDENCIES App::Core::Core')
        self.check('', ' DEPENDENCIES App::Core::Core', '--namespace', 'App')
        self.check('', ' DEPENDENCIES App::Core::Core', source='.')

    def test_the_name_of_the_project(self):
        self.write('CMakeLists.txt', 'project(${NAME})\n')
        self.check('', says='Name it with --namespace')
        self.assertEqual(self.status, 1)
        self.check('', ' DEPENDENCIES Other::Core::Core', '--namespace', 'Other')
        self.write('CMakeLists.txt', 'project(App)\n')
        self.check('', ' DEPENDENCIES App::Core::Core', '--namespace', 'Other',
                   says='The labels begin with the name of the project, which is App and not Other')

    def test_another_project_below_the_source_root(self):
        self.write('Source/Sound/CMakeLists.txt', 'project(Sound)\n')
        self.write('Source/Sound/Source/Mix/CMakeLists.txt',
                   'cpp_library(TARGET Mix SOURCES PUBLIC mix.h)\n')
        self.write('Source/Sound/Source/Mix/Include/mix.h')
        self.check('', ' DEPENDENCIES Sound::Mix::Mix', main='#include <mix.h>\n')

    def test_the_source_root_and_header_dir_of_the_project(self):
        self.write('CMakeLists.txt', 'project(App)\ntargets_configure(HEADER_DIR include SOURCE_ROOT .)\n')
        self.write('Source/Core/include/core/core.h', '#include "deep/deep.h"\n')
        self.write('Source/Deep/CMakeLists.txt', 'cpp_library(TARGET Deep SOURCES PUBLIC deep/deep.h)\n')
        self.write('Source/Deep/include/deep/deep.h')
        self.check('', ' DEPENDENCIES App::Source::Core::Core')
        self.assertIn('DEPENDENCIES PUBLIC App::Source::Deep::Deep)', self.read('Source/Core/CMakeLists.txt'))

    def test_a_name_that_only_cmake_knows_is_not_written(self):
        self.write('Source/Core/CMakeLists.txt', 'get_filename_component(name . NAME)\n'
                   'cpp_library(TARGET ${name} SOURCES PUBLIC core/core.h)\n')
        self.check('', says="main.cpp: 'core/core.h': add the target that Source/Core/CMakeLists.txt "
                            "declares as ${name}")
        self.check(' DEPENDENCIES App::Core::Core', None, '--prune')

    # ---- Labels of libraries that are gone

    GONE = 'Nothing declares these dependencies any more:\n  App::Player::Player: '
    UNDECLARED = ('This tool finds nothing that declares these dependencies. Take out those that are gone:\n'
                  '  App::Player::Player: ')

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_a_label_whose_library_is_gone_is_taken_out(self):
        self.write('cmake/vendored.cmake', 'add_vendored(Zip)\n')
        for name in ('Old', 'Zip'):
            self.write(f'Source/{name}/CMakeLists.txt', f'cpp_library(TARGET {name} SOURCES PUBLIC a.h)\n')
        self.write('Source/Old/CMakeLists.txt', '# Never\ncpp_library(TARGET Old SOURCES PUBLIC a.h)\n')
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET First SOURCES PUBLIC core/core.h)\n')
        self.write('Source/Former/CMakeLists.txt', 'cpp_library(TARGET Core SOURCES PUBLIC a.h)\n')
        self.commit()
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET Renamed SOURCES PUBLIC core/core.h)\n')
        self.git('rm', '-q', 'Source/Former/CMakeLists.txt')
        self.git('commit', '-q', '-a', '-m', 'Another name, and one library less')
        for name in ('Old', 'Zip'):
            shutil.rmtree(self.root / 'Source' / name)
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n')
        for declared in ('App::Old::Old', 'App::Core::Renamed', 'App::Core::First', 'App::Former::Core'):
            with self.subTest(declared=declared):
                self.check(f' DEPENDENCIES {declared}', ' DEPENDENCIES App::Core::Core',
                           says=self.GONE + declared)
        # Nothing ever declared these, although a library or a program of the name is elsewhere. Another
        # command can declare the last one.
        for declared in ('App::Old::Never', 'App::Vendored::Core', 'App::Former::Player', 'App::Zip::Zip'):
            with self.subTest(declared=declared):
                self.check(f' DEPENDENCIES {declared}', f' DEPENDENCIES {declared} App::Core::Core',
                           says=self.UNDECLARED + declared)

    def test_without_git_a_label_is_only_listed(self):
        for declared in ('App::Old::Old', 'App::Former::Core'):
            self.check(f' DEPENDENCIES {declared}', f' DEPENDENCIES {declared} App::Core::Core',
                       says=self.UNDECLARED + declared)
        # There can be a repository, but no program that reads it.
        (self.root / '.git').mkdir()
        with mock.patch.dict(os.environ, PATH=''):
            self.check(' DEPENDENCIES App::Old::Old', ' DEPENDENCIES App::Old::Old App::Core::Core',
                       says=self.UNDECLARED + 'App::Old::Old')

    @unittest.skipIf(os.name == 'nt', 'needs symbolic links')
    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_a_checkout_can_be_reached_through_a_link(self):
        project = self.root / 'real'
        (self.root / 'link').symlink_to('real')
        self.root = project
        self.setup_project()
        self.write('Source/Json/CMakeLists.txt', 'cpp_library(TARGET Json SOURCES PUBLIC json.h)\n')
        self.write('Source/Json/Include/json.h')
        self.write('Source/Old/CMakeLists.txt', 'cpp_library(TARGET Json SOURCES PUBLIC json.h)\n')
        self.commit()
        self.git('rm', '-q', 'Source/Old/CMakeLists.txt')
        self.root = project.parent / 'link'
        self.check(' DEPENDENCIES App::Old::Json App::Core::Core', ' DEPENDENCIES App::Core::Core',
                   says=self.GONE + 'App::Old::Json')

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_a_label_that_another_file_declares_stays(self):
        self.write('CMakeLists.txt', 'project(App LANGUAGES CXX)\nadd_library(App::ThirdParty::Lua ALIAS lua)\n')
        self.write('zip/CMakeLists.txt', 'add_library(${PROJECT_NAME}::External::Zip ALIAS zip)\n')
        self.write('third_party/json/CMakeLists.txt', 'cpp_library(TARGET Json NAMESPACE_ROOT ../..)\n')
        self.write('cmake/aliases.cmake', 'function(name)\n  add_library(${a}::${b}::${c} ALIAS ${c})\n'
                   'endfunction()\nforeach(tool Cook Pack)\n  add_library(App::Tools::${tool} ALIAS ${tool})\n'
                   'endforeach()\n')
        self.write('Source/Core/more.cmake', 'cpp_library(TARGET More SOURCES PUBLIC more.h)\n')
        self.commit()
        for declared in ('App::ThirdParty::Lua', 'App::External::Zip', 'App::third_party::json::Json',
                         'App::Tools::Cook', 'App::Core::More'):
            with self.subTest(declared=declared):
                output = self.check(f' DEPENDENCIES {declared} App::Core::Core')
                self.assertNotIn('declares these dependencies', output)
        # A library that a commit had can live on in a file that this tool does not follow, or not read.
        self.write('Source/Zip/CMakeLists.txt', 'cpp_library(TARGET Zip SOURCES PUBLIC zip.h)\n')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'Zip')
        (self.root / 'Source/Zip/CMakeLists.txt').unlink()
        for text in ('cpp_library(TARGET Zip SOURCES PUBLIC zip.h)\n', 'my_library(Zip)\n', 'add_library(\n'):
            with self.subTest(text=text):
                self.write('cmake/zip.cmake', text)
                self.check(' DEPENDENCIES App::Zip::Zip App::Core::Core', says=self.UNDECLARED + 'App::Zip::Zip')
        self.write('cmake/zip.cmake', '')
        self.check(' DEPENDENCIES App::Zip::Zip App::Core::Core', ' DEPENDENCIES App::Core::Core',
                   says=self.GONE + 'App::Zip::Zip')
        # There is another library of that name, but not one that this tool can judge.
        self.write('Source/Json/CMakeLists.txt', 'cpp_library(TARGET Json SOURCES PUBLIC json.h)\n')
        self.write('Source/Json/Include/json.h')
        self.check(' DEPENDENCIES App::Old::Json App::Core::Core', says=self.UNDECLARED + 'App::Old::Json')

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_a_library_can_move_out_of_sight(self):
        project = self.root
        self.root = project / 'module'
        self.write('CMakeLists.txt', 'add_library(json STATIC json.cpp)\n'
                   'add_library(App::Json::Json ALIAS json)\n')
        self.commit()
        self.root = project / 'project'
        self.setup_project()
        libraries = {'Json': 'cpp_library(TARGET Json SOURCES PUBLIC json/json.h)\n',
                     'Plain': 'cpp_library(TARGET Plain SOURCES PUBLIC plain/one.h)\n',
                     'Folder': 'cpp_library(TARGET Folder SOURCES PUBLIC one.h INCLUDES PUBLIC ..)\n',
                     'Zip': 'cpp_library(TARGET Zip SOURCES PUBLIC ${headers})\n',
                     'Data': 'flatbuffer_cpp_library(TARGET Data SCHEMAS data/one.fbs)\n'}
        for name, text in libraries.items():
            self.write(f'Source/{name}/CMakeLists.txt', text)
        self.commit()
        self.git('rm', '-q', *(f'Source/{name}/CMakeLists.txt' for name in libraries))
        allow = ('-c', 'protocol.file.allow=always')
        self.git(*allow, 'submodule', 'add', '-q', '../module', 'External/json')
        self.git('commit', '-q', '-m', 'Json has a repository of its own')
        before, core = ' DEPENDENCIES {} App::Core::Core', '#include "core/core.h"\n'
        self.check(before.format('App::Json::Json'))
        # An ignored folder can have a library, too. A header that is still included speaks for that.
        for label, header in (('App::Zip::Zip', 'some.h'), ('App::Data::Data', 'Data/data/one_generated.h'),
                              ('App::Data::Data', 'data/one.fbs'), ('App::Folder::Folder', 'Any/one.h')):
            with self.subTest(header=header):
                self.check(before.format(label), main=f'#include <{header}>\n' + core,
                           says=f'{self.UNDECLARED}{label} (main.cpp still includes {header})\n')
        for label, header in (('App::Data::Data', 'curl/curl.h'), ('App::Folder::Folder', 'curl/curl.h'),
                              ('App::Plain::Plain', 'curl/one.h')):
            with self.subTest(label=label):
                self.check(before.format(label), ' DEPENDENCIES App::Core::Core',
                           main=f'#include <{header}>\n' + core, says=self.GONE + label)
        self.check(' ${more}' + before.format('App::Data::Data'), main=core, says=(
            self.UNDECLARED + 'App::Data::Data (this tool cannot tell what ${more} includes)\n'))
        self.git('submodule', 'deinit', '-q', '-f', '--all')
        self.assertIn('External/json is not checked out)', self.check(
            before.format('App::Data::Data'), says=self.UNDECLARED + 'App::Data::Data (the submodule '))
        self.git('rm', '-q', '-f', 'External/json', '.gitmodules')
        self.write('CMakeLists.txt', 'project(App LANGUAGES CXX)\ntargets_configure(SOURCE_ROOT .)\n')
        self.check(' DEPENDENCIES App::Source::Data::Data App::Source::Core::Core',
                   main='#include "Source/Data/data/one_generated.h"\n' + core,
                   says='one_generated.h)\n'.join(('(main.cpp still includes Source/Data/data/', '')))

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_what_is_not_checked_out_is_not_gone(self):
        project = self.root
        self.root = project / 'module'
        self.write('CMakeLists.txt', 'cpp_library(TARGET Engine SOURCES PUBLIC engine.h)\n')
        self.commit()
        self.root = project / 'project'
        self.setup_project()
        for name in ('Engine', 'Sparse'):
            self.write(f'Source/Other/{name}/CMakeLists.txt', f'cpp_library(TARGET {name} SOURCES PUBLIC a.h)\n')
            self.write(f'Source/Other/{name}/Include/a.h')
        self.write('Source/Sparse/CMakeLists.txt', 'cpp_library(TARGET Sparse SOURCES PUBLIC sparse.h)\n')
        self.commit()
        self.git('-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', '../module', 'Source/Engine')
        self.git('submodule', 'deinit', '-q', '-f', '--all')
        self.git('update-index', '--skip-worktree', 'Source/Sparse/CMakeLists.txt')
        (self.root / 'Source/Sparse/CMakeLists.txt').unlink()
        self.assertIn('Source/Engine is not checked out)', self.check(
            ' DEPENDENCIES App::Engine::Engine App::Core::Core',
            says=self.UNDECLARED + 'App::Engine::Engine (the submodule '))
        self.check(' DEPENDENCIES App::Sparse::Sparse App::Core::Core',
                   says=self.UNDECLARED + 'App::Sparse::Sparse (this is a sparse checkout)')

    def test_a_label_that_this_tool_cannot_judge_stays(self):
        for declared, core in (
                # The top directory is not scanned.
                ('App::Config', ''),
                # A file that this one includes can declare it, a function, and a loop.
                ('App::Core::Hidden', 'include(core.cmake)\n'),
                ('App::Core::Hidden', 'function(declare)\n  cpp_library(TARGET Hidden)\nendfunction()\n'),
                ('App::Core::Hidden', 'my_library(Hidden)\n'),
                ('App::Core::Hidden', 'foreach(name Hidden)\n  cpp_library(TARGET ${name}Core)\n'
                 'endforeach()\nadd_custom_target(Hidden)\n'),
                ('App::Core::Hidden', 'embed_binary(TARGET Hidden FILES a.png)\n'),
                ('App::Core::Hidden', 'add_library(hidden STATIC a.cpp)\nadd_library(App::Core::Hidden ALIAS hidden)\n'),
                # So can a function that is called here.
                ('App::Tools::NetLib', 'macro(tool name)\n  cpp_library(TARGET ${name}Lib)\nendmacro()\n'),
                # Other packages
                ('Boost::asio::ssl', ''), ('fmt::fmt', ''), ('ws2_32', ''),
                ('"App::Old::A;App::Old::B"', '')):
            with self.subTest(declared=declared, core=core):
                self.write('Source/Core/CMakeLists.txt',
                           core + 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n')
                self.check(f' DEPENDENCIES {declared} App::Core::Core')
                self.check(f' DEPENDENCIES {declared} App::Core::Core', None, '--prune')

    def test_an_unreadable_file_keeps_every_label(self):
        self.write('Source/Broken/CMakeLists.txt', 'cpp_library(TARGET Broken\n')
        self.check(' DEPENDENCIES App::Old::Old App::Core::Core', says='Could not read Source/Broken')
        self.write('Source/Broken/CMakeLists.txt',
                   'cpp_library(${arguments})\ncpp_library(TARGET B SOURCES PUBLIC b.h)\n')
        self.write('Source/Broken/Include/b.h')
        self.check(' DEPENDENCIES App::Old::Old', ' DEPENDENCIES App::Old::Old App::Broken::B',
                   main='#include <b.h>\n', says='Source/Broken/CMakeLists.txt: Missing TARGET')

    # ---- Dependencies that no include needs

    def test_unneeded_dependencies_go_only_with_prune(self):
        self.check(' DEPENDENCIES App::Core::Core', main='', says=(
            'No include needs these dependencies. --prune takes all of them out, also those that have another '
            'reason:\n  App::Player::Player: App::Core::Core'))
        self.check(' DEPENDENCIES App::Core::Core', '', '--prune', main='',
                   says='No include needs these dependencies:\n  App::Player::Player: App::Core::Core')

    def test_a_target_without_files_keeps_its_dependencies(self):
        for call in ('cpp_library(TARGET All INTERFACE DEPENDENCIES PUBLIC App::Core::Core)\n',
                     'cpp_binary(TARGET Player DEPENDENCIES App::Core::Core)\n'):
            with self.subTest(call=call):
                self.check(call, None, '--prune')

    def test_a_call_that_this_tool_cannot_read_completely_loses_nothing(self):
        for call in ('set(common COPTS -O1)\ncpp_binary(TARGET Player SOURCES main.cpp ${common} '
                     'DEPENDENCIES App::Core::Core)\n',
                     'cpp_binary(TARGET Player SOURCES main.cpp ICONS more.cpp DEPENDENCIES App::Core::Core)\n',
                     'cpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES App::Core::Core)\n'
                     'if(UNIX)\n  target_sources(Player PRIVATE posix.cpp)\nendif()\n',
                     'cpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES App::Core::Core)\n'
                     'add_version_file(Player)\n'):
            with self.subTest(call=call):
                self.check(call, None, '--prune', main='',
                           says='Player: No include needs App::Core::Core, but this tool cannot tell what ')

    def test_a_library_that_can_offer_more_than_it_lists_stays(self):
        genrule = 'genrule(TARGET Made TOOL make.py {} OUTPUTS {})\n'
        library = 'cpp_library(TARGET Core {} SOURCES PUBLIC {})\n'
        for core in (
                genrule.format('FOR_EACH ${files}', '<STEM>.h') + library.format('', 'Made'),
                genrule.format('', '${outputs}') + library.format('', 'Made'),
                genrule.format('FOR_EACH Other', '<STEM>.h') + library.format('', 'Made'),
                genrule.format('OUTPUT_DIRECTORIES all', 'a.h') + library.format('', 'Made'),
                library.format('', '${headers}'), library.format('HEADER_DIR ${somewhere}', 'a.h'),
                library.format('INCLUDES PUBLIC vendor', 'a.h'),
                library.format('', 'a.h') + 'target_sources(Core PUBLIC FILE_SET HEADERS FILES made.h)\n',
                library.format('', 'a.h') + 'target_include_directories(Core PUBLIC vendor)\n',
                library.format('', 'a.h') + 'add_vendored_headers(Core)\n',
                # A library that hands on another one
                library.format('', 'a.h').replace(')', ' DEPENDENCIES PUBLIC Vendor::json)', 1),
                'cpp_library(TARGET Core INTERFACE DEPENDENCIES PUBLIC Vendor::json)\n',
                'flatbuffer_cpp_library(TARGET Core SCHEMAS a.fbs SCHEMA_ROOT_DIR ${somewhere})\n'):
            with self.subTest(core=core):
                self.write('Source/Core/Include/a.h')
                self.write('Source/Core/CMakeLists.txt', core)
                self.check(' DEPENDENCIES App::Core::Core', None, '--prune', main='#include "made.h"\n',
                           says="No target offers these headers. List them in one, or name their folder and its "
                                "target with --include-dir <folder>=<target>:\n  Source/Player/main.cpp: 'made.h'")

    def test_a_target_that_offers_nothing_else_can_go(self):
        self.write('Source/Core/CMakeLists.txt',
                   'genrule(TARGET Made TOOL make.py FOR_EACH a.txt OUTPUTS <STEM>.h WINDOWS b.h)\n'
                   'cpp_library(TARGET Core SOURCES PUBLIC Made)\n')
        self.check(' DEPENDENCIES App::Core::Core', None, '--prune', main='#include "a.h"\n')
        self.check(' DEPENDENCIES App::Core::Core', '', '--prune', main='#include "c.h"\n',
                   says="main.cpp: 'c.h'")

    def test_generated_headers_count(self):
        self.write('Source/Core/CMakeLists.txt',
                   'cpp_library(TARGET Core SHARED EXPORT_HEADER SOURCES PUBLIC core/core.h)\n')
        self.check('', ' DEPENDENCIES App::Core::Core', main='#include "core_export.h"\n')
        self.write('Source/Schemas/CMakeLists.txt',
                   'flatbuffer_cpp_library(TARGET Game SCHEMAS a/map.fbs INCLUDE_PREFIX game)\n'
                   'flatbuffer_cpp_library(TARGET Own SCHEMAS a/own.fbs SCHEMA_ROOT_DIR a)\n')
        self.check('', ' DEPENDENCIES App::Schemas::Game', main='#include "game/Schemas/a/map_generated.h"\n')
        self.check('', ' DEPENDENCIES App::Schemas::Own', main='#include "own_generated.h"\n')

    def test_a_schema_that_includes_one_beside_it(self):
        self.write('Source/Schemas/a/map.fbs', 'include "own.fbs";\ninclude "tile.fbs";\n')
        self.write('Source/Schemas/a/own.fbs')
        self.write('Source/Schemas/a/tile.fbs')
        self.write('Source/Schemas/CMakeLists.txt', 'flatbuffer_cpp_library(TARGET Tiles SCHEMAS a/tile.fbs)\n')
        schemas = 'flatbuffer_cpp_library(TARGET Game SCHEMAS ../Schemas/a/map.fbs ../Schemas/a/own.fbs{})\n'
        self.check(schemas.format(''), schemas.format(' DEPENDENCIES App::Schemas::Tiles'))

    # ---- Headers that several targets offer

    def test_the_own_header_comes_first(self):
        self.write('Source/Other/CMakeLists.txt',
                   'cpp_library(TARGET Other SOURCES PUBLIC types.h core/core.h)\n')
        self.write('Source/Other/Include/types.h')
        self.write('Source/Other/Include/core/core.h')
        self.write('Source/Player/types.h')
        for main_text in ('#include "types.h"\n', '#include <types.h>\n'):
            self.check('cpp_binary(TARGET Player SOURCES main.cpp types.h)\n', main=main_text)
        # One beside the source comes before a library, even if no list names it.
        self.check('', main='#include "types.h"\n', says="main.cpp: 'types.h'")
        self.check('', ' DEPENDENCIES App::Other::Other', main='#include <types.h>\n')

    def test_the_folders_of_a_target_come_before_libraries(self):
        self.write('Source/Core/core.cpp', '#include "core/core.h"\n')
        # A program with the files of the library, but not with its definitions
        program = 'cpp_binary(TARGET Player SOURCES main.cpp ../Core/core.cpp{} INCLUDES {}{})\n'
        for folder in ('../Core/Include', '${core}/Include'):
            self.check(program.format(' ../Core/Include/core/core.h', folder, ''))
        # A header of another target needs that target, whatever the folders are.
        needed = program.format('', '../Core/Include', ' DEPENDENCIES App::Core::Core')
        self.check(program.format('', '../Core/Include', ''), needed)
        self.check(needed, None, '--prune')
        self.check(program.format(' ../Core/Include/core/core.h', '${core}/Include',
                                  ' DEPENDENCIES App::Core::Core'), None, '--prune')
        # The library lists a header of a folder that only it has in INCLUDES, and so does another one.
        self.write('Source/Player/Internal/config.h')
        for folder in ('Internal', '${CMAKE_CURRENT_SOURCE_DIR}/Internal', '${internal}'):
            library = (f'cpp_library(TARGET Player SOURCES PRIVATE main.cpp Internal/config.h INCLUDES PRIVATE '
                       f'{folder})\n')
            self.check(library, main='#include "config.h"\n')
        self.write('Source/Net/CMakeLists.txt', 'cpp_library(TARGET Net SOURCES PUBLIC config.h)\n')
        self.write('Source/Net/Include/config.h')
        self.check(library, main='#include "config.h"\n')
        library = 'cpp_library(TARGET Player SOURCES PRIVATE main.cpp Internal/config.h{})\n'
        self.check(library.format(''), library.format(' DEPENDENCIES PRIVATE App::Net::Net'),
                   main='#include "config.h"\n')
        # Nothing tells what a header that no list names includes.
        self.write('Source/Net/CMakeLists.txt')
        self.check('cpp_binary(TARGET Player SOURCES main.cpp INCLUDES Internal DEPENDENCIES App::Core::Core)\n',
                   None, '--prune', main='#include "config.h"\n', says='cannot tell what config.h includes')

    def test_a_header_of_the_system_comes_before_a_library(self):
        self.write('Source/Math/CMakeLists.txt', 'cpp_library(TARGET Math SOURCES PUBLIC math.h)\n')
        self.write('Source/Math/Include/math.h')
        self.check('', main='#include <math.h>\n')
        self.check('', ' DEPENDENCIES App::Math::Math', main='#include "math.h"\n')
        # Those that have the library get its header.
        self.check(' DEPENDENCIES App::Math::Math', None, '--prune', main='#include <math.h>\n')
        # A package can bring what a system lacks.
        self.write('vendor/pthread.h')
        self.check('', ' DEPENDENCIES pthreads::pthreads', '--include-dir',
                   f'{self.root}/vendor=pthreads::pthreads', main='#include <pthread.h>\n')

    def test_what_a_target_declares_comes_before_other_offers(self):
        self.write('Source/Core/Fake/CMakeLists.txt',
                   'cpp_library(TARGET FakeCore SOURCES PUBLIC core/core.h)\n')
        self.write('Source/Core/Fake/Include/core/core.h')
        for declared in (' DEPENDENCIES App::Core::Core', ' DEPENDENCIES App::Core::Fake::FakeCore',
                         ' DEPENDENCIES App::Core::Fake::FakeCore App::Core::Core'):
            with self.subTest(declared=declared):
                self.check(declared, None, '--prune')
        self.check('', says="main.cpp: 'core/core.h': add one of App::Core::Core, App::Core::Fake::FakeCore")
        choice = ('if(WIN32)\n  set(core App::Core::Core)\nelse()\n  set(core App::Core::Fake::FakeCore)\n'
                  'endif()\ncpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES ${core})\n')
        self.check(choice, None, '--prune')

    def test_a_library_hands_on_a_package(self):
        packages = self.root / 'packages'
        self.write('packages/curl_x64-linux/include/curl/curl.h')
        self.write('packages/curl_x64-linux/share/curl/CURLTargets.cmake',
                   'add_library(CURL::libcurl STATIC IMPORTED)\n')
        self.write('Source/Net/CMakeLists.txt', 'cpp_library(TARGET Net SOURCES PUBLIC net/net.h '
                   'DEPENDENCIES PUBLIC App::Wrapper::Wrapper)\n')
        self.write('Source/Net/Include/net/net.h')
        wrapper = 'cpp_library(TARGET Wrapper INTERFACE DEPENDENCIES {} CURL::libcurl)\n'
        self.write('Source/Wrapper/CMakeLists.txt', wrapper.format('PUBLIC'))
        for library in ('App::Net::Net', 'App::Wrapper::Wrapper'):
            self.check(f' DEPENDENCIES {library}', None, '--prune', '--vcpkg-dir', str(packages),
                       main='#include <curl/curl.h>\n')
        self.write('Source/Wrapper/CMakeLists.txt', wrapper.format('PRIVATE'))
        self.check(' DEPENDENCIES App::Wrapper::Wrapper', ' DEPENDENCIES App::Wrapper::Wrapper CURL::libcurl',
                   '--vcpkg-dir', str(packages), main='#include <curl/curl.h>\n',
                   says='No include needs these dependencies')

    def test_what_may_hand_on_a_package_is_a_question(self):
        packages = self.root / 'packages'
        for name, header, target in (('curl', 'curl/curl.h', 'CURL::libcurl'), ('fmt', 'fmt/format.h', 'fmt::fmt')):
            self.write(f'packages/{name}_x64-linux/include/{header}')
            self.write(f'packages/{name}_x64-linux/share/{name}/{name}Targets.cmake',
                       f'add_library({target} STATIC IMPORTED)\n')
        self.write('Source/Net/Include/net/net.h')
        library = 'cpp_library(TARGET Net SOURCES PUBLIC net/net.h{})\n'
        links = library.format('') + 'target_link_libraries(Net {})\n'
        arguments = ('--vcpkg-dir', str(packages))
        before, after = ' DEPENDENCIES App::Net::Net', ' DEPENDENCIES App::Net::Net CURL::libcurl'
        for text, says in (
                # These hand it on.
                ('set(libraries CURL::libcurl)\n' + library.format(' DEPENDENCIES PUBLIC ${libraries}'), None),
                (library.format(' DEPENDENCIES PUBLIC "$<$<CONFIG:Debug>:fmt::fmt;CURL::libcurl>"'), None),
                (links.format('PUBLIC CURL::libcurl'), None), (links.format('CURL::libcurl'), None),
                (links.format('PRIVATE z INTERFACE CURL::libcurl'), None),
                # These may do so, because one package can bring another one.
                (library.format(' DEPENDENCIES PUBLIC fmt::fmt'), 'App::Net::Net'),
                (library.format(' DEPENDENCIES PUBLIC Other::Library'), 'App::Net::Net'),
                (library.format(' DEPENDENCIES PUBLIC ${libraries}'), 'App::Net::Net'),
                # These do not.
                (library.format(' DEPENDENCIES PUBLIC Threads::Threads ws2_32 PRIVATE fmt::fmt'), ''),
                ('set(libraries CURL::libcurl)\nset(libraries ws2_32)\n'
                 + library.format(' DEPENDENCIES PUBLIC ${libraries}'), ''),
                (links.format('PRIVATE CURL::libcurl'), '')):
            with self.subTest(text=text):
                self.write('Source/Net/CMakeLists.txt', text)
                says = says and f"'curl/curl.h': add CURL::libcurl, unless {says} hands it on"
                self.check(before, after if says == '' else None, *arguments, main='#include <curl/curl.h>\n',
                           says=says or 'Done!')
        self.check(' DEPENDENCIES fmt::fmt', ' DEPENDENCIES fmt::fmt CURL::libcurl', *arguments,
                   main='#include <curl/curl.h>\n', says='No include needs')

    def test_a_library_that_a_condition_can_leave_out(self):
        text = 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n'
        needed = ' DEPENDENCIES App::Core::Core'
        says = "'core/core.h': add App::Core::Core. Mind that it is missing if({})"
        for before, after, condition in (
                ('if(WIN32 AND (A OR B))\n', 'endif()\n', 'NOT WIN32'),
                ('if(A AND (B OR C))\n', 'endif()\n', 'NOT A'),
                ('if(NOT (A OR B))\n', 'endif()\n', 'A'),
                ('if(NOT A AND B)\n', 'endif()\n', 'A'),
                ('if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")\n', 'endif()\n', 'CMAKE_SYSTEM_NAME STREQUAL "Linux"'),
                ('if(WIN32)\nelseif(APPLE)\n', 'endif()\n', 'WIN32'),
                ('if(A)\n  if(WIN32 AND (B OR C))\n  else()\n  endif()\nelse()\n', 'endif()\n', 'A'),
                ('if(EMSCRIPTEN)\n  return()\nendif()\n', '', 'EMSCRIPTEN')):
            with self.subTest(before=before):
                self.write('Source/Core/CMakeLists.txt', before + text + after)
                self.check('', says=says.format(condition))
                program = f'{before}cpp_binary(TARGET Player SOURCES main.cpp{{}})\n{after}'
                self.check(program.format(''), program.format(needed))
        for core in ('if(NOT TARGET Core)\n' + text + 'endif()\n', 'if(A)\n  set(a b)\nendif()\n' + text,
                     'if(TARGET "App::Core::Core")\n  return()\nendif()\n' + text,
                     'if(TARGET Core)\n  set(a b)\nelse()\n' + text + 'endif()\n',
                     'if(WIN32)\n' + text + 'else()\n' + text + 'endif()\n',
                     'if(WIN32)\n' + text + 'elseif(APPLE)\n' + text + 'else()\n' + text + 'endif()\n',
                     'if(WIN32)\n' + text + '  return()\nendif()\n' + text,
                     'if(WIN32)\n' + text + 'endif()\nif(NOT WIN32)\n' + text + 'endif()\n',
                     'if(WIN32)\n  if(A)\n' + text + '  else()\n' + text + '  endif()\nelse()\n' + text + 'endif()\n',
                     'if(NOT TARGET Extra)\n' + text + 'cpp_library(TARGET Extra)\nendif()\n',
                     'if(TARGET Extra)\n  return()\nendif()\n' + text + 'add_library(Extra INTERFACE)\n',
                     'function(name)\n  if(A)\n    return()\n  endif()\nendfunction()\n' + text):
            with self.subTest(core=core):
                self.write('Source/Core/CMakeLists.txt', core)
                self.check('', needed)
        for core, condition in (
                ('if(WIN32)\n' + text + 'elseif(APPLE)\n' + text + 'endif()\n', 'NOT WIN32 AND NOT APPLE'),
                ('if(UNIX)\nelseif(WIN32)\n' + text + 'else()\n' + text + 'endif()\n', 'UNIX'),
                ('if(A)\nif(WIN32)\n' + text + 'else()\n' + text + 'endif()\nendif()\n', 'NOT A'),
                ('if(A)\n' + text + 'else()\nif(B)\n' + text + 'endif()\nendif()\n', 'NOT A AND NOT B'),
                ('if(NOT TARGET Qt::Core2)\n' + text + 'endif()\n', 'TARGET Qt::Core2'),
                ('add_library(Extra INTERFACE)\nif(NOT TARGET Extra)\n' + text + 'endif()\n', 'TARGET Extra')):
            with self.subTest(core=core):
                self.write('Source/Core/CMakeLists.txt', core)
                self.check('', says=says.format(condition))
        self.write('Source/Core/CMakeLists.txt', 'if(BUILD_TESTING)\n' + text + 'endif()\n')
        self.check('', says=says.format('NOT BUILD_TESTING'))
        test = 'cpp_test(TARGET Player SOURCES main.cpp{})\n'
        self.check(test.format(''), test.format(needed))
        # Whoever asks for the library does not need it to be there always.
        self.write('Source/Core/CMakeLists.txt', 'if(WIN32)\n' + text + 'endif()\n')
        for asks in ('if(TARGET Core)\n{}endif()\n', 'if(NOT TARGET "App::Core::Core")\n  return()\nendif()\n{}'):
            with self.subTest(asks=asks):
                self.check(asks.format(test.format('')), asks.format(test.format(needed)))
        # Where the test is, the library never is. That is for CMake to say.
        self.write('Source/Core/CMakeLists.txt', 'if(NOT BUILD_TESTING)\n' + text + 'endif()\n')
        self.check(test.format(''), test.format(needed))
        # Too many to try them all
        self.write('Source/Core/CMakeLists.txt', 'if({})\n{}endif()\n'.format(
            ' OR '.join(f'A{index} AND B{index}' for index in range(20)), text))
        self.check('', says='add App::Core::Core. Mind that a condition can leave it out')

    def test_a_directory_that_a_condition_can_leave_out(self):
        top = 'project(App LANGUAGES CXX)\n{}add_subdirectory(Source/Player)\n'
        needed = ' DEPENDENCIES App::Core::Core'
        says = "'core/core.h': add App::Core::Core. Mind that it is missing if({})"

        def check(text, condition='', name='CMakeLists.txt'):
            with self.subTest(text=text):
                self.write(name, text)
                self.check('', None if condition else needed, says=condition and says.format(condition))

        for command in ('add_subdirectory(Source/Core)', 'add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/Source/Core" c)',
                        'add_subdirectory(${PROJECT_SOURCE_DIR}/Source/Core)',
                        'foreach(name Net Core)\n  add_subdirectory(${CMAKE_CURRENT_LIST_DIR}/Source/${name})\n'
                        'endforeach()',
                        'set(names Net)\nforeach(name IN ITEMS Core)\n  add_subdirectory(Source/${name})\nendforeach()',
                        'import_subdirectory(Core)', 'import_subdirectory(Source/Core)',
                        'find_targets()', 'find_targets(NAME CMakeLists.txt DIRECTORY Source)'):
            check(top.format(f'if(WIN32)\n  {command}\nendif()\n'), 'NOT WIN32')
            check(top.format(f'if(NOT TARGET Other)\n  {command}\nendif()\n'))
            check(top.format(f'if(WIN32)\n  {command}\nelse()\n  {command}\nendif()\n'))
        for name in ('name', 'names'):
            check('project(App LANGUAGES CXX)\nset(names Core)\nlist(APPEND names Player)\nif(WIN32)\n'
                  f'  foreach({name} IN LISTS none names)\n    add_subdirectory(Source/${{{name}}})\n  endforeach()\n'
                  'endif()\nadd_subdirectory(Source/Player)\n', 'NOT WIN32')
        loop = 'foreach(name IN LISTS names)\n  add_subdirectory(Source/${name})\nendforeach()\n'
        check(top.format(f'set(names "Net;Core")\nif(WIN32)\n{loop}endif()\n'), 'NOT WIN32')
        for name in ('CMAKE_SOURCE_DIR', 'App_SOURCE_DIR'):
            check(top.format(f'if(WIN32)\n  add_subdirectory(${{{name}}}/Source/Core)\nendif()\n'), 'NOT WIN32')
        # A return() in an if() says nothing about a variable further below.
        check(top.format('') + f'if(A)\n  return()\nendif()\nset(names Core)\nlist(APPEND names Net)\n{loop}', 'A')
        # This changes the variable for the file above only.
        check(top.format(f'set(names Core)\nset(names Net PARENT_SCOPE)\nif(WIN32)\n{loop}endif()\n'), 'NOT WIN32')
        # Only CMake knows what these names are.
        for first, change in (('Net', 'list(APPEND names Core)'), ('Net', 'set(names Core)'),
                              ('Core', 'set(names Net)'), ('Core', 'list(REMOVE_ITEM names Core)')):
            check(top.format(f'set(names {first})\nif(WIN32)\n  {change}\nendif()\n'
                             'if(A)\n  add_subdirectory(Source/${names})\nendif()\n'))
        add = 'if(WIN32)\n  add_subdirectory(Source/Core)\nendif()\n'
        for command in ('targets_import_all()', 'import_all(.)', 'import_all(Core/..)',
                        'import_all("${CMAKE_CURRENT_LIST_DIR}/Source")', 'find_targets(DIRECTORY Source)'):
            check(top.format(f'{add}{command}\n'))
            # A label imports the directory, too.
            check(top.format(f'if(APPLE)\n  {command}\nendif()\n'),
                  'NOT APPLE' if command.startswith('find') else '')
        check(top.format(f'{add}if(APPLE)\n  targets_import_all()\nendif()\n'), 'NOT WIN32 AND NOT APPLE')
        for command in ('import_all(Player)', 'import_all(Core)', 'targets_configure(SOURCE_ROOT Source)',
                        'find_targets(DIRECTORY Source/Player)'):
            check(top.format(f'{add}{command}\n'), 'NOT WIN32')
        # The user gives the rest of these names, so they do not mean a folder that is there.
        empty = 'set(MORE "" CACHE STRING "Something else")\n'
        for command in ('add_subdirectory(Source/Core/${MORE})', 'import_subdirectory("Core/${MORE}")', 'import_all(${MORE})',
                        'add_subdirectory("${PROJECT_SOURCE_DIR}/Source/Core/${MORE}")', 'find_targets(DIRECTORY ${MORE})',
                        'find_targets(NAME CMakeLists.txt DIRECTORY Source/${MORE})', 'add_subdirectory(Source/Core/${MORE}/)'):
            check(top.format(f'{empty}if(MORE)\n  {command}\nendif()\n'))
        for asked in ('NOT MORE STREQUAL ""', 'WIN32 AND NOT "${MORE}" STREQUAL ""', 'NOT "" STREQUAL MORE', '"${MORE}" STREQUAL Net',
                      'MORE IN_LIST PARTS', 'WIN32 AND "${MORE}" IN_LIST PARTS', 'MORE MATCHES "^(Net|Audio)$"'):
            check(top.format(f'{empty}if({asked})\n  add_subdirectory(Source/Core/${{MORE}})\nendif()\n'))
        # They do where a call with an empty variable runs.
        for asked, missing in (('WIN32', 'NOT WIN32'), ('NOT MORE', 'MORE'), ('MORE OR WIN32', 'NOT MORE AND NOT WIN32'),
                               ('NOT MORE IN_LIST PARTS', 'MORE IN_LIST PARTS'),
                               *((term, f'NOT {term}') for term in (
                                   'MORE STREQUAL ""', '"" STREQUAL "${MORE}"', 'MORE STREQUAL [[]]', 'DEFINED MORE',
                                   'MORE MATCHES "^$"', 'EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/Source/Core/${MORE}"'))):
            check(top.format(f'{empty}if({asked})\n  add_subdirectory(Source/Core/${{MORE}})\nendif()\n'), missing)
        for command in ('import_all("${CMAKE_CURRENT_SOURCE_DIR}/Source/${MORE}")', 'find_targets(DIRECTORY Source/${MORE})'):
            check(top.format(f'{empty}if(WIN32)\n  add_subdirectory(Source/Core)\nendif()\n{command}\n'))
        # But a slash at the end can be there on purpose, and so can a part that is empty.
        for text in ('set(where Source/Core)\nif(WIN32)\n  add_subdirectory(${where}/)\nendif()\n',
                     'if(WIN32)\n  foreach(where Source/Core/)\n    add_subdirectory(${where})\n  endforeach()\nendif()\n',
                     'set(more "")\nif(WIN32)\n  add_subdirectory(Source/Core${more})\nendif()\n'):
            check(top.format(text), 'NOT WIN32')
        # What leaves out the user as well does not matter, however that is added.
        check('project(App LANGUAGES CXX)\nif(A)\n  return()\nendif()\nadd_subdirectory(Source/Core)\n'
              'targets_import_all()\n')
        check(top.format('add_subdirectory(Source)\n'))
        for text, condition in (('if(A)\n  targets_import_all()\nendif()\nadd_subdirectory(Core)\n', ''),
                                ('import_all(${CMAKE_CURRENT_LIST_DIR}/Net)\nif(B)\n  add_subdirectory(Core)\nendif()\n', 'NOT B')):
            check(text, condition, 'Source/CMakeLists.txt')
        self.write('Source/CMakeLists.txt', '')
        # What a file imports does not add the folder of the file itself.
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\nimport_all(Core)\n')
        check(top.format(add), 'NOT WIN32')
        # Nor does a name that is empty.
        for text in ('set(names "")\nlist(APPEND names Net)\nif(A)\n  foreach(name IN LISTS names)\n    {}\n'
                     '  endforeach()\nendif()\n', 'set(name "" CACHE PATH "Core")\nif(name)\n  {}\nendif()\n'):
            for command in ('add_subdirectory(${name})', 'import_subdirectory(${name})', 'import_all(${name})',
                            'add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/${name}" more)'):
                inner = text.format(command)
                self.write('Source/Core/CMakeLists.txt', inner + 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n')
                check(top.format('') + '# ' + inner.replace('\n', ' '))
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n')
        # An example that embeds the project says nothing about the project.
        self.write('Source/Example/CMakeLists.txt', 'project(Example)\nif(B)\n  add_subdirectory(../.. app)\nendif()\n')
        check(top.format(add), 'NOT WIN32')
        check(top.format('add_subdirectory(Source/Core)\n'))
        # That goes for all projects around the user.
        self.write('Source/Player/CMakeLists.txt', 'project(Inner)\nadd_subdirectory(Game)\n')
        self.write('Source/Player/Game/CMakeLists.txt', 'cpp_binary(TARGET Game SOURCES game.cpp)\n')
        self.write('Source/Player/Game/game.cpp', '#include "core/core.h"\n')
        self.write('CMakeLists.txt', top.format('add_subdirectory(Source/Core)\n'))
        self.write('Source/Player/main.cpp')
        self.assertNotIn('Mind that', self.run_script())
        self.write('Source/Player/Game/CMakeLists.txt', '')
        # The project below decides by itself.
        check(top.format('targets_import_all()\n'))
        self.write('Source/Core/Source/Deep/CMakeLists.txt', 'cpp_library(TARGET Deep SOURCES PUBLIC deep.h)\n')
        self.write('Source/Core/Source/Deep/Include/deep.h')
        for text, condition in (('if(A)\n  add_subdirectory(Source/Deep)\nendif()\n', 'NOT A'),
                                ('if(A)\n  targets_import_all()\nendif()\n', 'NOT A'),
                                ('if(A)\n  import_all(Other)\nendif()\ntargets_import_all()\n', '')):
            for add_core in ('targets_import_all()\n', add):
                with self.subTest(text=text, add=add_core):
                    self.write('Source/Core/CMakeLists.txt', 'project(Core)\n' + text)
                    self.write('CMakeLists.txt', top.format(add_core))
                    why = condition or (add_core == add and 'NOT WIN32')
                    self.check('', None if why else ' DEPENDENCIES Core::Deep::Deep', main='#include "deep.h"\n',
                               says=why and f'add Core::Deep::Deep. Mind that it is missing if({why})')

    def test_words_with_variables(self):
        values = {'a': ['1', '2'], 'none': [], 'empty': [''], 'many': [str(number) for number in range(200)]}
        for word, expected in (('x', ['x']), ('${a}', ['1', '2']), ('${a', ['${a']), ('${none}/x', []),
                               ('<${a}/${a}>', ['<1/1>', '<1/2>', '<2/1>', '<2/2>']), ('${empty}/x', ['/x']),
                               ('${b}/${a}', ['${b}/1', '${b}/2'])):
            with self.subTest(word=word):
                self.assertEqual(expand(word, values), expected)
        # This is the text of a message.
        self.assertEqual(expand('${many}, ${many}, ${many}', values)[7], '7, ${many}, ${many}')

    def test_projects_around_a_folder(self):
        for folder in ('.', 'Libs', 'Libs/Net'):
            self.write(f'{folder}/CMakeLists.txt', f'project({Path("Top", folder).name})\n')
        self.write('Libs/Net/Source/CMakeLists.txt', '')
        names = [project.name for project in projects_around(self.root / 'Libs/Net/Source')]
        self.assertEqual(names[:3], ['Net', 'Libs', 'Top'])
        # There is nothing above the root of a drive.
        top = Project(Path(os.path.abspath(os.sep)), 'Top', None, 'Include')
        with mock.patch('cmake_regenerate.project_of', return_value=top):
            self.assertEqual(projects_around(Path('Source')), [top])

    def test_the_directories_around_a_directory_count(self):
        self.write('CMakeLists.txt', 'project(App LANGUAGES CXX)\nadd_subdirectory(Source)\n')
        self.write('Source/Net/Core/CMakeLists.txt', 'cpp_library(TARGET Deep SOURCES PUBLIC deep/deep.h)\n')
        self.write('Source/Net/Core/Include/deep/deep.h')
        deep = ' DEPENDENCIES App::Net::Core::Deep'
        for text in ('if(A)\n  return()\nendif()\nadd_subdirectory(Net)\n',
                     'if(A)\n  add_subdirectory(Net)\nendif()\n'):
            for inner in ('add_subdirectory(Core)\n', 'if(B)\n  add_subdirectory(Core)\nendif()\n'):
                with self.subTest(text=text, inner=inner):
                    self.write('Source/CMakeLists.txt', 'add_subdirectory(Player)\n' + text)
                    self.write('Source/Net/CMakeLists.txt', inner)
                    condition = 'NOT B' if 'B' in inner else 'A' if 'return' in text else 'NOT A'
                    self.check('', main='#include "deep/deep.h"\n',
                               says=f'add App::Net::Core::Deep. Mind that it is missing if({condition})')
                    # What leaves out both of them does not matter.
                    self.write('Source/Net/CMakeLists.txt',
                               inner.replace('  add', '  add_subdirectory(../Player)\n  add')
                               if 'B' in inner else inner + 'add_subdirectory(../Player)\n')
                    self.write('Source/CMakeLists.txt', text)
                    self.check('', deep, main='#include "deep/deep.h"\n')

    def test_a_header_of_the_target_behind_a_variable(self):
        self.write('Source/Net/CMakeLists.txt', 'cpp_library(TARGET Net SOURCES PUBLIC config.h net/net.h)\n')
        self.write('Source/Net/Include/config.h')
        self.write('Source/Net/Include/net/net.h')
        program = 'cpp_binary(TARGET Player SOURCES main.cpp{})\n'
        for text in (program.format(' ${CMAKE_CURRENT_BINARY_DIR}/config.h INCLUDES ${CMAKE_CURRENT_BINARY_DIR}'),
                     'set(files detail/config.h)\n' + program.format(' ${files} INCLUDES detail')):
            self.check(text, main='#include "config.h"\n')
        says = "'config.h': add App::Net::Net, unless {} has such a file"
        rule = 'genrule(TARGET Config TOOL make.py OUTPUTS ${prefix}config.h)\n'
        for text, place in ((program.format(' ${files}'), '${files}'), (program.format(' Config'), 'Config'),
                            (program.format(' ${files}') + 'set(files a.cpp)  # Too late\n', '${files}'),
                            (rule + program.format(' Config'), 'Config'),
                            (program.format(' INCLUDES . ${folder}'), '${folder}')):
            with self.subTest(text=text):
                self.check(text, main='#include "config.h"\n', says=says.format(place))
                # The name of another header tells whose it is.
                changed = text.replace(')\n', ' DEPENDENCIES App::Net::Net)\n').replace(
                    'config.h DEPENDENCIES App::Net::Net', 'config.h')
                self.check(text, changed, main='#include <net/net.h>\n', says='Done!')

    def test_a_dependency_of_some_platforms(self):
        self.write('Source/Player/registry.cpp', '#include "core/core.h"\n')
        program = 'cpp_binary(TARGET Player SOURCES main.cpp WINDOWS registry.cpp MACOS registry.cpp{})\n'
        self.check(program.format(''), main='',
                   says="registry.cpp: 'core/core.h': add App::Core::Core for MACOS and WINDOWS")
        self.check(program.format(' DEPENDENCIES WINDOWS App::Core::Core'), None, '--prune', main='')
        for text in (program, program.replace('main.cpp', 'main.cpp registry.cpp')):
            self.check(text.format(''), text.format(' DEPENDENCIES App::Core::Core'),
                       main='#include "core/core.h"\n' if text is program else '')
        # Two calls for the same program
        calls = ('if(WIN32)\n  cpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES App::Core::Core)\n'
                 'else()\n  cpp_binary(TARGET Player SOURCES main.cpp)\nendif()\n')
        self.check(calls, says='add App::Core::Core, if this call needs it as another one for '
                               'App::Player::Player does')

    def test_two_libraries_from_the_same_files(self):
        text = ('cpp_library(TARGET Core SOURCES PUBLIC core/core.h core/types.h)\n'
                'cpp_library(TARGET CoreShared SHARED SOURCES PUBLIC core/core.h core/types.h)\n')
        self.write('Source/Core/CMakeLists.txt', text)
        self.write('Source/Core/Include/core/core.h', '#include "types.h"\n#include <core/types.h>\n')
        self.write('Source/Core/Include/core/types.h')
        self.check(' DEPENDENCIES App::Core::CoreShared', None, '--prune')
        self.assertEqual(self.read('Source/Core/CMakeLists.txt'), text)

    def test_a_program_is_no_dependency(self):
        self.write('Source/Core/CMakeLists.txt', 'cpp_test(TARGET ATest HEADERS PRIVATE helper.h)\n')
        self.write('Source/Core/Include/helper.h')
        self.check('', main='#include <helper.h>\n',
                   says='App::Core::ATest offers it, which is a program. Move it into a library.')

    def test_no_cycle(self):
        first = 'cpp_library(TARGET Core SOURCES PUBLIC core/core.h)\n'
        self.write('Source/Core/Include/core/core.h', '#include <second.h>\n')
        self.write('Source/Second/CMakeLists.txt', 'cpp_library(TARGET Second SOURCES PUBLIC second.h)\n')
        self.write('Source/Second/Include/second.h', '#include <core/core.h>\n')
        output = self.check(' DEPENDENCIES App::Core::Core',
                            says='App::Core::Core offers it, but depends on this target itself')
        self.assertIn('Source/Second/Include/second.h', output)
        self.assertEqual(self.read('Source/Core/CMakeLists.txt'),
                         first.replace(')', ' DEPENDENCIES PUBLIC App::Second::Second)'))
        self.assertNotIn('DEPENDENCIES', self.read('Source/Second/CMakeLists.txt'))

    # ---- Dependencies in other forms

    def test_a_dependency_in_an_expression_or_a_variable_counts(self):
        self.write('Source/Other/CMakeLists.txt', 'cpp_library(TARGET Other SOURCES PRIVATE other.cpp)\n')
        self.write('Source/Other/other.cpp')
        call = 'cpp_binary(TARGET Player SOURCES main.cpp{})\n'
        for text in ('set(libraries)\nif(WIN32)\n  list(APPEND libraries App::Core::Core)\nendif()\n'
                     + call.format(' DEPENDENCIES ${libraries}'),
                     call.format(' DEPENDENCIES $<$<PLATFORM_ID:Windows>:App::Core::Core>'),
                     call.format(' DEPENDENCIES $<BUILD_INTERFACE:Core>'),
                     call.format(' DEPENDENCIES "App::Other::Other;App::Core::Core"'),
                     'if(WIN32)\n  set(first App::Core::Core)\nendif()\nset(second ${first})\n'
                     'foreach(library IN LISTS second)\n' + call.format(' DEPENDENCIES ${library}') + 'endforeach()\n',
                     call.format('') + 'if(WIN32)\n  target_link_libraries(Player PRIVATE App::Core::Core)\nendif()\n'):
            with self.subTest(text=text):
                self.check(text)
        # The parse ends a list at a word such as X11.
        self.check(' DEPENDENCIES X11 App::Core::Core', None, '--prune')

    def test_a_variable_that_can_hold_the_dependency(self):
        for text in (' DEPENDENCIES ${libraries}', ' DEPENDENCIES $<$<CONFIG:Debug>:${libraries}>',
                     ' DEPENDENCIES App::Core::${name}'):
            with self.subTest(text=text):
                self.check(text, says="main.cpp: 'core/core.h': add App::Core::Core, unless "
                                      f"{text.split()[1]} names it")
        self.check(' DEPENDENCIES Other::${name}', ' DEPENDENCIES Other::${name} App::Core::Core')
        known = 'set(libraries ws2_32)\ncpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES ${libraries}%s)\n'
        self.check(known % '', known % ' App::Core::Core')
        # Other commands can change it.
        self.check('string(APPEND libraries ";x")\n' + known % '', says='unless ${libraries} names it')
        self.check('cpp_binary(TARGET Player SOURCES main.cpp)\nlink_core(Player Core)\n',
                   says='add App::Core::Core, unless link_core() does')

    def test_a_variable_counts_only_below_its_folder(self):
        text = 'set(libraries ws2_32)\ncpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES ${libraries}%s)\n'
        for folder, scope, known in (('Source/Editor', '', False), ('Source/Player/Deep', '', False),
                                     ('Source', '', False), ('Source/Player/Deep', ' PARENT_SCOPE', True)):
            with self.subTest(folder=folder, scope=scope):
                self.write(f'{folder}/CMakeLists.txt', f'set(libraries App::Core::Core{scope})\n')
                self.check(text % '', None if known else text % ' App::Core::Core')
                if folder == 'Source':  # Its value counts if there is no other one.
                    self.check(text.replace('set(libraries', 'list(APPEND libraries') % '')
                    self.check(text.split('\n')[1] % '' + '\n')
                (self.root / folder / 'CMakeLists.txt').unlink()

    def test_a_variable_has_its_value_at_the_call(self):
        call = 'cpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES ${libraries}%s)\n'
        other, core = 'set(libraries ws2_32)\n', 'set(libraries App::Core::Core)\n'
        for before, known in ((core + other, False), (other + core, True),
                              (core + 'if(A)\n  ' + other + 'endif()\n', True),
                              (core + 'set(libraries ${libraries} ws2_32)\n', True),
                              (core + 'set(all ${libraries})\n' + other + 'set(libraries ${all})\n', True),
                              (core + 'set(all ${libraries})\n' + other, False),
                              (other + 'function(fill)\n  set(libraries App::Core::Core PARENT_SCOPE)\n'
                               'endfunction()\nfill()\n', True),
                              ('function(fill)\n  set(libraries App::Core::Core PARENT_SCOPE)\nendfunction()\n'
                               + other + 'fill()\n', True),
                              (other + 'set(all ${libraries})\n' + core + 'set(libraries ${all})\n', False)):
            for after in ('', core):
                with self.subTest(before=before, after=after):
                    text = before + call + after
                    self.check(text % '', None if known else text % ' App::Core::Core')
        # A folder above can have given it other values.
        for before in ('', 'set(libraries ${libraries} ws2_32)\n'):
            self.check(before + call % '' + other, says='unless ${libraries} names it')

    def test_two_libraries_with_the_same_variable(self):
        self.write('Source/Core/Include/net.h')
        self.write('Source/Core/net.cpp', '#include "net.h"\n#include "core/core.h"\n')
        core = 'set(headers core/core.h)\ncpp_library(TARGET Core SOURCES PUBLIC {})\n'
        net = 'set(headers net.h)\ncpp_library(TARGET Net SOURCES PUBLIC ${{headers}} PRIVATE net.cpp{})\n'
        name = 'Source/Core/CMakeLists.txt'
        self.check(core.format('${headers}') + net.format(''), name=name, main='',
                   says="Source/Core/net.cpp: 'core/core.h'")
        self.check(core.format('core/core.h') + net.format(''),
                   core.format('core/core.h') + net.format(' DEPENDENCIES PRIVATE Core'), name=name, main='')
        # Another folder has the same variable, too.
        self.write(name, core.format('core/core.h'))
        for folder in ('Audio', 'Net'):
            self.write(f'Source/Core/{folder}/net.cpp', '#include "net.h"\n#include "core/core.h"\n')
            self.write(f'Source/Core/{folder}/Include/net.h')
            self.check(net.format(''), net.format(' DEPENDENCIES PRIVATE App::Core::Core'),
                       name=f'Source/Core/{folder}/CMakeLists.txt', main='')
            (self.root / 'Source/Core' / folder / 'CMakeLists.txt').unlink()

    def test_an_expression_that_blanks_cut_into_pieces(self):
        self.check(' DEPENDENCIES $<$<CONFIG:Debug>:a::a b::b> $<$<CONFIG:Release>:c::c b::b>', says=(
            'Player: its DEPENDENCIES hold a generator expression with blanks, so its dependencies are left as '
            'declared. Add App::Core::Core.'))

    def test_words_of_target_link_libraries(self):
        self.check(' DEPENDENCIES debug fmt::fmtd optimized fmt::fmt', says=(
            'Player: its DEPENDENCIES hold debug, so its dependencies are left as declared. '
            'Add App::Core::Core.'))

    def test_a_program_of_an_earlier_version(self):
        self.check(' DEPENDENCIES PRIVATE App::Core::Core', ' DEPENDENCIES App::Core::Core')
        self.check('\n  DEPENDENCIES PRIVATE App::Core::Core # The core\n', says=(
            'so its dependencies are left as declared. Delete the word PRIVATE.'))

    def test_the_older_name_of_the_rules(self):
        call = 'cpp_target(TYPE EXECUTABLE TARGET Player SOURCES main.cpp{})\n'
        self.check(call.format(''), call.format(' DEPENDENCIES App::Core::Core'))
        self.write('Source/Core/CMakeLists.txt',
                   'cpp_target(TYPE LIBRARY TARGET Kernel SOURCES PUBLIC core/core.h)\n')
        self.check('', ' DEPENDENCIES App::Core::Kernel')

    # ---- Files

    def test_only_generated_public_headers(self):
        """There is no folder Include, and none is missed."""
        text = ('genrule(TARGET Made TOOL make.py OUTPUTS made.h)\n'
                'cpp_library(TARGET Player SOURCES PUBLIC Made PRIVATE main.cpp{})\n')
        self.check(text.format(''), text.format(' DEPENDENCIES PRIVATE App::Core::Core'))
        self.check('cpp_library(TARGET Player SOURCES PUBLIC player.h PRIVATE main.cpp)\n',
                   says='Player: there is no folder Source/Player/Include, so its dependencies are left '
                        'as declared')

    def test_a_precompiled_header_in_the_source_dir(self):
        self.write('Source/Player/src/pch.h', '#include "core/core.h"\n')
        self.write('Source/Player/src/main.cpp', 'int main() {}\n')
        self.check('cpp_binary(TARGET Player SOURCE_DIR src SOURCES main.cpp PRECOMPILE_HEADERS pch.h '
                   'DEPENDENCIES App::Core::Core)\n', None, '--prune', main='')

    def test_an_include_in_a_comment(self):
        self.check('', main='/* Such as\n   #include "core/core.h"\n*/\nint main() {}\n')

    def test_standard_headers_are_not_unknown(self):
        main = '#include <vector>\n#include <zlib.h>\n#include <sys/stat.h>\n'
        self.check(' DEPENDENCIES App::Core::Core', '', '--prune', main=main,
                   says="No target offers these headers. List them in one, or name their folder and its "
                        "target with --include-dir <folder>=<target>:\n  Source/Player/main.cpp: 'zlib.h'\n\n")

    def test_an_include_directory_needs_its_target(self):
        self.write('vendor/json/json.h')
        self.check('', ' DEPENDENCIES json::json', '--include-dir', f'{self.root}/vendor=json::json',
                   main='#include <json/json.h>\n')
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as output:
            with mock.patch('sys.argv', ['cmake_regenerate.py', '--include-dir', 'vendor']):
                main()
        self.assertIn('--include-dir vendor lacks the target that offers these headers. Write vendor=<target>',
                      output.getvalue())

    def test_google_test_comes_with_the_rule(self):
        packages = self.root / 'packages'
        for header in ('gtest/gtest.h', 'gmock/gmock.h'):
            self.write(f'packages/gtest_x64-linux/include/{header}')
        self.write('packages/gtest_x64-linux/share/gtest/GTestTargets.cmake',
                   'add_library(GTest::gtest STATIC IMPORTED)\nadd_library(GTest::gtest_main STATIC IMPORTED)\n'
                   'add_library(GTest::gmock STATIC IMPORTED)\nadd_library(GTest::gmock_main STATIC IMPORTED)\n')
        for rule, header, expected in (('cpp_test', 'gtest/gtest.h', ''),
                                       ('cpp_test', 'gmock/gmock.h', ' DEPENDENCIES GTest::gmock'),
                                       ('cpp_binary', 'gtest/gtest.h', ' DEPENDENCIES GTest::gtest')):
            with self.subTest(rule=rule, header=header):
                call = rule + '(TARGET Player SOURCES main.cpp{})\n'
                self.check(call.format(''), call.format(expected), '--vcpkg-dir', str(packages),
                           main=f'#include <{header}>\n')

    def test_a_byte_order_mark(self):
        for start in ('\ufeff', '\ufeff\n', '\ufeff# The program\n'):
            with self.subTest(start=start):
                text = start + 'cpp_binary(TARGET Player SOURCES main.cpp{})\n'
                self.check(text.format(''), text.format(' DEPENDENCIES App::Core::Core'))

    def test_a_folder_that_windows_refuses_to_read(self):
        stat, realpath = os.stat, os.path.realpath

        def refuse(function, path, *arguments, **options):
            if 'sdk' in os.fsdecode(path):
                raise OSError('The referenced account is currently locked out')
            return function(path, *arguments, **options)

        with mock.patch('os.stat', functools.partial(refuse, stat)), \
                mock.patch('os.path.realpath', functools.partial(refuse, realpath)):
            self.check('cpp_binary(TARGET Player SOURCE_DIR ../../../sdk SOURCES main.cpp INCLUDES ../../../sdk '
                       'DEPENDENCIES App::Core::Core)\n', None, '--prune', says='No include needs')
            program = 'cpp_binary(TARGET Player SOURCES main.cpp INCLUDES ../../../sdk{})\n'
            self.check(program.format(''), program.format(' DEPENDENCIES App::Core::Core'),
                       main='#include "core/core.h"\n#include <other.h>\n', says="main.cpp: 'other.h'")

    def test_a_conflict_is_left_to_the_author(self):
        self.check('cpp_binary(TARGET Player SOURCES main.cpp\n<<<<<<< HEAD\n  DEPENDENCIES App::Old::Old\n'
                   '=======\n>>>>>>> two\n)\n', says='Player/CMakeLists.txt: Unresolved merge conflict at line 2')

    def test_a_file_that_cannot_be_written(self):
        self.write('Source/Zoo/CMakeLists.txt', 'cpp_binary(TARGET Zoo SOURCES main.cpp)\n')
        self.write('Source/Zoo/main.cpp', '#include "core/core.h"\n')

        def write(path, text):
            if 'Player' in str(path):
                raise PermissionError('read-only')
            write_cmake_file(path, text)

        with mock.patch.object(cmake_regenerate, 'write_cmake_file', write):
            self.check('', says='Error: Could not write Source/Player/CMakeLists.txt: read-only')
        self.assertEqual(self.status, 1)
        self.assertIn('DEPENDENCIES App::Core::Core', self.read('Source/Zoo/CMakeLists.txt'))

    def test_a_preview_writes_nothing(self):
        self.write('Source/Player/CMakeLists.txt', 'cpp_binary(TARGET Player SOURCES main.cpp)\n')
        self.write('Source/Player/main.cpp', '#include "core/core.h"\n')
        output = io.StringIO()
        with mock.patch('sys.argv', ['cmake_regenerate.py', '--source-dir', str(self.root / 'Source')]), \
                contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn('+cpp_binary(TARGET Player SOURCES main.cpp DEPENDENCIES App::Core::Core)',
                      output.getvalue())
        self.assertNotIn('DEPENDENCIES', self.read('Source/Player/CMakeLists.txt'))


if __name__ == '__main__':
    unittest.main()

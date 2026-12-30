"""
Unit tests for the CMake file synchronizer module.
"""

import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from cmake_parser import Token, find_value_tokens, parse, parse_targets

from cmake_file_sync import (
    GitStatus,
    GitError,
    SyncResult,
    SyncSummary,
    TargetChanges,
    get_git_status,
    find_cmake_lists,
    find_ignored,
    find_on_disk,
    run_git_command,
    resolve_file_path,
    apply_rename,
    update_cmake_content,
    sync_cmake_file,
    sync_cmake_with_filesystem,
    compute_target_changes,
    remove_tokens_from_content,
    setup_logging,
)


class TestGitStatus(unittest.TestCase):
    """Tests for the GitStatus dataclass."""

    def test_empty_status(self):
        status = GitStatus()
        self.assertEqual(status.renames, {})
        self.assertEqual(status.deleted, set())
        self.assertFalse(status.has_renames)

    def test_has_renames(self):
        status = GitStatus(renames={'old.cpp': 'new.cpp'})
        self.assertTrue(status.has_renames)

    def test_multiple_renames(self):
        status = GitStatus(renames={
            'old1.cpp': 'new1.cpp',
            'old2.hpp': 'new2.hpp'
        })
        self.assertEqual(len(status.renames), 2)
        self.assertTrue(status.has_renames)


class TestSyncResult(unittest.TestCase):
    """Tests for the SyncResult dataclass."""

    def test_empty_result(self):
        result = SyncResult(cmake_path=Path('CMakeLists.txt'))
        self.assertTrue(result.success)
        self.assertFalse(result.has_changes)

    def test_result_with_errors(self):
        result = SyncResult(
            cmake_path=Path('CMakeLists.txt'),
            errors=['Parse error']
        )
        self.assertFalse(result.success)

    def test_result_with_changes(self):
        result = SyncResult(
            cmake_path=Path('CMakeLists.txt'),
            original_content='old content',
            updated_content='new content',
            targets_updated=['MyLib']
        )
        self.assertTrue(result.success)
        self.assertTrue(result.has_changes)

    def test_result_no_changes(self):
        result = SyncResult(
            cmake_path=Path('CMakeLists.txt'),
            original_content='same content',
            updated_content='same content'
        )
        self.assertFalse(result.has_changes)


class TestSyncSummary(unittest.TestCase):
    """Tests for the SyncSummary dataclass."""

    def test_empty_summary(self):
        summary = SyncSummary()
        self.assertEqual(summary.total_files, 0)
        self.assertEqual(summary.files_updated, 0)
        self.assertEqual(summary.files_unchanged, 0)
        self.assertEqual(summary.files_with_errors, 0)

    def test_add_successful_changed_result(self):
        summary = SyncSummary()
        result = SyncResult(
            cmake_path=Path('test.txt'),
            original_content='old',
            updated_content='new',
            targets_updated=['Target1', 'Target2']
        )
        summary.add_result(result)

        self.assertEqual(summary.total_files, 1)
        self.assertEqual(summary.files_updated, 1)
        self.assertEqual(summary.files_unchanged, 0)
        self.assertEqual(summary.total_targets_updated, 2)

    def test_add_successful_unchanged_result(self):
        summary = SyncSummary()
        result = SyncResult(
            cmake_path=Path('test.txt'),
            original_content='same',
            updated_content='same'
        )
        summary.add_result(result)

        self.assertEqual(summary.total_files, 1)
        self.assertEqual(summary.files_updated, 0)
        self.assertEqual(summary.files_unchanged, 1)

    def test_add_error_result(self):
        summary = SyncSummary()
        result = SyncResult(
            cmake_path=Path('test.txt'),
            errors=['Error 1']
        )
        summary.add_result(result)

        self.assertEqual(summary.total_files, 1)
        self.assertEqual(summary.files_with_errors, 1)
        self.assertEqual(len(summary.errors), 1)


class TestResolveFilePath(unittest.TestCase):
    """Tests for the resolve_file_path function."""

    def test_simple_path(self):
        result = resolve_file_path('main.cpp', Path('/project'))
        self.assertEqual(result, Path('/project/main.cpp'))

    def test_an_entry_is_not_unquoted_again(self):
        """The parse already removed the quoting; `[[a]]` here is a name."""
        result = resolve_file_path('[[a.cpp]]', Path('/project'))
        self.assertEqual(result, Path('/project/[[a.cpp]]'))


    def test_nested_path(self):
        result = resolve_file_path('utils/helper.cpp', Path('/project/src'))
        self.assertEqual(result, Path('/project/src/utils/helper.cpp'))


class TestApplyRename(unittest.TestCase):
    """Tests for the apply_rename function."""

    def test_no_rename(self):
        renames = {'other.cpp': 'renamed.cpp'}
        result = apply_rename('main.cpp', renames, Path('/project'))
        self.assertEqual(result, 'main.cpp')

    def test_simple_rename(self):
        renames = {'old_name.cpp': 'new_name.cpp'}
        result = apply_rename('old_name.cpp', renames, Path('Source'))
        self.assertEqual(result, 'new_name.cpp')

    def test_rename_preserves_directory(self):
        renames = {'Source/utils/old.cpp': 'Source/utils/new.cpp'}
        result = apply_rename('utils/old.cpp', renames, Path('Source'))
        self.assertEqual(result, 'utils/new.cpp')

    def test_a_file_of_the_same_name_elsewhere_is_no_match(self):
        renames = {'/p/Source/B/main.cpp': '/p/Source/B/app.cpp'}
        self.assertEqual(apply_rename('main.cpp', renames, Path('/p/Source/A')), 'main.cpp')
        self.assertEqual(apply_rename('domain.cpp', {'main.cpp': 'app.cpp'}, Path('/p')),
                         'domain.cpp')

    def test_a_file_that_moves_within_the_directory(self):
        folder = Path('/p/Source/A')
        renames = {'/p/Source/A/a.cpp': '/p/Source/A/more/a.cpp',
                   '/p/Source/A/more/b.cpp': '/p/Source/A/b.cpp',
                   '/p/Source/A/c.cpp': '/p/Source/B/c.cpp',
                   '/p/Source/shared/d.cpp': '/p/Source/shared/e.cpp'}
        for entry, expected in (('a.cpp', 'more/a.cpp'), ('more/b.cpp', 'b.cpp'),
                                ('c.cpp', 'c.cpp'), ('../shared/d.cpp', '../shared/e.cpp'),
                                ('./a.cpp', 'more/a.cpp')):
            with self.subTest(entry=entry):
                if ':' in str(folder.absolute()):
                    drive = folder.absolute().drive
                    changes = {drive + old: drive + new for old, new in renames.items()}
                else:
                    changes = renames
                self.assertEqual(apply_rename(entry, changes, folder), expected)

    def test_the_closest_match_counts(self):
        # A path that is relative to the repository can fit several files.
        files = {'a.cpp': 'b.cpp', 'Net/a.cpp': 'Net/c.cpp'}
        folders = {'Old/Net/a.cpp': 'New/Net/a.cpp', 'Old/Net/deep/b.cpp': 'New/Net/deep/b.cpp', 'Old/c.cpp': 'Old/d.cpp'}
        for entry, renames, expected in (
                ('Net/a.cpp', files, 'Net/c.cpp'), ('NET/A.CPP', files, 'NET/c.cpp'), ('Core/a.cpp', files, 'Core/b.cpp'),
                ('Old/Net', folders, 'New/Net'), ('Old/Net/deep', folders, 'New/Net/deep'),
                ('Old/Net/gone', folders, 'Old/Net/gone'), ('Old', folders, 'Old')):  # One file stays in the last one.
            with self.subTest(entry=entry):
                self.assertEqual(apply_rename(entry, renames, Path('/none/Source')), expected)

    def test_empty_renames(self):
        result = apply_rename('main.cpp', {}, Path('/project'))
        self.assertEqual(result, 'main.cpp')

    def test_an_entry_without_a_rename_comes_back_as_given(self):
        result = apply_rename('[[old.cpp]]', {'other.cpp': 'new.cpp'},
                              Path('/project'))
        self.assertEqual(result, '[[old.cpp]]')


class TestUpdateCmakeContent(unittest.TestCase):
    """Tests for the update_cmake_content function."""

    def test_no_targets(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('cmake_minimum_required(VERSION 3.20)\n')
            f.write('project(Test)\n')
            temp_path = Path(f.name)

        try:
            result = update_cmake_content(temp_path, {})
            self.assertTrue(result.success)
            self.assertFalse(result.has_changes)
        finally:
            temp_path.unlink()

    def test_update_source_file(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "old_name.cpp"
    HEADERS
        "header.hpp"
)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(cmake_content)
            temp_path = Path(f.name)

        try:
            # Use simple filename-based rename (simulates git mv old_name.cpp new_name.cpp)
            renames = {'old_name.cpp': 'new_name.cpp'}
            result = update_cmake_content(temp_path, renames)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)
            self.assertIn('MyLib', result.targets_updated)
            self.assertIn('"new_name.cpp"', result.updated_content)
            self.assertNotIn('"old_name.cpp"', result.updated_content)
        finally:
            temp_path.unlink()

    def test_update_header_file(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "main.cpp"
    HEADERS
        "old_header.hpp"
)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_path = Path(tmpdir) / 'CMakeLists.txt'
            cmake_path.write_text(cmake_content)
            renames = {'old_header.hpp': 'new_header.hpp'}

            # Without the default folder, the project must have another one, which may not be known.
            self.assertFalse(update_cmake_content(cmake_path, renames).has_changes)

            (Path(tmpdir) / 'Include').mkdir()
            result = update_cmake_content(cmake_path, renames)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)
            self.assertIn('"new_header.hpp"', result.updated_content)

    def test_update_flatbuffer_schema(self):
        cmake_content = '''
flatbuffer_cpp_library(
    TARGET MySchemas
    SCHEMAS
        "old_schema.fbs"
)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(cmake_content)
            temp_path = Path(f.name)

        try:
            renames = {'old_schema.fbs': 'new_schema.fbs'}
            result = update_cmake_content(temp_path, renames)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)
            self.assertIn('MySchemas', result.targets_updated)
            self.assertIn('"new_schema.fbs"', result.updated_content)
        finally:
            temp_path.unlink()

    def test_nonexistent_file(self):
        result = update_cmake_content(Path('/nonexistent/CMakeLists.txt'), {})
        self.assertFalse(result.success)
        self.assertIn('Failed to read file', result.errors[0])


class TestFindCmakeLists(unittest.TestCase):
    """Tests for the find_cmake_lists function."""

    def test_find_in_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)

            # Create CMakeLists.txt in root
            (tmppath / 'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.20)')

            # Create CMakeLists.txt in subdirectory
            subdir = tmppath / 'src'
            subdir.mkdir()
            (subdir / 'CMakeLists.txt').write_text('add_library(mylib src.cpp)')

            files = find_cmake_lists(tmppath)

            self.assertEqual(len(files), 2)

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_what_git_ignores_is_left_out(self):
        """Each repository has its own rules, and git is not started for each directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name in ('Local', 'Core', 'Core/Local', 'Out/a/b/c/d/e', 'Sub/Local', 'Sub/Out', 'Kept'):
                (root / 'Source' / name).mkdir(parents=True)
                (root / 'Source' / name / 'CMakeLists.txt').touch()
            for repository in (root, root / 'Source/Sub'):
                subprocess.run(['git', 'init', '-q', str(repository)], check=True, capture_output=True)
            (root / '.gitignore').write_text('Out/\n**/Local/CMakeLists.txt\n/Source/Kept/*\n')
            subprocess.run(['git', 'add', '-f', 'Source/Kept/CMakeLists.txt'], cwd=root, check=True,
                           capture_output=True)
            with patch('cmake_file_sync.run_git_command', side_effect=run_git_command) as run:
                found = find_cmake_lists(root / 'Source')
            self.assertEqual([path.parent.relative_to(root / 'Source').as_posix() for path in found],
                             ['Core', 'Kept', 'Sub/Local', 'Sub/Out'])
            self.assertLessEqual(run.call_count, 5)

    def test_a_build_directory_is_left_out(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name in ('CMakeLists.txt', 'build/CMakeCache.txt',
                         'build/_deps/other-src/CMakeLists.txt'):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).touch()
            self.assertEqual(find_cmake_lists(root), [root / 'CMakeLists.txt'])
            # A project can be built in its own directory.
            (root / 'CMakeCache.txt').touch()
            self.assertEqual(find_cmake_lists(root), [root / 'CMakeLists.txt'])

    def test_nonexistent_directory(self):
        files = find_cmake_lists(Path('/nonexistent/path'))
        self.assertEqual(files, [])


class TestSyncCmakeFile(unittest.TestCase):
    """Tests for the sync_cmake_file function."""

    def test_dry_run_no_write(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "old.cpp"
)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(cmake_content)
            temp_path = Path(f.name)

        try:
            git_status = GitStatus(renames={'old.cpp': 'new.cpp'})
            result = sync_cmake_file(temp_path, git_status, dry_run=True)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)

            # Verify file was NOT written
            actual_content = temp_path.read_text()
            self.assertIn('old.cpp', actual_content)
            self.assertNotIn('new.cpp', actual_content)
        finally:
            temp_path.unlink()

    def test_write_changes(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "old.cpp"
)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(cmake_content)
            temp_path = Path(f.name)

        try:
            git_status = GitStatus(renames={'old.cpp': 'new.cpp'})
            result = sync_cmake_file(temp_path, git_status, dry_run=False)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)

            # Verify file WAS written
            actual_content = temp_path.read_text()
            self.assertNotIn('"old.cpp"', actual_content)
            self.assertIn('"new.cpp"', actual_content)
        finally:
            temp_path.unlink()


@unittest.skipUnless(shutil.which('git'), 'needs git')
class TestGitMove(unittest.TestCase):
    """The whole script, in a repository with files that git mv has moved."""

    def git(self, *arguments):
        subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.com',
                        '-c', 'commit.gpgsign=false', *arguments],
                       cwd=self.root, check=True, capture_output=True)

    def test_entries_follow_their_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.root = Path(tmpdir)
            files = {
                'Source/A/CMakeLists.txt': (
                    'cpp_library(\n    TARGET A\n    SOURCES\n        PUBLIC a.h\n'
                    '        PRIVATE\n            one.cpp  # first\n            "two.cpp" three.cpp\n'
                    '            WINDOWS four.cpp\n)\n'),
                'Source/B/CMakeLists.txt': 'cpp_binary(TARGET B SOURCES one.cpp)\n',
            }
            for name in ('a.h', 'one.cpp', 'two.cpp', 'three.cpp', 'four.cpp'):
                files['Source/A/' + name] = f'// {name} {"x" * 40}\n' * 9
            files['Source/A/Include/a.h'] = files.pop('Source/A/a.h')
            files['Source/B/one.cpp'] = '// Another file\n' * 9
            for name, text in files.items():
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            self.git('init', '-q')
            self.git('add', '-A')
            self.git('commit', '-q', '-m', 'Files')
            (self.root / 'Source/A/more').mkdir()
            self.git('mv', 'Source/A/Include/a.h', 'Source/A/Include/b.h')
            self.git('mv', 'Source/A/one.cpp', 'Source/A/uno.cpp')
            self.git('mv', 'Source/A/two.cpp', 'Source/A/due due.cpp')
            self.git('mv', 'Source/A/three.cpp', 'Source/A/three three.cpp')
            self.git('mv', 'Source/A/four.cpp', 'Source/A/more/four.cpp')
            script = Path(__file__).parent / 'cmake_file_sync.py'
            subprocess.run([sys.executable, '-B', str(script), '--source-dir', 'Source', '--write'],
                           cwd=self.root, check=True, capture_output=True)
            self.assertEqual((self.root / 'Source/A/CMakeLists.txt').read_text(), (
                'cpp_library(\n    TARGET A\n    SOURCES\n        PUBLIC b.h\n'
                '        PRIVATE\n            uno.cpp  # first\n'
                '            "due due.cpp" "three three.cpp"\n'
                '            WINDOWS more/four.cpp\n)\n'))
            self.assertEqual((self.root / 'Source/B/CMakeLists.txt').read_text(),
                             files['Source/B/CMakeLists.txt'])

    def start(self, tmpdir, names):
        """A repository with a library of these files."""
        self.root = Path(tmpdir)
        self.path = self.root / 'CMakeLists.txt'
        self.write(*names)
        for number, name in enumerate(names):
            (self.root / name).write_text(f'// {number} {"x" * 40}\n' * 9)
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'Files')

    def write(self, *names):
        entries = ''.join(f'  "{name}"\n' for name in names)
        self.path.write_text(f'cpp_library(TARGET Lib SOURCES PRIVATE\n{entries})\n', encoding='utf-8')

    def entries(self, folder='.'):
        """Run the script, and return the entries that it leaves."""
        script = Path(__file__).parent / 'cmake_file_sync.py'
        subprocess.run([sys.executable, '-B', str(script), '--source-dir', str(folder), '--write'],
                       cwd=self.root, check=True, capture_output=True)
        return re.findall('"(.*)"', self.path.read_text(encoding='utf-8'))

    def test_a_name_can_have_any_character(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(tmpdir, ['gr\u00f6\u00dfe.cpp', 'a b.cpp'])
            self.git('mv', 'gr\u00f6\u00dfe.cpp', 'ma\u00df.cpp')
            self.git('mv', 'a b.cpp', 'c d.cpp')
            self.assertEqual(self.entries(), ['ma\u00df.cpp', 'c d.cpp'])

    def test_a_new_file_can_have_the_old_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(tmpdir, ['widget.cpp'])
            self.git('mv', 'widget.cpp', 'widget_win.cpp')
            self.assertEqual(self.entries(), ['widget_win.cpp'])
            (self.root / 'widget.cpp').write_text('int common;\n')
            self.write('widget_win.cpp', 'widget.cpp')
            self.assertEqual(self.entries(), ['widget_win.cpp', 'widget.cpp'])

    def test_a_file_can_take_the_name_of_another_that_moved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(tmpdir, ['one.cpp', 'two.cpp', 'four.cpp'])
            status = GitStatus(renames={'two.cpp': 'three.cpp', 'one.cpp': 'two.cpp'})
            (self.root / 'two.cpp').rename(self.root / 'three.cpp')
            (self.root / 'one.cpp').rename(self.root / 'two.cpp')
            for _ in range(2):
                sync_cmake_file(self.path, status)
                self.assertEqual(re.findall('"(.*)"', self.path.read_text()),
                                 ['two.cpp', 'three.cpp', 'four.cpp'])

    @unittest.skipIf(os.name == 'nt', 'needs symbolic links')
    def test_a_checkout_can_be_reached_through_a_link(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / 'real').mkdir()
            (Path(tmpdir) / 'link').symlink_to('real')
            self.start(tmpdir + '/real', ['one.cpp'])
            self.git('mv', 'one.cpp', 'two.cpp')
            self.assertEqual(self.entries(Path(tmpdir) / 'link'), ['two.cpp'])


OLD = ''.join(f'// {number} {"x" * 40}\n' for number in range(9))  # Enough for git to know it again
LIBRARY = ('cpp_library(\n  TARGET Lib\n  SOURCES\n    PUBLIC lib.h\n    PRIVATE\n      lib.cpp\n'
           '      old.cpp\n)\n')


@unittest.skipUnless(shutil.which('git'), 'needs git')
class TestWholeRuns(unittest.TestCase):
    """The whole script, in a repository with changes that are not committed."""

    def git(self, *arguments, **environment):
        """Run git, and return what it prints."""
        return subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.com',
                               '-c', 'commit.gpgsign=false', *arguments], cwd=self.root, check=True,
                              capture_output=True, encoding='utf-8', env={**os.environ, **environment}).stdout

    def write(self, files):
        """Write files, named from the folder of the library."""
        for name, text in files.items():
            path = self.root / 'Source/Lib' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8', newline='\n')

    def start(self, root, files):
        """Commit a library that LIBRARY describes, and more files."""
        self.root = root
        names = {name: f'// {name}\n' + OLD for name in ('Include/lib.h', 'lib.cpp', 'old.cpp')}
        self.write({'CMakeLists.txt': LIBRARY, **names, **files})
        self.git('init', '-q')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'Files')

    def move(self, old, new):
        """Rename a file or folder of the library with git."""
        (self.root / 'Source/Lib' / new).parent.mkdir(parents=True, exist_ok=True)
        self.git('mv', 'Source/Lib/' + old, 'Source/Lib/' + new)

    def sync(self, *arguments, code=0, environment={}):
        """Run the script with --write, and return what it prints."""
        script = Path(__file__).parent / 'cmake_file_sync.py'
        result = subprocess.run(
            [sys.executable, '-B', str(script), '--source-dir', 'Source', '--write', *arguments],
            cwd=self.root, capture_output=True, encoding='utf-8', errors='replace',
            env={**os.environ, 'PYTHONIOENCODING': 'utf-8', **environment})
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def text(self, name='CMakeLists.txt'):
        return (self.root / 'Source/Lib' / name).read_bytes().decode()

    def check(self, change, after=None, *arguments, before=LIBRARY, files={}, says=None, **options):
        """Commit a library, change something, run the script, and compare the library's text.

        Args:
            change: A function that changes the files of the library.
            after: The text that the script leaves, or None for the same as before.
            arguments, options: What sync() takes.
            before: The CMakeLists.txt of the library.
            files: More files in the folder of the library.
            says: What the script prints, as a regular expression.

        Returns:
            What the script prints.
        """
        after = before if after is None else after
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(Path(tmpdir), {'CMakeLists.txt': before, **files})
            change()
            output = self.sync(*arguments, **options)
            self.assertEqual(self.text(), after, output)
            if says is not None:
                self.assertRegex(output, says)
            self.sync(*arguments, **options)
            self.assertEqual(self.text(), after, 'The second run changes it.')
            return output

    def test_a_rename_is_followed_under_each_keyword(self):
        before = ('cpp_binary(\n  TARGET App\n  SOURCES main.cpp "${CMAKE_CURRENT_SOURCE_DIR}/old.cpp"\n'
                  '    ${CMAKE_CURRENT_LIST_DIR}/two.cpp ${CMAKE_CURRENT_LIST_DIR}/three.cpp\n'
                  '  PRECOMPILE_HEADERS pch.h <vector> "\\"string\\""\n'
                  '  DATA settings.json assets/logo.png maps/ music other icons\n  COPTS old.cpp\n)\n')
        after = ('cpp_binary(\n  TARGET App\n  SOURCES main.cpp "${CMAKE_CURRENT_SOURCE_DIR}/new.cpp"\n'
                 '    "${CMAKE_CURRENT_LIST_DIR}/two 2.cpp" ${CMAKE_CURRENT_LIST_DIR}/four.cpp\n'
                 '  PRECOMPILE_HEADERS all.h <vector> "\\"string\\""\n'
                 '  DATA config.json media/logo.png levels/ music other images\n  COPTS old.cpp\n)\n')
        names = ('main.cpp', 'two.cpp', 'three.cpp', 'pch.h', 'settings.json', 'assets/logo.png',
                 'assets/more/b.png', 'maps/a.map', 'maps/b/c.map', 'music/a.ogg', 'music/b.ogg',
                 'other/a.txt', 'other/b.txt', 'icons/a.ico', 'icons/b.ico')

        def change():
            for old, new in (('old.cpp', 'new.cpp'), ('two.cpp', 'two 2.cpp'), ('three.cpp', 'four.cpp'),
                             ('pch.h', 'all.h'), ('settings.json', 'config.json'), ('assets', 'media'),
                             ('maps', 'levels'), ('icons/a.ico', 'images/a.ico'),
                             ('icons/b.ico', 'images/b.ico')):
                self.move(old, new)
            # A folder has a new name only if all of its files went there.
            self.move('music/a.ogg', 'sound/a.ogg')
            self.move('other/a.txt', 'one/a.txt')
            self.move('other/b.txt', 'two/b.txt')

        output = self.check(change, after, before=before,
                            files={name: f'// {name}\n' + OLD for name in names})
        self.assertNotRegex(output, r'\b(music|other) (is|->)')

    def test_a_precompiled_header_is_below_one_of_the_folders(self):
        before = LIBRARY.replace(')', '  PRECOMPILE_HEADERS PUBLIC lib.h beside.h\n)')

        def change():
            self.move('Include/lib.h', 'Include/all.h')
            self.move('beside.h', 'near.h')

        self.check(change, before.replace('lib.h', 'all.h').replace('beside.h', 'near.h'),
                   before=before, files={'beside.h': '// beside.h\n' + OLD})

    def test_a_renamed_file_can_be_gone_too(self):
        def change():
            self.move('old.cpp', 'new.cpp')
            (self.root / 'Source/Lib/new.cpp').unlink()

        for name in ('old.cpp', 'new.cpp'):
            self.check(change, LIBRARY.replace('      old.cpp\n', ''), before=LIBRARY.replace('old.cpp', name))

    def test_a_new_name_can_have_the_same_letters(self):
        before = LIBRARY.replace('old.cpp', 'old.cpp parts/part.cpp')

        def change():
            self.move('old.cpp', 'Old.cpp')
            self.move('parts', 'other')
            self.move('other', 'Parts')

        for arguments in (), ('--renames-only',):
            self.check(change, before.replace('old', 'Old').replace('parts', 'Parts'), *arguments, before=before,
                       files={'parts/part.cpp': '// part\n' + OLD})

    def test_a_new_name_can_be_listed_already(self):
        before = LIBRARY.replace('old.cpp\n', 'old.cpp\n      new.cpp\n')
        says = 'Lib: old.cpp is now new.cpp, which is listed already'
        for arguments, after in ((), LIBRARY.replace('old.cpp', 'new.cpp')), (('--renames-only',), before):
            with self.subTest(arguments=arguments):
                self.check(lambda: self.move('old.cpp', 'new.cpp'), after, *arguments, before=before,
                           says=says)

    def test_a_split_file_is_reported(self):
        def change():
            self.move('old.cpp', 'new.cpp')
            self.write({'old.cpp': 'int rest;\n'})

        self.check(change, says='old.cpp is now new.cpp, but there is another file with the old name')
        output = self.check(change, before=LIBRARY.replace('old.cpp', 'new.cpp old.cpp'))
        self.assertNotIn('another file', output)

    def test_a_folder_of_headers_that_moved_is_left_to_the_author(self):
        def change():
            self.move('Include/lib.h', 'api/lib.h')
            (self.root / 'Source/Lib/old.cpp').unlink()

        def move_folder():
            self.move('headers', 'api')

        says = 'Lib: git reports that the files in .*%s have moved, .*Change HEADER_DIR'
        after = LIBRARY.replace('      old.cpp\n', '')
        self.check(change, after, says=says % 'Include')
        self.check(lambda: (change(), (self.root / 'Source/Lib/Include').rmdir()), after,
                   says=says % 'Include')
        self.check(move_folder, before=LIBRARY.replace('  SOURCES', '  HEADER_DIR headers\n  SOURCES'),
                   files={'headers/lib.h': '// headers/lib.h\n' + OLD}, says=says % 'headers')

    def test_the_folder_can_go_with_the_last_header(self):
        after = LIBRARY.replace('lib.h', '')
        self.check(lambda: self.git('rm', '-q', 'Source/Lib/Include/lib.h'), after)
        self.check(lambda: shutil.rmtree(self.root / 'Source/Lib/Include'), after)
        # Otherwise nothing tells whether the headers are in another folder.
        before = LIBRARY.replace('lib.h', 'lib.h other.h')
        self.check(lambda: shutil.rmtree(self.root / 'Source/Lib/Include'),
                   before.replace('lib.h other.h', ' other.h'), before=before,
                   says='Lib: there is no folder .*Include, so its files are not checked')

    def test_only_what_git_once_had_is_gone(self):
        before = LIBRARY.replace('old.cpp\n', 'old.cpp\n      Older.cpp first.cpp renamed.cpp branch.cpp '
                                 'merged.cpp\n      new.cpp\n')

        def change():
            self.git('checkout', '-q', '-b', 'branch')
            self.write({'branch.cpp': 'int branch;\n'})
            self.git('add', '-A')
            self.git('commit', '-q', '-m', 'One file more')
            self.git('rm', '-q', 'Source/Lib/branch.cpp')
            self.git('commit', '-q', '-m', 'One file less')
            self.git('checkout', '-q', '-')
            self.git('merge', '-q', '--no-ff', '-m', 'Branch', 'branch')
            self.git('checkout', '-q', '-b', 'other')
            self.git('commit', '-q', '--allow-empty', '-m', 'Nothing')
            self.git('checkout', '-q', '-')
            self.git('merge', '-q', '--no-ff', '--no-commit', 'other')
            self.write({'merged.cpp': 'int merged;\n'})
            self.git('add', '-A')
            self.git('commit', '-q', '-m', 'Another branch, and one file more')
            self.move('first.cpp', 'renamed.cpp')
            self.git('commit', '-q', '-m', 'Another name')
            self.git('rm', '-q', *(f'Source/Lib/{name}.cpp' for name in ('older', 'renamed', 'merged')))
            self.git('commit', '-q', '-m', 'Three files less')
            (self.root / 'Source/Lib/old.cpp').unlink()

        self.check(change, LIBRARY.replace('old.cpp', 'new.cpp'), before=before,
                   files={'older.cpp': OLD, 'first.cpp': 'int first;\n'},
                   says='Lib: These missing files stay listed, because git finds no commit that has them: new.cpp')

    def test_a_shallow_clone_does_not_know_what_is_gone(self):
        def change():
            self.git('rm', '-q', 'Source/Lib/old.cpp')
            self.git('commit', '-q', '-m', 'One file less')
            self.git('-c', 'core.autocrlf=false', 'clone', '-q', '--depth', '1', self.root.absolute().as_uri(), 'clone')
            self.root = self.root / 'clone'

        self.check(change, says='Lib: These missing files stay listed, because this shallow clone has no commit '
                                'with them: old.cpp')

    def test_a_damaged_history_does_not_tell_what_is_gone(self):
        def change():
            self.git('rm', '-q', 'Source/Lib/old.cpp')
            self.git('commit', '-q', '-m', 'One file less')
            commit = self.git('rev-parse', 'HEAD~1').strip()
            path = self.root / '.git/objects' / commit[:2] / commit[2:]
            path.chmod(0o600)
            path.unlink()

        self.check(change, says='because git cannot read all commits: old.cpp')

    def test_a_repository_without_a_commit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.root = Path(tmpdir)
            self.git('init', '-q')
            self.write({'CMakeLists.txt': LIBRARY, 'Include/lib.h': '', 'lib.cpp': ''})
            self.assertRegex(self.sync(), 'because git finds no commit that has them: old.cpp')
            self.assertEqual(self.text(), LIBRARY)

    def test_a_hook_can_have_another_index(self):
        def change():
            shutil.copy(self.root / '.git/index', self.root / '.git/next')
            self.git('mv', 'Source/Lib/old.cpp', 'Source/Lib/new.cpp', **environment)

        environment = {'GIT_INDEX_FILE': '.git/next'}
        self.check(change, LIBRARY.replace('old.cpp', 'new.cpp'), environment=environment)

    def test_a_folder_outside_of_git_is_left_alone(self):
        before = LIBRARY.replace('  SOURCES', '  SOURCE_DIR ../../../sdk/src\n  SOURCES')
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(Path(tmpdir) / 'project', {'CMakeLists.txt': before})
            for folder in ('sdk/src', 'sdk'):
                self.assertRegex(self.sync(), 'Lib: These missing files stay listed, because they are in no '
                                              'repository: lib.cpp, old.cpp')
                self.assertEqual(self.text(), before)
                if folder == 'sdk/src':
                    (Path(tmpdir) / folder).mkdir(parents=True)
            # Windows can also refuse to tell anything about a drive.
            stat, realpath = os.stat, os.path.realpath

            def refuse(function, path, *arguments, **options):
                if 'sdk' in os.fsdecode(path):
                    raise OSError('The referenced account is currently locked out')
                return function(path, *arguments, **options)

            with patch('os.stat', functools.partial(refuse, stat)), \
                    patch('os.path.realpath', functools.partial(refuse, realpath)), \
                    self.assertLogs('cmake_file_sync', 'WARNING') as logs:
                result = sync_cmake_file(self.root / 'Source/Lib/CMakeLists.txt', GitStatus())
            self.assertFalse(result.has_changes)
            self.assertIn('they are in no repository: lib.cpp, old.cpp', logs.output[0])

    def test_without_git_the_folder_has_to_exist(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.root = Path(tmpdir)
            before = LIBRARY + 'cpp_library(TARGET Kit SOURCE_DIR kit SOURCES PRIVATE kit.cpp)\n'
            self.write({'CMakeLists.txt': before, 'Include/lib.h': '', 'lib.cpp': ''})
            self.assertRegex(self.sync(), 'Kit: These missing files stay listed, because there is no folder '
                                          'Source/Lib/kit: kit.cpp')
            self.assertEqual(self.text(), before.replace('      old.cpp\n', ''))

    def test_what_git_ignores_is_left_alone(self):
        before = LIBRARY.replace('old.cpp\n', 'old.cpp\n      version.cpp\n      gone.cpp\n')
        mine = 'cpp_binary(TARGET Mine SOURCES gone.cpp)\n'
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(Path(tmpdir), {'CMakeLists.txt': before, 'gone.cpp': OLD, '../Mine/gone.cpp': OLD})
            self.write({'../../.gitignore': 'version.cpp\n**/Mine/CMakeLists.txt\n',
                        '../Mine/CMakeLists.txt': mine})
            for folder in ('Lib', 'Mine'):
                (self.root / 'Source' / folder / 'gone.cpp').unlink()
            self.assertRegex(self.sync(), 'Lib: These missing files stay listed, because git ignores them: '
                                          'version.cpp')
            self.assertEqual(self.text(), before.replace('      gone.cpp\n', ''))
            self.assertEqual(self.text('../Mine/CMakeLists.txt'), mine)

    def test_a_submodule_tells_about_its_own_files(self):
        """What a repository says does not count for the files of another one."""
        allow = ('-c', 'protocol.file.allow=always')
        before = LIBRARY.replace('old.cpp\n', 'old.cpp kept.cpp\n      vendor/lapi.c vendor/ldo.c\n'
                                 '      vendor/lgc.c\n'
                                 '      vendor/config.c vendor/deep/zlib.c\n      gone.cpp\n'
                                 '      version.cpp\n')
        with tempfile.TemporaryDirectory() as tmpdir:
            deep = Path(tmpdir) / 'deep'
            self.start(deep, {'../../zlib.c': OLD})
            module = Path(tmpdir) / 'module'
            self.start(module, {'../../lapi.c': OLD, '../../ldo.c': OLD, '../../lgc.c': '// gc\n' + OLD,
                                '../../.gitignore': 'config.c\n'})
            self.git('rm', '-q', '-r', 'Source')
            self.git(*allow, 'submodule', 'add', '-q', '../deep', 'deep')
            self.git('commit', '-q', '-m', 'Deep')
            self.start(Path(tmpdir) / 'project', {
                'CMakeLists.txt': before, 'gone.cpp': OLD, 'kept.cpp': OLD, '../../.gitignore': 'version.cpp\n'})
            self.git(*allow, 'submodule', 'add', '-q', '../module', 'Source/Lib/vendor')
            self.git('commit', '-q', '-m', 'Module')
            project, self.root = self.root, self.root / 'Source/Lib/vendor'
            self.git('rm', '-q', 'lapi.c')
            self.git('commit', '-q', '-m', 'One file less')
            (self.root / 'ldo.c').unlink()
            self.git('mv', 'lgc.c', 'gc.c')
            self.root = project
            for name in ('gone.cpp', 'old.cpp', 'kept.cpp'):
                (self.root / 'Source/Lib' / name).unlink()
            self.git('update-index', '--skip-worktree', 'Source/Lib/old.cpp')
            self.git('update-index', '--assume-unchanged', 'Source/Lib/kept.cpp')
            # A hook gets this, and the index of the project is not that of the submodule.
            output = self.sync(environment={'GIT_INDEX_FILE': str(self.root / '.git/index')})
            after = before.replace('      vendor/lapi.c vendor/ldo.c\n', '').replace('lgc.c', 'gc.c').replace(
                '      gone.cpp\n', '')
            self.assertEqual(self.text(), after, output)
            for says in ('git ignores them: vendor/config.c, version.cpp|git ignores them: version.cpp, vendor/config.c',
                         'the submodule .*/Source/Lib/vendor/deep is not checked out: vendor/deep/zlib.c',
                         'this is a sparse checkout: old.cpp',
                         'git is told to assume that they have not changed: kept.cpp'):
                self.assertRegex(output, 'Lib: These missing files stay listed, because (?:' + says + ')\n')
            self.git('submodule', 'deinit', '-q', '-f', '--all')
            output = self.sync()
            self.assertRegex(output, 'because the submodule .*/Source/Lib/vendor is not checked out: '
                                     'vendor/gc.c, vendor/config.c, vendor/deep/zlib.c')
            self.assertRegex(output, 'because git ignores them: version.cpp\n')
            self.assertEqual(self.text(), after)

    def test_a_variable_can_give_the_folder(self):
        layout = 'set(layout SOURCE_DIR code)\n'
        parts = {'code/part.cpp': OLD, 'code/more.cpp': OLD}
        says = r'Lib: \$\{layout\} can hold the SOURCE_DIR, so its files are not checked'
        library = LIBRARY.replace('      lib.cpp\n      old.cpp\n', '      part.cpp\n      more.cpp\n')

        def move():
            for name in ('part.cpp', 'more.cpp'):
                self.move(name, 'code/' + name)

        for before in (layout + library.replace('TARGET Lib\n', 'TARGET Lib ${layout}\n'),
                       layout + library.replace('\n)', '\n  ${layout}\n)'),
                       layout + library.replace('\n)', '\n  COPTS -g\n  ${layout}\n)')):
            self.check(lambda: None, before=before, files=parts, says=says)
            for arguments in (), ('--renames-only',):
                self.check(move, None, *arguments, before=before, files={'part.cpp': OLD, 'more.cpp': OLD + OLD},
                           says=r'part.cpp is now code/part.cpp, but \$\{layout\} can hold the SOURCE_DIR')
        # One file in the usual folder tells that the variable holds something else, such as more files.
        before = library.replace('TARGET Lib\n', 'TARGET Lib ${options}\n')

        def move_one():
            self.move('part.cpp', 'code/part.cpp')
            self.move('more.cpp', 'most.cpp')

        self.check(move_one, before.replace('part.cpp', 'code/part.cpp').replace('more.cpp', 'most.cpp'),
                   before=before, files={'part.cpp': OLD, 'more.cpp': OLD + OLD})
        before = LIBRARY.replace('old.cpp\n', 'old.cpp\n      ${more}\n')
        self.check(lambda: (self.root / 'Source/Lib/old.cpp').unlink(), before.replace('      old.cpp\n', ''),
                   before=before)
        for new in 'new.cpp', 'code/old.cpp':
            self.check(lambda: self.move('old.cpp', new), before.replace('old.cpp', new), before=before)
        for name in ('NAMESPACE_ROOT ${layout}', 'SOURCE_DIR code\n  COPTS ${layout}'):
            before = library.replace('TARGET Lib\n', f'TARGET Lib\n  {name}\n')
            files = parts if 'code' in name else {'part.cpp': OLD, 'more.cpp': OLD}
            folder = 'Source/Lib/code' if 'code' in name else 'Source/Lib'
            self.check(lambda: [(self.root / folder / other).unlink() for other in ('part.cpp', 'more.cpp')],
                       before.replace('      part.cpp\n      more.cpp\n', ''), before=before, files=files)

    def test_what_git_takes_for_a_rename_can_be_another_file(self):
        before = LIBRARY + 'cpp_library(TARGET Text SOURCES PRIVATE text.cpp)\n'

        def change():
            self.move('old.cpp', 'text.cpp')

        says = 'Lib: git reports that old.cpp is now text.cpp, but another list has that file'
        self.check(change, before=before, says=says)
        # The other list can be in another file.
        test = 'cpp_test(TARGET Test SOURCES text.cpp)\n'
        self.check(lambda: self.move('old.cpp', 'Tests/text.cpp'), files={'Tests/CMakeLists.txt': test},
                   says=says.replace('text.cpp', 'Tests/text.cpp'))

    def test_a_moved_folder_leaves_files_behind(self):
        before = LIBRARY.replace(
            'old.cpp\n', '../Shared/shared.cpp\n      gone.cpp lost.cpp older.cpp\n      new.cpp\n      kept.cpp\n')
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(Path(tmpdir), {'CMakeLists.txt': before, '../Shared/shared.cpp': 'int shared;\n',
                                      'gone.cpp': 'int gone;\n', 'lost.cpp': 'int lost;\n', 'older.cpp': '',
                                      'kept.cpp': 'int kept;\n' + OLD})
            (self.root / 'Source/Core').mkdir()
            self.git('rm', '-q', 'Source/Lib/older.cpp')
            self.git('commit', '-q', '-m', 'One file less')
            self.git('rm', '-q', 'Source/Lib/lost.cpp')
            self.git('mv', 'Source/Lib', 'Source/Core/Lib')
            (self.root / 'Source/Core/Lib/gone.cpp').unlink()
            self.git('mv', 'Source/Core/Lib/kept.cpp', 'Source/Core/Lib/other.cpp')
            (self.root / 'Source/Core/Lib/kept.cpp').write_text('int another;\n')
            output = self.sync()
            self.assertIn('git reports that kept.cpp is now other.cpp, but there is another file with the old '
                          'name', output)
            self.assertRegex(output, 'because git has moved the CMakeLists.txt away from .*/Source/Lib, where '
                                     'they still exist: ../Shared/shared.cpp')
            self.assertRegex(output, 'because git finds no commit that has them: new.cpp')
            self.assertEqual((self.root / 'Source/Core/Lib/CMakeLists.txt').read_text(),
                             before.replace('      gone.cpp lost.cpp older.cpp\n', ''))

    def test_files_of_a_moved_folder_can_have_new_names(self):
        before = (LIBRARY.replace('old.cpp\n', 'old.cpp\n      parts/part.cpp\n').replace(
            '\n)', '\n  PRECOMPILE_HEADERS PUBLIC lib.h\n  DATA ${CMAKE_CURRENT_SOURCE_DIR}/images old.cpp\n)')
            + 'flatbuffer_cpp_library(TARGET Schemas SCHEMAS old.fbs)\n')
        with tempfile.TemporaryDirectory() as tmpdir:
            self.start(Path(tmpdir), {'CMakeLists.txt': before, **{
                name: f'// {name}\n' + OLD for name in ('parts/part.cpp', 'images/a.png', 'images/b.png', 'old.fbs')}})
            (self.root / 'Source/Core').mkdir()
            self.git('mv', 'Source/Lib', 'Source/Core/Lib')
            for old, new in (('Include/lib.h', 'Include/all.h'), ('old.cpp', 'new.cpp'), ('images', 'icons'),
                             ('parts/part.cpp', 'other/part.cpp'), ('old.fbs', 'new.fbs')):
                (self.root / 'Source/Core/Lib' / new).parent.mkdir(exist_ok=True)
                self.git('mv', 'Source/Core/Lib/' + old, 'Source/Core/Lib/' + new)
            for _ in range(2):
                self.sync()
                self.assertEqual((self.root / 'Source/Core/Lib/CMakeLists.txt').read_text(),
                                 before.replace('lib.h', 'all.h').replace('old.', 'new.').replace(
                                     'images', 'icons').replace('parts/', 'other/'))

    def test_a_large_change_has_renames_too(self):
        def change():
            self.git('config', 'status.renameLimit', '1')
            for name in names:
                self.move(name + '.cpp', name + '2.cpp')
                with open(self.root / 'Source/Lib' / (name + '2.cpp'), 'a') as file:
                    file.write('// More\n')
            self.git('add', '-A')

        names = ('old', 'one', 'two')
        before = LIBRARY.replace('old.cpp', 'old.cpp one.cpp two.cpp')
        self.check(change, before.replace('old', 'old2').replace('one', 'one2').replace('two', 'two2'),
                   before=before, files={name + '.cpp': f'// {name}\n' + OLD for name in names})

    def test_a_piece_of_an_expression_is_no_file(self):
        before = LIBRARY.replace('old.cpp\n', '$<$<CONFIG:Debug>:old.cpp\n      part.cpp\n      more.cpp>\n')

        def change():
            self.move('more.cpp', 'most.cpp')
            (self.root / 'Source/Lib/part.cpp').unlink()

        self.check(change, before.replace('      part.cpp\n', ''), before=before,
                   files={'part.cpp': OLD, 'more.cpp': OLD + OLD})

    def test_a_conflict_is_left_to_the_author(self):
        lines = '      old.cpp\n'
        before = LIBRARY.replace(lines, f'<<<<<<< HEAD\n      gone.cpp\n=======\n{lines}>>>>>>> two\n')
        self.check(lambda: (self.root / 'Source/Lib/old.cpp').unlink(), before=before, code=1,
                   says='Unresolved merge conflict at line 7')

    def test_nothing_changes_when_git_fails(self):
        def change():
            self.move('old.cpp', 'new.cpp')
            (self.root / '.git/HEAD').write_text('nothing\n')

        self.check(change, code=1, says='git status failed: .*so it changes nothing')
        with tempfile.TemporaryDirectory() as empty:
            self.check(lambda: self.move('old.cpp', 'new.cpp'), code=1, environment={'PATH': empty},
                       says='git executable not found in PATH. .*so it changes nothing')

    def test_a_submodule_has_its_own_renames(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            roots = (Path(tmpdir), Path(tmpdir) / 'Source/Sub')
            for root in roots:
                self.start(root, {})
                self.move('old.cpp', root.name + '.cpp')
            self.root = roots[0]
            self.sync()
            for self.root in roots:
                self.assertEqual(self.text(), LIBRARY.replace('old.cpp', self.root.name + '.cpp'))

    def test_only_the_case_of_a_folder_changes(self):
        before = LIBRARY.replace('\n)', '\n  DATA Images\n)')

        def move():
            # Windows takes both names for one folder.
            self.move('Images', 'other')
            self.move('other', 'images')
        self.check(move, before.replace('Images', 'images'), before=before, files={'Images/a.png': 'a' * 100})

    @unittest.skipIf(os.name == 'nt' or sys.platform == 'darwin', 'needs a system that heeds the case')
    def test_a_name_that_differs_in_case_is_reported(self):
        self.check(lambda: None, before=LIBRARY.replace('old.cpp', 'Old.cpp'),
                   says='Lib: Old.cpp has the name old.cpp on disk')

    def test_a_call_that_only_cmake_can_read_does_not_matter(self):
        before = ('set(tool TARGET Tool SOURCES tool.cpp)\ncpp_binary(${tool})\n'
                  'function(add_files)\n  genrule(${ARGN})\nendfunction()\n' + LIBRARY)
        self.check(lambda: self.move('old.cpp', 'new.cpp'), before.replace('old.cpp', 'new.cpp'),
                   before=before, says='Missing TARGET in cpp_binary at line 2, so this call is left as it is')

    def test_the_output_of_a_rule_in_a_function_is_no_missing_file(self):
        self.check(lambda: None, before=(
            'function(add_files)\n  genrule(TARGET Files OUTPUTS made.cpp TOOL make.py)\nendfunction()\n'
            'add_files()\n' + LIBRARY.replace('old.cpp', 'old.cpp made.cpp')))


class TestGetGitStatus(unittest.TestCase):
    """Tests for the get_git_status function."""

    def test_parse_rename(self):
        mock_output = "R  new_file.cpp\0old_file.cpp\0"

        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr='')
            status = get_git_status()

        self.assertTrue(status.has_renames)
        self.assertEqual(status.renames.get('old_file.cpp'), 'new_file.cpp')

    def test_parse_multiple_renames(self):
        mock_output = "R  b.cpp\0a.cpp\0 M other.cpp\0R  y.hpp\0x.hpp\0"

        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr='')
            status = get_git_status()

        self.assertEqual(len(status.renames), 2)
        self.assertEqual(status.renames['a.cpp'], 'b.cpp')
        self.assertEqual(status.renames['x.hpp'], 'y.hpp')

    def test_parse_deleted_files(self):
        mock_output = " D one.cpp\0D  two.cpp\0 M three.cpp\0RD five.cpp\0four.cpp\0CD six.cpp\0seven.cpp\0"

        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr='')
            status = get_git_status()

        self.assertEqual(status.deleted, {'one.cpp', 'two.cpp', 'four.cpp', 'five.cpp', 'six.cpp'})
        self.assertEqual(status.renames, {})

    def test_git_failure(self):
        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=128, stdout='', stderr='dubious ownership')
            with self.assertRaisesRegex(GitError, 'dubious ownership'):
                get_git_status()


class TestFindIgnored(unittest.TestCase):
    """Tests for the find_ignored function."""

    def test_without_git(self):
        with patch('cmake_file_sync.run_git_command', side_effect=GitError('no git')):
            self.assertEqual(find_ignored(Path('/project'), ['src']), set())

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_the_repository_of_the_directory_decides(self):
        """Not that of the directory in which the script was started."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(os.path.realpath(tmpdir))
            subprocess.run(['git', 'init', '-q', str(root)], check=True, capture_output=True)
            (root / '.gitignore').write_text('/build/\n')
            for name in ('build', 'sub/build', 'sub/src'):
                (root / name).mkdir(parents=True)
            full = (root / 'build').as_posix()
            self.assertEqual(find_ignored(root, ['build', 'sub', 'sub/build', full]), {'build', full})
            self.assertEqual(find_ignored(root / 'sub', ['build', 'src']), set())


class TestSetupLogging(unittest.TestCase):
    """Tests for the setup_logging function."""

    def setUp(self):
        # Store original level to restore after each test
        import logging
        self.original_level = logging.root.level
        # Clear handlers to avoid duplicates
        logging.root.handlers = []

    def tearDown(self):
        import logging
        logging.root.level = self.original_level
        logging.root.handlers = []

    def test_default_logging(self):
        import logging
        setup_logging()
        # Should be INFO
        self.assertEqual(logging.root.level, logging.INFO)

    def test_verbose_logging(self):
        import logging
        setup_logging(verbose=True)
        self.assertEqual(logging.root.level, logging.DEBUG)

    def test_quiet_logging(self):
        import logging
        setup_logging(quiet=True)
        self.assertEqual(logging.root.level, logging.WARNING)


class TestMultipleTargets(unittest.TestCase):
    """Tests for handling CMakeLists.txt with multiple targets."""

    def test_update_multiple_targets(self):
        cmake_content = '''
cpp_library(
    TARGET LibA
    SOURCES
        "lib_a_old.cpp"
)

cpp_library(
    TARGET LibB
    SOURCES
        "lib_b_old.cpp"
)

cpp_binary(
    TARGET App
    SOURCES
        "app_old.cpp"
)
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(cmake_content)
            temp_path = Path(f.name)

        try:
            renames = {
                'lib_a_old.cpp': 'lib_a_new.cpp',
                'app_old.cpp': 'app_new.cpp',
            }
            result = update_cmake_content(temp_path, renames)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)
            self.assertIn('LibA', result.targets_updated)
            self.assertIn('App', result.targets_updated)
            self.assertNotIn('LibB', result.targets_updated)

            self.assertIn('"lib_a_new.cpp"', result.updated_content)
            self.assertIn('"lib_b_old.cpp"', result.updated_content)  # Unchanged
            self.assertIn('"app_new.cpp"', result.updated_content)
        finally:
            temp_path.unlink()


class TestEdgeCases(unittest.TestCase):
    """Tests for edge cases and error conditions."""

    def test_empty_cmake_file(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('')
            temp_path = Path(f.name)

        try:
            result = update_cmake_content(temp_path, {'old.cpp': 'new.cpp'})
            self.assertTrue(result.success)
            self.assertFalse(result.has_changes)
        finally:
            temp_path.unlink()

    def test_malformed_cmake_file(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('cpp_library(\n')  # Unterminated
            temp_path = Path(f.name)

        try:
            result = update_cmake_content(temp_path, {})
            # Parser should handle or error gracefully
            # The actual behavior depends on cmake_parser
        finally:
            temp_path.unlink()

    def test_special_characters_in_path(self):
        result = resolve_file_path('src/file-with-dashes.cpp', Path('/project'))
        self.assertEqual(result, Path('/project/src/file-with-dashes.cpp'))

    def test_windows_path_separators(self):
        # The function should handle both / and \ in paths
        renames = {'Source\\old.cpp': 'Source\\new.cpp'}
        # apply_rename normalizes paths internally
        result = apply_rename('old.cpp', renames, Path('Source'))
        # May or may not match depending on implementation
        # This tests that it doesn't crash


class TestTargetChanges(unittest.TestCase):
    """Tests for the TargetChanges dataclass."""

    def test_no_changes(self):
        changes = TargetChanges(target_name='Test')
        self.assertFalse(changes.has_changes)
        self.assertEqual(changes.summary(), "no changes")

    def test_missing_sources(self):
        changes = TargetChanges(
            target_name='Test',
            missing_sources=['old1.cpp', 'old2.cpp']
        )
        self.assertTrue(changes.has_changes)
        self.assertIn('2 missing sources', changes.summary())

    def test_missing_headers(self):
        changes = TargetChanges(
            target_name='Test',
            missing_headers=['old.hpp']
        )
        self.assertTrue(changes.has_changes)
        self.assertIn('1 missing headers', changes.summary())

    def test_mixed_missing(self):
        changes = TargetChanges(
            target_name='Test',
            missing_sources=['old.cpp'],
            missing_headers=['old.hpp'],
            missing_schemas=['old.fbs']
        )
        self.assertTrue(changes.has_changes)
        summary = changes.summary()
        self.assertIn('1 missing sources', summary)
        self.assertIn('1 missing headers', summary)
        self.assertIn('1 missing schemas', summary)


class TestFindOnDisk(unittest.TestCase):
    """Tests for the find_on_disk function."""

    def test_the_path_has_the_names_of_the_disk(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'Src').mkdir()
            (root / 'Src/Main.cpp').touch()
            for entry in ('Src/Main.cpp', 'src/main.cpp', '../' + root.name + '/Src/Main.cpp',
                          (root / 'Src/Main.cpp').as_posix(), (root / 'Src/MAIN.cpp').as_posix()):
                with self.subTest(entry=entry):
                    path = find_on_disk(root, entry)
                    self.assertTrue(path.exists())
                    self.assertTrue(path.samefile(root / 'Src/Main.cpp'))
            for entry in ('other.cpp', 'Src/other.cpp', 'Other/Main.cpp', '[[Src/Main.cpp]]',
                          (root / 'other.cpp').as_posix()):
                with self.subTest(entry=entry):
                    self.assertIsNone(find_on_disk(root, entry))


class TestSyncCmakeWithFilesystem(unittest.TestCase):
    """Tests for the sync_cmake_with_filesystem function."""

    def test_detect_missing_source_file(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "existing.cpp"
        "missing.cpp"
)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)

            # Create CMakeLists.txt
            cmake_path = tmppath / 'CMakeLists.txt'
            cmake_path.write_text(cmake_content, newline='\n')

            # Only create existing.cpp, not missing.cpp
            (tmppath / 'existing.cpp').write_text('')

            result = sync_cmake_with_filesystem(cmake_path)

            self.assertTrue(result.success)
            self.assertTrue(result.has_changes)
            self.assertIn('MyLib', result.targets_updated)
            # missing.cpp should be removed
            self.assertNotIn('"missing.cpp"', result.updated_content)
            # existing.cpp should remain
            self.assertIn('"existing.cpp"', result.updated_content)

    def test_no_changes_when_all_files_exist(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "main.cpp"
)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            cmake_path = tmppath / 'CMakeLists.txt'
            cmake_path.write_text(cmake_content, newline='\n')

            # Create exactly the file listed
            (tmppath / 'main.cpp').write_text('')

            result = sync_cmake_with_filesystem(cmake_path)

            self.assertTrue(result.success)
            # No changes because all listed files exist
            self.assertFalse(result.has_changes)


class TestFilesystemSyncMode(unittest.TestCase):
    """Tests for filesystem sync mode in sync_cmake_file."""

    def test_renames_only_mode(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "old.cpp"
)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            cmake_path = tmppath / 'CMakeLists.txt'
            cmake_path.write_text(cmake_content, newline='\n')

            # No git renames
            git_status = GitStatus()

            result = sync_cmake_file(
                cmake_path,
                git_status=git_status,
                dry_run=True,
                renames_only=True
            )

            # Should have no changes in renames-only mode without renames
            self.assertFalse(result.has_changes)

    def test_detects_missing_files(self):
        cmake_content = '''
cpp_library(
    TARGET MyLib
    SOURCES
        "existing.cpp"
        "deleted.cpp"
)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            cmake_path = tmppath / 'CMakeLists.txt'
            cmake_path.write_text(cmake_content, newline='\n')

            # Only create existing.cpp
            (tmppath / 'existing.cpp').write_text('')
            # deleted.cpp doesn't exist

            result = sync_cmake_file(
                cmake_path,
                git_status=None,
                dry_run=True,
                renames_only=False
            )

            self.assertTrue(result.success)
            # Should detect deleted.cpp is missing
            self.assertTrue(result.has_changes)


class TestRemoveTokensFromContent(unittest.TestCase):
    """Removal splices the tokenizer's spans; everything else keeps its bytes."""

    def test_no_tokens_leaves_the_content_identical(self):
        content = 'cpp_library(TARGET L SOURCES PRIVATE "a.cpp")'
        self.assertEqual(remove_tokens_from_content(content, []), content)

    def test_a_line_holding_only_the_entry_is_dropped(self):
        content = '\n'.join([
            'cpp_library(',
            '    TARGET L',
            '    SOURCES',
            '        PRIVATE',
            '            "a.cpp"',
            '            "gone.cpp"',
            ')',
        ])
        statement = parse_targets(content, "L")[0].statement
        tokens = find_value_tokens(statement, ("SOURCES",), {"gone.cpp"})
        updated = remove_tokens_from_content(content, tokens)
        self.assertNotIn("gone.cpp", updated)
        self.assertIn('            "a.cpp"', updated)
        self.assertIn("        PRIVATE", updated)

    def test_a_trailing_comment_keeps_its_line(self):
        """Only the removed span goes; a line with anything else left stays."""
        content = '\n'.join([
            'cpp_library(',
            '    TARGET L',
            '    SOURCES PRIVATE "gone.cpp"  # why it was here',
            ')',
        ])
        statement = parse_targets(content, "L")[0].statement
        tokens = find_value_tokens(statement, ("SOURCES",), {"gone.cpp"})
        updated = remove_tokens_from_content(content, tokens)
        self.assertNotIn("gone.cpp", updated)
        self.assertIn("# why it was here", updated)

    def test_two_entries_on_one_line_both_go(self):
        content = 'cpp_library(TARGET L SOURCES PRIVATE "a.cpp" "b.cpp" "c.cpp")'
        statement = parse_targets(content, "L")[0].statement
        tokens = find_value_tokens(statement, ("SOURCES",), {"a.cpp", "c.cpp"})
        updated = remove_tokens_from_content(content, tokens)
        self.assertNotIn("a.cpp", updated)
        self.assertNotIn("c.cpp", updated)
        self.assertIn('"b.cpp"', updated)

    def test_a_token_whose_text_moved_is_skipped(self):
        """Tokens parsed from other text must not splice at a stale position."""
        content = 'cpp_library(TARGET L SOURCES PRIVATE "a.cpp")'
        statement = parse_targets(content, "L")[0].statement
        tokens = find_value_tokens(statement, ("SOURCES",), {"a.cpp"})
        shifted = "# a line nobody parsed\n" + content
        self.assertEqual(remove_tokens_from_content(shifted, tokens), shifted)

    def test_a_token_spanning_lines_is_removed_with_the_lines_it_emptied(self):
        content = '\n'.join([
            'cpp_library(',
            '    TARGET L',
            '    SOURCES',
            '        PRIVATE',
            '            "a.cpp"',
            '            [[',
            'gone.cpp]]',
            '            "b.cpp"',
            ')',
        ])
        statement = parse_targets(content, "L")[0].statement
        tokens = find_value_tokens(statement, ("SOURCES",), {"gone.cpp"})
        self.assertEqual(len(tokens), 1)
        self.assertEqual(remove_tokens_from_content(content, tokens),
                         content.replace('            [[\ngone.cpp]]\n', ''))

    def test_a_token_whose_column_runs_past_its_line_is_skipped(self):
        content = 'ab\ncd\n'
        stale = Token('cd', 0, 0, 3)
        self.assertEqual(remove_tokens_from_content(content, [stale]), content)

    def test_text_after_a_token_spanning_lines_keeps_its_line(self):
        content = 'f(a [[\nb]] c\nd)'
        tokens = [token for token in parse(content).statements[0].arguments
                  if token.value == '[[\nb]]']
        self.assertEqual(remove_tokens_from_content(content, tokens),
                         'f(a  c\nd)')


class TestBracketArgumentEntries(unittest.TestCase):
    """A bracket argument is one entry, named by its content.

    Read as script, `[[a b.cpp]]` is the entries `[[a` and `b.cpp]]`, neither
    of which is on disk, so a sync deletes both though CMake reads one file,
    `a b.cpp`, which exists.
    """

    CONTENT = '\n'.join([
        'cpp_library(',
        '    TARGET MyLib',
        '    SOURCES',
        '        PRIVATE',
        '            [[a b.cpp]]',
        '            [=[Gone.cpp]=]',
        '            "c.cpp"',
        ')',
    ])

    def _sync(self, *present):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name in present:
                (root / name).write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(self.CONTENT, newline='\n')
            return sync_cmake_with_filesystem(cmake_path)

    def test_an_existing_file_in_a_bracket_argument_is_kept(self):
        result = self._sync('a b.cpp', 'Gone.cpp', 'c.cpp')
        self.assertEqual(result.errors, [])
        self.assertEqual(result.targets_updated, [])
        self.assertEqual(result.updated_content, self.CONTENT)

    def test_a_bracket_entry_holding_a_dollar_is_not_judged(self):
        """CMake reads `$` in a bracket literally; the check declines it."""
        content = 'cpp_library(TARGET L SOURCES PRIVATE [[a$b.cpp]] [[c\\d.cpp]])'
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_path = Path(tmpdir) / 'CMakeLists.txt'
            cmake_path.write_text(content, newline='\n')
            result = sync_cmake_with_filesystem(cmake_path)
        self.assertEqual(result.updated_content, content)

    def test_a_missing_file_in_a_bracket_argument_is_removed_whole(self):
        result = self._sync('a b.cpp', 'c.cpp')
        self.assertEqual(result.errors, [])
        self.assertEqual(result.updated_content,
                         self.CONTENT.replace('            [=[Gone.cpp]=]\n',
                                              ''))


class TestSyncPreservesFileListStructure(unittest.TestCase):
    """A removal must not disturb what the parser flattens away.

    The parsed target carries a flat list, so a list regenerated from it holds
    no visibility groups and no platform buckets, and its entries precede the
    first access keyword -- a shape Targets rejects outright.
    """

    CONTENT = '\n'.join([
        'cpp_library(',
        '    TARGET MyLib',
        '    HEADER_DIR "${CMAKE_CURRENT_LIST_DIR}"',
        '    SOURCES',
        '        PUBLIC',
        '            "Include/Api.hpp"',
        '            "Include/Gone.hpp"',
        '        PRIVATE',
        '            "Kept.cpp"',
        '            "Deleted.cpp"',
        '            WINDOWS',
        '                "Win32/Plat.cpp"',
        '            DEFAULT',
        '                "Posix/Plat.cpp"',
        '    DATA',
        '        "runtime.json"',
        '    FUTURE_KEYWORD',
        '        alpha',
        '    DEPENDENCIES',
        '        PRIVATE',
        '            Composer::Core::Core',
        ')',
    ])

    PRESENT = [
        'Include/Api.hpp',
        'Kept.cpp',
        'Win32/Plat.cpp',
        'Posix/Plat.cpp',
        'runtime.json',
    ]

    def _sync(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for relative in self.PRESENT:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(self.CONTENT, newline='\n')
            return sync_cmake_with_filesystem(cmake_path)

    def test_only_the_missing_entries_are_removed(self):
        result = self._sync()
        self.assertNotIn('Deleted.cpp', result.updated_content)
        self.assertNotIn('Include/Gone.hpp', result.updated_content)
        for kept in self.PRESENT:
            self.assertIn(kept, result.updated_content)

    def test_visibility_groups_and_sentinels_survive(self):
        updated = self._sync().updated_content
        for word in ('PUBLIC', 'PRIVATE', 'WINDOWS', 'DEFAULT'):
            self.assertIn(word, updated)

    def test_no_entry_is_left_before_the_first_access_keyword(self):
        """Targets rejects a SOURCES entry that precedes PUBLIC/PRIVATE."""
        updated = self._sync().updated_content
        lines = [line.strip() for line in updated.split('\n')]
        sources = lines.index('SOURCES')
        self.assertEqual(lines[sources + 1], 'PUBLIC')

    def test_no_entry_is_duplicated(self):
        updated = self._sync().updated_content
        self.assertEqual(updated.count('"Kept.cpp"'), 1)
        self.assertEqual(updated.count('"Win32/Plat.cpp"'), 1)

    def test_other_keywords_and_unknown_blocks_are_untouched(self):
        updated = self._sync().updated_content
        self.assertIn('DATA', updated)
        self.assertIn('"runtime.json"', updated)
        self.assertIn('FUTURE_KEYWORD', updated)
        self.assertIn('alpha', updated)
        self.assertIn('Composer::Core::Core', updated)

    def test_an_entry_shared_with_another_keyword_is_not_removed_from_it(self):
        """DATA may name the same file; only the searched keyword is edited."""
        content = self.CONTENT.replace(
            '        "runtime.json"', '        "Deleted.cpp"')
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for relative in self.PRESENT[:-1]:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(content, newline='\n')
            updated = sync_cmake_with_filesystem(cmake_path).updated_content
        data = updated.split('DATA')[1]
        self.assertIn('"Deleted.cpp"', data)


class TestSyncAcrossSeveralTargets(unittest.TestCase):
    """Every removal is collected before any is applied.

    Splicing one target's entries shifts the lines the next target's tokens
    name, so applying them a target at a time cuts the wrong lines.
    """

    CONTENT = '\n'.join([
        'cpp_library(',
        '    TARGET First',
        '    SOURCES',
        '        PRIVATE',
        '            "first_gone.cpp"',
        '            "first_kept.cpp"',
        ')',
        '',
        'cpp_library(',
        '    TARGET Second',
        '    SOURCES',
        '        PRIVATE',
        '            "second_gone.cpp"',
        '            "second_kept.cpp"',
        ')',
    ])

    def test_both_targets_lose_exactly_their_missing_entries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'first_kept.cpp').write_text('')
            (root / 'second_kept.cpp').write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(self.CONTENT, newline='\n')
            result = sync_cmake_with_filesystem(cmake_path)

        self.assertNotIn('first_gone.cpp', result.updated_content)
        self.assertNotIn('second_gone.cpp', result.updated_content)
        self.assertIn('"first_kept.cpp"', result.updated_content)
        self.assertIn('"second_kept.cpp"', result.updated_content)
        self.assertEqual(result.targets_updated, ['First', 'Second'])

class TestValuesSpelledLikeArguments(unittest.TestCase):
    """A value is unquoted once, where its token is read, and never again.

    A quoted argument's value may itself be spelled like a bracket argument;
    unquoting it a second time names a different file, which the sync then
    finds missing and deletes.
    """

    def _sync(self, content, *present):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for relative in present:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(content, newline='\n')
            return sync_cmake_with_filesystem(cmake_path)

    def test_a_quoted_entry_spelled_like_a_bracket_is_kept(self):
        content = 'cpp_library(TARGET L SOURCES PRIVATE "[[a.cpp]]" b.cpp)'
        result = self._sync(content, '[[a.cpp]]', 'b.cpp')
        self.assertEqual(result.updated_content, content)

    def test_a_quoted_source_dir_spelled_like_a_bracket_is_kept(self):
        content = ('cpp_library(TARGET L SOURCE_DIR "[[Src]]" '
                   'SOURCES PRIVATE a.cpp)')
        result = self._sync(content, '[[Src]]/a.cpp')
        self.assertEqual(result.updated_content, content)


class TestTargetDirectories(unittest.TestCase):
    """An entry is looked for where its target's HEADER_DIR or SOURCE_DIR
    puts it."""

    def _tree(self, tmpdir, relative):
        path = Path(tmpdir) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('')
        return Path(tmpdir)

    def _changes(self, root, *directory_lines):
        content = '\n'.join([
            'cpp_library(',
            '    TARGET Thing',
            *directory_lines,
            '    SOURCES',
            '        PUBLIC',
            '            "Lib/Thing.hpp"',
            '        PRIVATE',
            '            "Thing.cpp"',
            ')',
        ])
        target = parse_targets(content, "L")[0]
        return compute_target_changes(root, target)

    def test_default_header_root_is_include(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Include/Lib/Thing.hpp')
            self.assertEqual(self._changes(root).missing_headers, [])

    def test_a_header_beside_the_cmake_file_is_kept(self):
        """The project can set HEADER_DIR in a file that this tool does not read."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Lib/Thing.hpp')
            with self.assertLogs('cmake_file_sync', 'WARNING') as logs:
                self.assertEqual(self._changes(root).missing_headers, [])
            self.assertIn('Lib/Thing.hpp is not in', logs.output[0])
            changes = self._changes(root, '    HEADER_DIR include')
            self.assertEqual(changes.missing_headers, ['Lib/Thing.hpp'])

    def test_the_header_dir_of_the_project_counts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'CMakeLists.txt').write_text(
                'project(P)\ntargets_configure(TESTING HEADER_DIR public CXX_STANDARD 20)\n')
            self._tree(tmpdir, 'Source/A/public/Here.hpp')
            cmake_path = root / 'Source' / 'A' / 'CMakeLists.txt'
            cmake_path.write_text('cpp_library(TARGET A SOURCES PUBLIC Here.hpp Gone.hpp)\n',
                                  newline='\n')
            result = sync_cmake_with_filesystem(cmake_path)
            self.assertEqual(result.updated_content,
                             'cpp_library(TARGET A SOURCES PUBLIC Here.hpp )\n')

    def test_a_header_is_only_missing_from_a_folder_that_is_certain(self):
        library = 'cpp_library(TARGET Core SOURCES PUBLIC core.h gone.h PRIVATE core.cpp)\n'
        settings = 'targets_configure(HEADER_DIR %s CXX_STANDARD 20)\n'
        for name, files, certain in (
                ('a variable', {'CMakeLists.txt': 'project(P)\n' + settings
                                % '"${CMAKE_CURRENT_SOURCE_DIR}/headers"',
                                'headers/core.h': ''}, True),
                ('capitals', {'CMakeLists.txt': 'PROJECT(P)\n'
                              + settings.replace('targets', 'TARGETS') % 'headers',
                              'Core/headers/core.h': ''}, True),
                ('an included file', {'CMakeLists.txt': 'project(P)\ninclude(cmake/settings.cmake)\n',
                                      'cmake/settings.cmake': settings
                                      % '${CMAKE_CURRENT_LIST_DIR}/../headers',
                                      'headers/core.h': ''}, True),
                ('a call that this tool does not see', {
                    'CMakeLists.txt': 'project(P)\ninclude(Settings)\n',
                    'Core/headers/core.h': ''}, False),
                ('another variable', {'CMakeLists.txt': 'project(P)\n' + settings % '${HEADERS}',
                                      'Core/Include/other.h': ''}, False)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmpdir:
                for path, text in {**files, 'Core/CMakeLists.txt': library, 'Core/core.cpp': ''}.items():
                    (Path(tmpdir) / path).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmpdir) / path).write_text(text, newline='\n')
                result = sync_cmake_with_filesystem(Path(tmpdir) / 'Core/CMakeLists.txt')
                self.assertEqual(result.updated_content,
                                 library.replace('gone.h ', ' ') if certain else library)

    def test_a_call_in_a_function_is_left_alone(self):
        text = ('function(add_tool name)\n  cpp_binary(TARGET ${name} SOURCES main.cpp)\nendfunction()\n'
                'MACRO(add_lib)\n  cpp_library(TARGET Lib SOURCES PRIVATE lib.cpp)\nENDMACRO()\n'
                'CPP_BINARY(TARGET App SOURCES app.cpp gone.cpp)\n')
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / 'CMakeLists.txt'
            path.write_text(text, newline='\n')
            (Path(tmpdir) / 'app.cpp').touch()
            self.assertEqual(sync_cmake_with_filesystem(path).updated_content,
                             text.replace(' gone.cpp', ' '))

    def test_the_rest_of_the_file_keeps_its_bytes(self):
        text = (b'# Gr\xf6\xdfe\r\nproject(P)\n'
                b'cpp_library(TARGET A SOURCES PRIVATE\r\n  a.cpp\n  gone.cpp\r\n)\n')
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / 'CMakeLists.txt'
            path.write_bytes(text)
            (Path(tmpdir) / 'a.cpp').touch()
            self.assertTrue(sync_cmake_file(path).success)
            self.assertEqual(path.read_bytes(), text.replace(b'  gone.cpp\r\n', b''))

    def test_relative_header_dir_is_taken_from_the_cmake_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Testing/Include/Lib/Thing.hpp')
            changes = self._changes(root, '    HEADER_DIR "Testing/Include"')
            self.assertEqual(changes.missing_headers, [])

    def test_header_dir_replaces_the_default_root(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Include/Lib/Thing.hpp')
            changes = self._changes(root, '    HEADER_DIR "Testing/Include"')
            self.assertEqual(changes.missing_headers, ['Lib/Thing.hpp'])

    def test_list_directory_variables_name_the_cmake_directory(self):
        for header_dir, written in (
                ('${CMAKE_CURRENT_LIST_DIR}', 'Lib/Thing.hpp'),
                ('${CMAKE_CURRENT_SOURCE_DIR}/Public',
                 'Public/Lib/Thing.hpp')):
            with self.subTest(header_dir=header_dir), \
                    tempfile.TemporaryDirectory() as tmpdir:
                root = self._tree(tmpdir, written)
                changes = self._changes(
                    root, f'    HEADER_DIR "{header_dir}"')
                self.assertEqual(changes.missing_headers, [])

    def test_an_unresolvable_header_dir_judges_no_header(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with self.assertLogs('cmake_file_sync', 'WARNING') as logs:
                changes = self._changes(
                    root, '    HEADER_DIR "${SOMEWHERE}"')
            self.assertEqual(changes.missing_headers, [])
            self.assertEqual(changes.missing_sources, ['Thing.cpp'])
            self.assertIn('Thing: HEADER_DIR cannot be resolved',
                          logs.output[0])

    def test_source_dir_is_where_sources_are_looked_for(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Private/Thing.cpp')
            self.assertEqual(self._changes(root).missing_sources,
                             ['Thing.cpp'])
            changes = self._changes(root, '    SOURCE_DIR "Private"')
            self.assertEqual(changes.missing_sources, [])

    def test_an_unresolvable_source_dir_judges_no_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            changes = self._changes(root, '    SOURCE_DIR "${SOMEWHERE}"')
            self.assertEqual(changes.missing_sources, [])
            self.assertEqual(changes.missing_headers, ['Lib/Thing.hpp'])

    def test_an_unquoted_source_dir_holding_a_variable_judges_no_source(self):
        """`Src/${X}` is one argument; its leading `Src/` is no directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'Src/Other.cpp')
            changes = self._changes(root, '    SOURCE_DIR Src/${SOMEWHERE}')
            self.assertEqual(changes.missing_sources, [])

    def test_a_source_dir_holding_an_escape_keeps_its_sources(self):
        """`Gen\\ Src` names `Gen Src`, where the sources are; a sync that
        looked for them under the spelling would delete both."""
        for source_dir in ('Gen\\ Src', '"Gen\\ Src"'):
            content = '\n'.join([
                'cpp_library(',
                '    TARGET Thing',
                f'    SOURCE_DIR {source_dir}',
                '    SOURCES',
                '        PRIVATE',
                '            "A.cpp"',
                '            "B.cpp"',
                ')',
            ])
            with self.subTest(source_dir=source_dir), \
                    tempfile.TemporaryDirectory() as tmpdir:
                root = self._tree(tmpdir, 'Gen Src/A.cpp')
                self._tree(tmpdir, 'Gen Src/B.cpp')
                cmake_path = root / 'CMakeLists.txt'
                cmake_path.write_text(content, newline='\n')
                with self.assertLogs('cmake_file_sync', 'WARNING') as logs:
                    result = sync_cmake_with_filesystem(cmake_path)
                self.assertEqual(result.updated_content, content)
                self.assertIn('Thing: SOURCE_DIR cannot be resolved',
                              '\n'.join(logs.output))

    def test_a_header_dir_holding_a_list_judges_no_header(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._tree(tmpdir, 'A/Lib/Thing.hpp')
            with self.assertLogs('cmake_file_sync', 'WARNING'):
                changes = self._changes(root, '    HEADER_DIR "A;B"')
            self.assertEqual(changes.missing_headers, [])


class TestUnexpandedEntries(unittest.TestCase):
    """An entry only CMake can read is one entry nobody here judges.

    Split at the reference, `Gen/${NAME}.cpp` reads as the entries `Gen/` and
    `.cpp`, neither of which is on disk, so a sync deletes both and leaves the
    reference standing alone in the list. Read whole, it still names a file
    only a configure can, `My\\ File.cpp` names `My File.cpp`, and
    `A.cpp;B.cpp` names two files, none of which a check of the spelling
    would find.
    """

    CONTENT = '\n'.join([
        'cpp_library(',
        '    TARGET MyLib',
        '    SOURCES',
        '        PRIVATE',
        '            Gen/${NAME}.cpp',
        '            Gen/$<CONFIG>/Config.cpp',
        '            My\\ File.cpp',
        '            A.cpp;B.cpp',
        '            "C.cpp;D.cpp"',
        '            Kept.cpp',
        '            Deleted.cpp',
        ')',
    ])

    def test_only_the_missing_plain_entry_is_removed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'Kept.cpp').write_text('')
            for name in ('My File.cpp', 'A.cpp', 'B.cpp', 'C.cpp', 'D.cpp'):
                (root / name).write_text('')
            cmake_path = root / 'CMakeLists.txt'
            cmake_path.write_text(self.CONTENT, newline='\n')
            result = sync_cmake_with_filesystem(cmake_path)
        self.assertEqual(result.updated_content,
                         self.CONTENT.replace('            Deleted.cpp\n', ''))


if __name__ == '__main__':
    unittest.main()

"""
Unit tests for the CMake file synchronizer module.
"""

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
    FileMapping,
    TargetChanges,
    run_git_command,
    get_git_status,
    find_ignored_directories,
    get_file_at_revision,
    find_cmake_lists,
    resolve_file_path,
    apply_rename,
    update_cmake_content,
    sync_cmake_file,
    sync_cmake_with_filesystem,
    check_file_exists,
    compute_target_changes,
    remove_tokens_from_content,
    setup_logging,
    SOURCE_EXTENSIONS,
    HEADER_EXTENSIONS,
)


class TestGitStatus(unittest.TestCase):
    """Tests for the GitStatus dataclass."""

    def test_empty_status(self):
        status = GitStatus()
        self.assertEqual(status.renames, {})
        self.assertEqual(status.staged_files, set())
        self.assertEqual(status.modified_files, set())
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


class TestFileMapping(unittest.TestCase):
    """Tests for the FileMapping dataclass."""

    def test_no_changes(self):
        mapping = FileMapping(
            target_name='Test',
            cmake_path=Path('CMakeLists.txt'),
            source_dir=None,
            header_dir=None,
            old_sources=['a.cpp', 'b.cpp'],
            old_headers=['a.hpp'],
            new_sources=['a.cpp', 'b.cpp'],
            new_headers=['a.hpp']
        )
        self.assertFalse(mapping.sources_changed)
        self.assertFalse(mapping.headers_changed)
        self.assertFalse(mapping.has_changes)

    def test_sources_changed(self):
        mapping = FileMapping(
            target_name='Test',
            cmake_path=Path('CMakeLists.txt'),
            source_dir=None,
            header_dir=None,
            old_sources=['old.cpp'],
            old_headers=['a.hpp'],
            new_sources=['new.cpp'],
            new_headers=['a.hpp']
        )
        self.assertTrue(mapping.sources_changed)
        self.assertFalse(mapping.headers_changed)
        self.assertTrue(mapping.has_changes)

    def test_headers_changed(self):
        mapping = FileMapping(
            target_name='Test',
            cmake_path=Path('CMakeLists.txt'),
            source_dir=None,
            header_dir=None,
            old_sources=['a.cpp'],
            old_headers=['old.hpp'],
            new_sources=['a.cpp'],
            new_headers=['new.hpp']
        )
        self.assertFalse(mapping.sources_changed)
        self.assertTrue(mapping.headers_changed)
        self.assertTrue(mapping.has_changes)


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
            self.start(tmpdir, ['gr\u00f6\u00dfe.cpp', 'a -> b.cpp' if os.name != 'nt' else 'a b.cpp'])
            self.git('mv', 'gr\u00f6\u00dfe.cpp', 'ma\u00df.cpp')
            self.git('mv', 'a -> b.cpp' if os.name != 'nt' else 'a b.cpp', 'c d.cpp')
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

    def test_parse_modified_files(self):
        mock_output = " M modified_file.cpp\0"

        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr='')
            status = get_git_status()

        self.assertIn('modified_file.cpp', status.modified_files)

    def test_git_failure(self):
        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=128, stdout='', stderr='not a git repository')
            status = get_git_status()

        self.assertFalse(status.has_renames)


class TestFindIgnoredDirectories(unittest.TestCase):
    """Tests for the find_ignored_directories function."""

    def test_without_git(self):
        with patch('cmake_file_sync.run_git_command', side_effect=GitError('no git')):
            self.assertEqual(find_ignored_directories(Path('/project'), ['.git', 'src']), {'.git'})

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_the_repository_of_the_directory_decides(self):
        """Not that of the directory in which the script was started."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subprocess.run(['git', 'init', '-q', str(root)], check=True, capture_output=True)
            (root / '.gitignore').write_text('/build/\n')
            for name in ('build', 'sub/build', 'sub/src'):
                (root / name).mkdir(parents=True)
            self.assertEqual(find_ignored_directories(root, ['.git', 'build', 'sub']),
                             {'.git', 'build'})
            self.assertEqual(find_ignored_directories(root / 'sub', ['build', 'src']), set())


class TestGetFileAtRevision(unittest.TestCase):
    """Tests for the get_file_at_revision function."""

    def test_file_exists_at_head(self):
        expected_content = 'file contents'

        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=expected_content, stderr='')
            content = get_file_at_revision('src/main.cpp')

        self.assertEqual(content, expected_content)

    def test_file_not_found(self):
        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=128, stdout='', stderr='path not found')
            content = get_file_at_revision('nonexistent.cpp')

        self.assertIsNone(content)

    def test_custom_revision(self):
        with patch('cmake_file_sync.run_git_command') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout='old content', stderr='')
            content = get_file_at_revision('src/main.cpp', revision='HEAD~1')

        mock_run.assert_called_with(['show', 'HEAD~1:src/main.cpp'], cwd=None)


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


class TestCheckFileExists(unittest.TestCase):
    """Tests for the check_file_exists function."""

    def test_file_exists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            (tmppath / 'main.cpp').write_text('')

            self.assertTrue(check_file_exists(tmppath, 'main.cpp'))

    def test_file_not_exists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)

            self.assertFalse(check_file_exists(tmppath, 'nonexistent.cpp'))

    def test_an_entry_spelled_like_a_bracket_names_itself(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            (tmppath / 'main.cpp').write_text('')

            self.assertFalse(check_file_exists(tmppath, '[[main.cpp]]'))

    def test_nested_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            subdir = tmppath / 'src'
            subdir.mkdir()
            (subdir / 'main.cpp').write_text('')

            self.assertTrue(check_file_exists(tmppath, 'src/main.cpp'))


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

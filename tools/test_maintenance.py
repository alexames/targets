"""End-to-end checks for test targets and source-preserving edits."""
import tempfile
import unittest
from pathlib import Path

from cmake_file_sync import GitStatus, sync_cmake_file
from cmake_parser import CppTest
from cmake_regenerate import TargetRegistry, parse_cmake_directory


class MaintenanceTest(unittest.TestCase):
    def test_test_rename_preserves_unknown_block_and_line_endings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "CMakeLists.txt"
            before = (b'cpp_test(\r\n  TARGET Check\r\n  SOURCES "old.cpp"\r\n'
                      b'  FUTURE_OPTION "leave me"\r\n)\r\n')
            path.write_bytes(before)
            registry = TargetRegistry(source_root=root, namespace="App")
            _, targets = parse_cmake_directory(path, root, registry)
            self.assertIsInstance(targets[0], CppTest)
            status = GitStatus(renames={"old.cpp": "new.cpp"})
            sync_cmake_file(path, status, dry_run=True)
            self.assertEqual(path.read_bytes(), before)
            sync_cmake_file(path, status, dry_run=False)
            self.assertEqual(path.read_bytes(), before.replace(b"old.cpp", b"new.cpp"))

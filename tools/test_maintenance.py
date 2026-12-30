"""End-to-end checks for test targets and source-preserving edits."""
import tempfile
import unittest
from pathlib import Path

from cmake_file_sync import GitStatus, sync_cmake_file
from cmake_parser import CppTest
from cmake_regenerate import (
    TargetRegistry,
    analyze_target_dependencies,
    find_cmake_lists,
    parse_cmake_directory,
)


class MaintenanceTest(unittest.TestCase):
    def needs(self, target, registry):
        found = analyze_target_dependencies(target, registry)
        return found.public, found.private, found.unknown

    def target(self, registry, name):
        return next(target for target in registry.targets if target.target == name)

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

    def test_rules_that_make_files(self):
        files = {
            "app/CMakeLists.txt": """
cpp_binary(TARGET App SOURCES main.cpp App::names::Version DEPENDENCIES App::names::Names)
""",
            "app/main.cpp": '#include "deep/color.h"\n#include "version.h"\n',
            "names/CMakeLists.txt": """
genrule(TARGET Enums TOOL make_enum.py FOR_EACH deep/color.txt "${other}"
  OUTPUTS <DIRECTORY>/<STEM>.h <DIRECTORY>/<STEM>.cpp ARGUMENTS <INPUT> <OUTPUTS>)
targets_codegen(TARGET Version TOOL make_version.py
  OUTPUTS "${CMAKE_CURRENT_BINARY_DIR}/version.h" ARGUMENTS version.h)
cpp_library(TARGET Names SOURCES PUBLIC Enums names.h PRIVATE
  gone.cpp
  names.cpp)
""",
            "names/Include/names.h": '#include "deep/color.h"\n',
            "names/names.cpp": '#include "names.h"\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
            registry = TargetRegistry(source_root=root, namespace="App")
            for path in find_cmake_lists(root):
                parse_cmake_directory(path, root, registry)
            registry.register_generated_headers()
            self.assertEqual(registry.rules["Enums"].outputs, ["deep/color.h", "deep/color.cpp"])
            # The program makes version.h itself, and gets color.h from the library.
            self.assertEqual(self.needs(self.target(registry, "App"), registry),
                             (set(), {"App::names::Names"}, set()))
            names = self.target(registry, "Names")
            names.sources.remove("gone.cpp")
            self.assertEqual(self.needs(names, registry), (set(), set(), set()))

            path = root / "names/CMakeLists.txt"
            sync_cmake_file(path, GitStatus(renames={}), dry_run=False)
            self.assertEqual(path.read_text(encoding="utf-8"),
                             files["names/CMakeLists.txt"].replace("  gone.cpp\n", ""))

    def test_rules_that_make_schemas(self):
        files = {
            "color/CMakeLists.txt": """
genrule(TARGET Shape TOOL make_schema.py OUTPUTS shape.fbs notes.txt)
genrule(TARGET Schema TOOL make_schema.py OUTPUTS color.fbs)
flatbuffer_cpp_library(TARGET Color SCHEMAS Shape color.fbs
  gone.fbs
  BINARY_SCHEMA_FLAGS --bfbs-builtins)
""",
            "player/CMakeLists.txt": """
flatbuffer_cpp_library(TARGET Player SCHEMAS player.fbs)
cpp_binary(TARGET App SOURCES main.cpp)
""",
            "player/player.fbs": 'include "color/shape.fbs";\n',
            "player/main.cpp": '#include "color/shape_generated.h"\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
            registry = TargetRegistry(source_root=root, namespace="App")
            for path in find_cmake_lists(root):
                parse_cmake_directory(path, root, registry)
            registry.register_generated_headers()
            self.assertEqual(self.target(registry, "Color").unknown_keywords, [])
            for name, dependencies in (("Player", ({"App::color::Color"}, set(), set())),
                                       ("App", (set(), {"App::color::Color"}, set()))):
                self.assertEqual(self.needs(self.target(registry, name), registry), dependencies)
            path = root / "color/CMakeLists.txt"
            sync_cmake_file(path, GitStatus(renames={}), dry_run=False)
            self.assertEqual(path.read_text(encoding="utf-8"),
                             files["color/CMakeLists.txt"].replace("  gone.fbs\n", ""))

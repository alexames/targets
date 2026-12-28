import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name("stage_files.py")


class StageFiles(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.write("source/data/a.txt", "a")
        self.write("source/data/deep/b.txt", "b")
        self.write("source/one.txt", "1")
        self.entries = [("directory", "source/data", "bin/data"), ("file", "source/one.txt", "bin/one.txt")]

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def command(self, name="lists/main"):
        self.write(f"{name}.txt", "".join(
            f"{kind}\t{(self.root / source).as_posix()}\t{(self.root / dest).as_posix()}\n"
            for kind, source, dest in self.entries))
        paths = [self.root / f"{name}.{suffix}" for suffix in ("txt", "staged", "d")]
        return [sys.executable, "-I", "-S", "-B", SCRIPT, *paths]

    def stage(self, code=0, name="lists/main"):
        result = subprocess.run(
            self.command(name), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr

    def copies(self):
        return {path.relative_to(self.root / "bin").as_posix(): path.read_text(encoding="utf-8")
                for path in (self.root / "bin").rglob("*") if path.is_file()}

    def test_copies_and_updates(self):
        self.stage()
        self.assertEqual(self.copies(), {"data/a.txt": "a", "data/deep/b.txt": "b", "one.txt": "1"})
        self.write("source/data/a.txt", "changed")
        self.write("source/data/é ü.txt", "é")
        (self.root / "source/data/deep/b.txt").unlink()
        self.stage()
        self.assertEqual(self.copies(), {"data/a.txt": "changed", "data/é ü.txt": "é", "one.txt": "1"})

    def test_restores_a_changed_or_missing_copy(self):
        self.stage()
        self.write("bin/one.txt", "a test wrote this")
        (self.root / "bin/data/a.txt").unlink()
        self.stage()
        self.assertEqual(self.copies(), {"data/a.txt": "a", "data/deep/b.txt": "b", "one.txt": "1"})

    def test_edit_that_keeps_size_and_time(self):
        source = self.root / "source/one.txt"
        self.stage()
        before = source.stat()
        source.write_text("2", encoding="utf-8")
        os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns + 1000))
        self.stage()
        self.assertEqual(self.copies()["one.txt"], "2")

    def test_removes_what_is_no_longer_listed(self):
        self.stage()
        self.write("bin/data/made_by_a_test.txt", "x")
        self.write("bin/data/deep/b.txt", "changed since")
        self.entries = self.entries[1:]
        self.stage()
        self.assertEqual(self.copies(), {
            "data/made_by_a_test.txt": "x", "data/deep/b.txt": "changed since", "one.txt": "1"})

    def test_keeps_what_another_target_lists(self):
        self.stage(name="lists/other")
        self.stage()
        self.entries = []
        self.stage()
        self.assertEqual(self.copies(), {"data/a.txt": "a", "data/deep/b.txt": "b", "one.txt": "1"})
        (self.root / "source/data/a.txt").unlink()
        self.stage(name="lists/other")
        self.assertEqual(self.copies(), {})

    def test_targets_that_share_a_folder_run_together(self):
        for index in range(60):
            self.write(f"source/data/{index}.txt", str(index))
        commands = [self.command(f"lists/{index}") for index in range(8)]
        running = [subprocess.Popen(command, stderr=subprocess.PIPE) for command in commands]
        errors = [process.communicate()[1].decode() for process in running]
        self.assertEqual([errors, [process.returncode for process in running]], [[""] * 8, [0] * 8])
        self.assertEqual(len(self.copies()), 63)

    def test_programs_with_the_same_library_run_together(self):
        command = [sys.executable, "-I", "-S", "-B", SCRIPT, "--into", self.root / "bin",
                   self.root / "lib/a.dll"]
        for text in ("1" * 3_000_000, "2" * 3_000_000):
            self.write("lib/a.dll", text)
            running = [subprocess.Popen(command, stderr=subprocess.PIPE) for _ in range(8)]
            errors = [process.communicate()[1].decode() for process in running]
            self.assertEqual([errors, [process.returncode for process in running]], [[""] * 8, [0] * 8])
            self.assertEqual(self.copies(), {"a.dll": text})

    def test_leaves_an_equal_file_of_another_target(self):
        other = self.write("bin/one.txt", "1")
        before = other.stat().st_mtime_ns
        self.stage()
        self.assertEqual(other.stat().st_mtime_ns, before)

    def test_read_only_source(self):
        source = self.root / "source/one.txt"
        source.chmod(stat.S_IREAD)
        self.stage()
        source.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.write("source/one.txt", "2")
        source.chmod(stat.S_IREAD)
        self.stage()
        self.assertEqual(self.copies()["one.txt"], "2")
        source.chmod(stat.S_IWRITE | stat.S_IREAD)

    def test_missing_source(self):
        self.entries.append(("file", "source/missing.txt", "bin/missing.txt"))
        self.assertRegex(self.stage(1), "Cannot stage .*source/missing.txt: No such file")

    def test_depfile(self):
        self.write("source/data/with space #1.txt", "s")
        self.stage()
        lines = (self.root / "lists/main.d").read_text(encoding="utf-8").splitlines()
        names = {line.strip(" \\").replace(self.root.as_posix() + "/", "") for line in lines[1:]}
        self.assertEqual(names, {
            "source/data", "source/data/deep", "source/data/a.txt", "source/data/deep/b.txt",
            "source/data/with\\ space\\ \\#1.txt", "source/one.txt",
            "bin/data/a.txt", "bin/data/deep/b.txt", "bin/data/with\\ space\\ \\#1.txt", "bin/one.txt"})


if __name__ == "__main__":
    unittest.main()

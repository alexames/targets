import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import stage_files

SCRIPT = pathlib.Path(stage_files.__file__)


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

    def command(self, name="lists/main", folder="bin"):
        lines = [(self.root / folder).as_posix()] + [
            f"{kind}\t{(self.root / source).as_posix()}\t{(self.root / dest).as_posix()}"
            for kind, source, dest in self.entries]
        self.write(f"{name}.txt", "\n".join(lines) + "\n")
        paths = [self.root / f"{name}.{suffix}" for suffix in ("txt", "staged", "d")]
        return [sys.executable, "-I", "-S", "-B", SCRIPT, *paths]

    def run_script(self, command, code=0):
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr.replace(self.root.as_posix() + "/", "")

    def stage(self, code=0, **options):
        return self.run_script(self.command(**options), code)

    def forget(self, *names):
        self.run_script([sys.executable, "-I", "-S", "-B", SCRIPT, "--forget",
                         *(self.root / f"lists/{name}.txt" for name in names)])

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

    def test_another_file_of_the_same_name_size_and_time(self):
        for theme in ("dark", "lite"):
            path = self.write(f"source/{theme}/colors.txt", theme)
            os.utime(path, ns=(10**18, 10**18))
            self.entries = [("file", f"source/{theme}/colors.txt", "bin/colors.txt")]
            self.stage()
            self.assertEqual(self.copies(), {"colors.txt": theme})

    def test_files_that_swap_their_places(self):
        paths = [self.write(f"source/data/{name}.txt", name) for name in "xy"]
        for path in paths:  # As in an archive that has one time for all of its files
            os.utime(path, ns=(10**18, 10**18))
        self.stage()
        for old, new in (("x", "z"), ("y", "x"), ("z", "y")):
            (self.root / f"source/data/{old}.txt").rename(self.root / f"source/data/{new}.txt")
        self.stage()
        self.assertEqual((self.copies()["data/x.txt"], self.copies()["data/y.txt"]), ("y", "x"))

    def test_configurations_that_share_a_folder(self):
        def build(name, content, folder="bin"):
            path = self.write(f"source/{name}/one.txt", content)
            os.utime(path, ns=(10**18, 10**18))
            self.entries = [("file", f"source/{name}/one.txt", f"{folder}/one.txt")]
            self.stage(name=f"_targets/resources-{name}/main", folder=folder)
            return (self.root / f"_targets/resources-{name}/main.staged").exists()

        self.assertTrue(build("Debug", "d"))  # There is no other list so far.
        self.assertFalse(build("Release", "r"))
        for name, content in (("Debug", "d"), ("Release", "r"), ("Debug", "d")):
            self.assertFalse(build(name, content))  # so that the next build looks again
            self.assertEqual(self.copies(), {"one.txt": content})
        self.assertTrue(build("Release", "r", "bin/Release"))
        self.assertTrue(build("Debug", "d"))

    def test_builds_that_share_a_folder(self):
        for name, content in (("one", "1"), ("two", "2"), ("one", "1")):
            self.write(f"source/{name}/x.txt", content)
            self.entries = [("file", f"source/{name}/x.txt", "bin/x.txt")]
            self.stage(name=f"{name}/_targets/resources/main")
            self.assertEqual(self.copies(), {"x.txt": content})
            self.assertFalse((self.root / f"{name}/_targets/resources/main.staged").exists())

    def test_removes_what_is_no_longer_listed(self):
        self.stage()
        self.write("bin/data/made_by_a_test.txt", "x")
        self.write("bin/data/deep/b.txt", "changed since")
        self.entries = self.entries[1:]
        self.stage()
        self.assertEqual(self.copies(), {
            "data/made_by_a_test.txt": "x", "data/deep/b.txt": "changed since", "one.txt": "1"})

    def test_removes_copies_with_new_times(self):
        # Some tools that copy or restore a build directory change them.
        self.stage()
        for path in (self.root / "bin").rglob("*.txt"):
            os.utime(path)
        self.write("bin/one.txt", "a test wrote this")
        self.entries = self.entries[:1]
        (self.root / "source/data/a.txt").unlink()
        self.stage()
        self.assertEqual(self.copies(), {"data/deep/b.txt": "b", "one.txt": "a test wrote this"})

    def test_keeps_what_another_target_lists(self):
        self.stage(name="lists/other")
        self.stage()
        self.entries = []
        self.stage()
        self.assertEqual(self.copies(), {"data/a.txt": "a", "data/deep/b.txt": "b", "one.txt": "1"})
        (self.root / "source/data/a.txt").unlink()
        self.stage(name="lists/other")
        self.assertEqual(self.copies(), {})

    def test_a_source_in_the_place_of_its_copy(self):
        self.entries = [("directory", "bin/data", "bin/data"), ("file", "bin/one.txt", "bin/one.txt")]
        self.write("bin/data/a.txt", "a")
        self.write("bin/one.txt", "1")
        for _ in range(2):
            self.stage()
            self.assertEqual(self.copies(), {"data/a.txt": "a", "one.txt": "1"})
            self.entries = []

    def test_a_copy_that_becomes_a_source(self):
        self.stage()
        before = self.copies()
        self.entries = [("directory", "bin/data", "other/data"), ("file", "bin/one.txt", "other/one.txt")]
        self.stage(folder="other")
        self.assertEqual(self.copies(), before)
        # Or one of another target
        self.stage(name="lists/other", folder="other")
        self.entries = [("directory", "source/data", "bin/data"), ("file", "source/one.txt", "bin/one.txt")]
        self.stage()
        self.entries = []
        self.stage()
        self.assertEqual(self.copies(), before)
        self.write("source/new.txt", "2")
        self.entries = [("file", "source/new.txt", "bin/one.txt")]
        self.assertIn("bin/one.txt and source/new.txt both go to bin/one.txt", self.stage(1))
        self.assertEqual(self.copies(), before)

    def test_a_folder_that_holds_the_build(self):
        self.entries = [("directory", ".", "build/bin/project"), ("file", "source/one.txt", "build/bin/one.txt")]
        for _ in range(3):
            self.stage(name="build/_targets/lists/main", folder="build/bin")
            copies = {path.relative_to(self.root / "build/bin").as_posix()
                      for path in (self.root / "build/bin").rglob("*") if path.is_file()}
            self.assertEqual(copies, {"one.txt", "project/source/one.txt", "project/source/data/a.txt",
                                      "project/source/data/deep/b.txt"})

    def test_a_folder_that_holds_the_copies(self):
        self.entries = [("directory", "source", "source/bin/source")]
        for _ in range(3):
            self.stage(folder="source/bin")
        names = [path.relative_to(self.root / "source/bin").as_posix()
                 for path in sorted((self.root / "source/bin").rglob("*.txt"))]
        self.assertEqual(names, ["source/data/a.txt", "source/data/deep/b.txt", "source/one.txt"])

    def test_leaves_files_outside_of_the_build(self):
        self.entries = [("file", "source/one.txt", "apart/one.txt")]
        self.stage(name="build/_targets/lists/main", folder="apart")
        self.entries = []
        self.stage(name="build/_targets/lists/main", folder="apart")
        self.assertTrue((self.root / "apart/one.txt").exists())

    def test_removes_after_a_clean(self):
        self.stage()
        (self.root / "lists/main.staged").unlink()
        (self.root / "lists/main.d").unlink()
        self.entries = self.entries[1:]
        self.stage()
        self.assertEqual(self.copies(), {"one.txt": "1"})
        self.assertFalse((self.root / "bin/data").exists())

    def test_a_file_becomes_a_folder_and_back(self):
        self.entries = self.entries[:1]
        self.stage()
        for _ in range(2):
            (self.root / "source/data/a.txt").unlink()
            self.write("source/data/a.txt/c.txt", "c")
            self.write("bin/data/deep/b.txt", "a test wrote this")
            self.stage()
            self.assertEqual(self.copies(), {"data/a.txt/c.txt": "c", "data/deep/b.txt": "b"})
            (self.root / "source/data/a.txt/c.txt").unlink()
            (self.root / "source/data/a.txt").rmdir()
            self.write("source/data/a.txt", "a")
            self.stage()
            self.assertEqual(self.copies(), {"data/a.txt": "a", "data/deep/b.txt": "b"})
            self.write("bin/data/a.txt", "a test wrote this")
        (self.root / "source/data/a.txt").unlink()
        (self.root / "bin/data/a.txt").unlink()
        self.stage()
        self.write("bin/data/a.txt/of_a_test.txt", "")
        self.write("source/data/a.txt", "a")
        self.assertIn("data/a.txt goes to bin/data/a.txt, but that is a folder. Delete it", self.stage(1))

    def test_a_file_outside_of_the_build_becomes_a_folder(self):
        command = self.command(name="build/_targets/lists/main")
        self.run_script(command)
        (self.root / "source/data/a.txt").unlink()
        self.write("source/data/a.txt/deep/c.txt", "c")
        self.assertIn("a.txt/deep/c.txt goes to bin/data/a.txt/deep/c.txt, but bin/data/a.txt is a file. Delete it",
                      self.run_script(command, 1))
        (self.root / "bin/data/a.txt").unlink()
        self.run_script(command)
        self.assertEqual(self.copies(), {"data/a.txt/deep/c.txt": "c", "data/deep/b.txt": "b", "one.txt": "1"})

    def test_a_file_of_two_targets_becomes_a_folder(self):
        names = ("lists/main", "lists/other")
        for name in names:
            self.stage(name=name)
        (self.root / "source/data/a.txt").unlink()
        self.write("source/data/a.txt/c.txt", "c")
        for name in names * 2:
            self.stage(name=name)
            self.assertEqual(self.copies(), {"data/a.txt/c.txt": "c", "data/deep/b.txt": "b", "one.txt": "1"})
        (self.root / "source/data/a.txt/c.txt").unlink()
        (self.root / "source/data/a.txt").rmdir()
        for name in names:
            self.stage(name=name)
        self.assertEqual(self.copies(), {"data/deep/b.txt": "b", "one.txt": "1"})

    def test_what_an_expression_names(self):
        def stage(*names):
            source = ";".join(names and [(self.root / "source" / name).as_posix() for name in names])
            self.write("lists/main.txt", f"{(self.root / 'bin').as_posix()}\nany\t{source}\t{(self.root / 'bin/x').as_posix()}\n")
            self.run_script([sys.executable, "-I", "-S", "-B", SCRIPT,
                             *(self.root / f"lists/main.{suffix}" for suffix in ("txt", "staged", "d"))])
            return self.copies() if (self.root / "bin").exists() else {}
        self.assertEqual(stage(), {})
        self.assertEqual(stage("data", "one.txt"), {"x/data/a.txt": "a", "x/data/deep/b.txt": "b", "x/one.txt": "1"})
        self.assertEqual(stage("data/deep/b.txt"), {"x/b.txt": "b"})
        self.assertEqual(stage(), {})

    def test_removes_the_copies_of_a_run_that_failed(self):
        self.stage()
        self.write("source/new.txt", "n")
        self.write("bin/blocked/theirs.txt", "t")
        entries = self.entries
        self.entries = [("file", "source/new.txt", "bin/new.txt"), ("file", "source/one.txt", "bin/blocked")]
        self.assertIn("goes to bin/blocked, but that is a folder. Delete it", self.stage(1))
        self.entries = entries
        self.stage()
        self.assertEqual(self.copies(), {
            "data/a.txt": "a", "data/deep/b.txt": "b", "one.txt": "1", "blocked/theirs.txt": "t"})

    def test_an_interrupted_copy_leaves_nothing_beside_the_program(self):
        self.write("lists/main.txt", "")
        with mock.patch.object(stage_files.os, "replace", side_effect=KeyboardInterrupt), \
                mock.patch.object(stage_files.os, "remove"):
            self.assertRaises(KeyboardInterrupt, stage_files.replace, str(self.root / "source/one.txt"),
                              str(self.root / "bin/one.txt"), str(self.root / "lists"))
        self.assertEqual(self.copies(), {})

    def test_a_name_that_changes_its_case(self):
        self.stage()
        (self.root / "source/data/a.txt").rename(self.root / "source/data/A.txt")
        self.stage()
        self.assertEqual(self.copies(), {"data/A.txt": "a", "data/deep/b.txt": "b", "one.txt": "1"})

    def test_paths_of_any_length(self):
        """Windows takes no more than 260 characters, unless the system and the program allow it."""
        def full(name):
            return pathlib.Path(stage_files.full(str(self.root / name), 0))

        self.stage()
        deep = "/".join(["d" * 40] * 7)
        source = full(f"source/data/{deep}/c.txt")
        source.parent.mkdir(parents=True)
        for folder in ("source", "bin"):
            self.addCleanup(shutil.rmtree, full(folder))
        source.write_text("c")
        before = list(self.entries)
        self.entries += [("directory", f"source/data/{deep}", "bin/more"),
                         ("file", f"source/data/{deep}/c.txt", f"bin/{deep}/d.txt"),
                         ("any", f"source/data/{deep}", "bin/any")]
        copies = [full(name) for name in (f"bin/data/{deep}/c.txt", "bin/more/c.txt", f"bin/{deep}/d.txt",
                                          f"bin/any/{'d' * 40}/c.txt")]
        for text in ("c", "changed"):
            source.write_text(text)
            self.stage()
            self.assertEqual([copy.read_text() for copy in copies], [text] * 4)
        for suffix in ("d", "record"):
            self.assertNotIn("?", (self.root / f"lists/main.{suffix}").read_text())
        times = [copy.stat().st_ctime_ns for copy in copies]
        self.stage()
        self.assertEqual([copy.stat().st_ctime_ns for copy in copies], times)
        self.run_script([sys.executable, "-I", "-S", "-B", SCRIPT, "--into", self.root / f"bin/{deep}/into",
                         self.root / f"source/data/{deep}/c.txt"])
        self.assertEqual(full(f"bin/{deep}/into/c.txt").read_text(), "changed")
        shutil.rmtree(full(f"bin/{deep}/into"))
        source.unlink()
        self.assertRegex(self.stage(1), f"^Cannot stage source/data/{deep}/c.txt: ")
        self.entries = before
        self.stage()
        self.assertEqual([full(name).exists() for name in (f"bin/data/{deep}/c.txt", f"bin/{'d' * 40}", "bin/more")],
                         [False] * 3)

    def test_two_files_for_one_place(self):
        self.write("source/other/a.txt", "a")
        self.entries.append(("file", "source/other/a.txt", "bin/data/a.txt"))
        self.stage()
        self.write("source/other/a.txt", "b")
        error = "source/data/a.txt and source/other/a.txt both go to bin/data/a.txt"
        self.assertIn(error, self.stage(1))
        # And with two targets
        self.entries.pop()
        self.stage()
        self.entries = [("file", "source/other/a.txt", "bin/data/a.txt")]
        self.assertIn(error, self.stage(1, name="lists/other"))
        self.write("source/other/a.txt", "a")
        self.stage(name="lists/other")
        self.write("source/other/a.txt", "b")
        self.assertIn(error, self.stage(1, name="lists/other"))

    def test_a_folder_that_is_gone(self):
        self.stage()
        (self.root / "source/data").rename(self.root / "source/renamed")
        self.assertIn("Cannot stage source/data:", self.stage(1))
        self.assertEqual(len(self.copies()), 3)

    def test_a_link_to_a_folder(self):
        self.write("elsewhere/c.txt", "c")
        link = self.root / "source/data/deep/link"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", link, self.root / "elsewhere"],
                           check=True, stdout=subprocess.DEVNULL)
        else:
            link.symlink_to(self.root / "elsewhere")
        self.assertIn("source/data/deep/link is a link to a folder", self.stage(1))

    def test_a_damaged_record(self):
        self.stage()
        before = self.copies()
        record = self.root / "lists/main.record"
        record.write_text(record.read_text(encoding="utf-8")[:-20] + "\nx\n", encoding="utf-8")
        self.stage()
        self.assertEqual(self.copies(), before)
        self.entries = []
        self.stage()
        self.assertEqual(self.copies(), {})

    @unittest.skipIf(sys.platform in ("win32", "darwin"), "Names are text there")
    def test_a_name_of_any_bytes(self):
        name = os.fsencode(self.root / "source/data") + b"/\xff.txt"
        with open(name, "w", encoding="utf-8") as file:
            file.write("x")
        for _ in range(2):
            self.stage()
        self.assertTrue(os.path.exists(os.fsencode(self.root / "bin/data") + b"/\xff.txt"))
        self.assertIn(b"/\xff.txt", (self.root / "lists/main.d").read_bytes())
        os.remove(name)
        self.stage()
        self.assertEqual(len(self.copies()), 3)

    def test_forget_a_list(self):
        self.stage()
        self.entries = self.entries[1:]
        self.stage(name="lists/other")
        self.write("bin/data/deep/b.txt", "changed since")
        self.forget("main")
        self.assertEqual(self.copies(), {"data/deep/b.txt": "changed since", "one.txt": "1"})
        self.assertEqual([path.name for path in sorted((self.root / "lists").iterdir())],
                         ["other.d", "other.record", "other.staged", "other.txt"])

    def test_each_list_has_one_stamp(self):
        # With Make, a list that changes gets another one.
        others = ["main-tool.staged", "main_2-0123abcd.staged"]
        for name in (*others, "main.staged", "main-0123abcd.staged"):
            self.write(f"lists/{name}", "")
        command = self.command()
        command[-2] = self.root / "lists/main-89abcdef.staged"
        self.run_script(command)
        self.assertEqual({path.name for path in (self.root / "lists").glob("*.staged")},
                         {*others, "main-89abcdef.staged"})
        self.forget("main")
        self.assertEqual({path.name for path in (self.root / "lists").iterdir()}, set(others))

    def test_forget_several_lists(self):
        self.stage()
        self.stage(name="lists/other")
        self.forget("main", "other")
        self.assertEqual(self.copies(), {})
        self.assertTrue((self.root / "bin").exists())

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

    def test_beside_the_target(self):
        self.stage()
        self.write("lib/a.dll", "a")
        command = [sys.executable, "-I", "-S", "-B", SCRIPT, "--beside", self.root / "lists/main.txt",
                   "./plugins", self.root / "lib/a.dll"]
        subprocess.run(command, check=True)
        self.assertEqual(self.copies()["plugins/a.dll"], "a")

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

    def test_depfile_without_files(self):
        self.entries = []
        self.stage()
        text = (self.root / "lists/main.d").read_text(encoding="utf-8")
        self.assertRegex(text, r"main\.staged: \\\n  \S.*/stage_files\.py \n$")  # CMake 3.26 drops an empty list.

    def test_depfile_names_the_folder_of_a_file(self):
        # Something older can take its place, which the time of the file does not tell. The build gives
        # each file that it makes a new time, and changes its folders whenever it runs.
        self.write("build/made.txt", "2")
        self.entries = [("file", "source/one.txt", "build/bin/one.txt"), ("file", "build/made.txt", "build/bin/made.txt")]
        self.stage(name="build/_targets/lists/main", folder="build/bin")
        lines = (self.root / "build/_targets/lists/main.d").read_text(encoding="utf-8").splitlines()
        self.assertEqual({line.strip(" \\").replace(self.root.as_posix() + "/", "") for line in lines[1:]}, {
            "source", "source/one.txt", "build/made.txt", "build/bin/one.txt", "build/bin/made.txt"})


if __name__ == "__main__":
    unittest.main()

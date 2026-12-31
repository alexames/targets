import errno
import io
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import run_generator

SCRIPT = pathlib.Path(run_generator.__file__)
COPY = "import sys; open(sys.argv[2], 'w').write(open(sys.argv[1]).read())"
# For tests that name drives. One of them could be on a network.
without_disk = mock.patch.multiple("os.path", exists=lambda path: False, isdir=lambda path: False)


class Base(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(os.path.realpath(temporary.name)) / "a checkout"
        self.source = self.root / "src tree"
        self.binary = self.root / "build é"
        self.here = self.binary / "sub"
        self.here.mkdir(parents=True)
        self.source.mkdir()

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path.as_posix()

    def parameters(self, code, *fields, tool=sys.executable, arguments=(), name="step.txt"):
        lines = ["rule=genrule: 'Test'", f"base={self.here.as_posix()}", f"source={self.source.as_posix()}",
                 f"binary={self.binary.as_posix()}", f"directory={self.here.as_posix()}",
                 f"tool={pathlib.Path(tool).as_posix()}"]
        lines += [f"arg={argument}" for argument in (["-c", code.replace("\n", "\x1e")] if code else [])]
        lines += [f"arg={argument}" for argument in arguments]
        path = self.here / name
        text = "\n".join([*lines, *fields, ""])
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            self.write(path, text)
        return path

    def generate(self, code, *fields, status=0, env=None, interrupted=False, **kwargs):
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", SCRIPT, self.parameters(code, *fields, **kwargs)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        printed = result.stdout.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(result.returncode, status, printed)
        if not interrupted:
            self.assertEqual([path for path in (self.binary / "_targets").glob("run/*") if path.is_dir()], [])
        return printed

    def made(self):
        return {path.relative_to(self.here).as_posix(): path.read_text(encoding="utf-8")
                for path in self.here.rglob("*") if path.is_file() and not path.name.startswith("step.")}


class Apart(Base):

    def test_sees_the_declared_inputs_and_nothing_else(self):
        used = self.write(self.source / "deep/used.txt", "used")
        self.write(self.source / "deep/unused.txt", "unused")
        self.write(self.source / "pack/é.txt", "in a folder")
        os.environ["NOT_DECLARED"] = "1"
        self.addCleanup(os.environ.pop, "NOT_DECLARED")
        self.generate(
            "import os, sys\n"
            "found = [os.path.join(p, f).replace(os.sep, '/') for p, _, fs in os.walk('../..') for f in fs]\n"
            "print(sorted(found), sys.argv[1:], os.getenv('NOT_DECLARED'), os.getenv('DECLARED'),"
            " file=open('out.txt', 'w'))",
            f"input={used}", f"tree={(self.source / 'pack').as_posix()}", "output=out.txt",
            f"env=DECLARED={used}",
            arguments=[used, f"-I{self.source.as_posix()}/deep", f"--out={self.here.as_posix()}/out.txt",
                       self.source.as_posix(), f"{self.source.as_posix()}-other/x"])
        self.assertEqual(self.made(), {"out.txt": repr([
            "../../src/deep/used.txt", "../../src/pack/é.txt"]) + " " + repr([
                "../../src/deep/used.txt", "-I../../src/deep", "--out=out.txt", "../../src",
                f"{self.source.as_posix()}-other/x"]) + " None ../../src/deep/used.txt\n"})

    def test_undeclared_and_missing_outputs(self):
        printed = self.generate("open('extra.txt', 'w'); open('out.txt', 'w')", "output=out.txt", status=1)
        self.assertIn("genrule: 'Test': error: the tool wrote files that the rule does not declare: "
                      "extra.txt\n", printed)
        printed = self.generate("open('../up.txt', 'w'); open('../../src/a.txt', 'w'); open('out.txt', 'w')",
                                "output=out.txt", status=1)
        self.assertIn(f"{self.binary.as_posix()}/up.txt, {self.source.as_posix()}/a.txt\n", printed)
        printed = self.generate("pass", "output=out.txt", status=1)
        self.assertIn(f"the tool did not make {self.here.as_posix()}/out.txt", printed)
        self.assertEqual(self.made(), {})

    def test_failure_names_the_real_files(self):
        path = self.write(self.source / "a.txt", "")
        self.write(self.here / "out.txt", "old")
        printed = self.generate(
            "import os, sys; print(sys.argv[1] + ':3: error: no'); print(os.path.abspath(sys.argv[1]));"
            "print(os.path.join(os.getcwd(), sys.argv[1])); open('out.txt', 'w'); sys.exit(7)", f"input={path}", "output=out.txt", arguments=[path], status=1)
        lines = printed.splitlines()
        self.assertEqual(lines[0], f"{path}:3: error: no")
        self.assertEqual([pathlib.Path(line) for line in lines[1:3]], [pathlib.Path(path)] * 2)
        self.assertIn("failed with exit status 7", lines[3])
        self.assertIn("a.txt", printed.split("failed with exit status 7")[1])
        self.assertEqual(self.made(), {"out.txt": "old"})

    def test_failure_of_a_tool_that_needs_the_shell(self):
        for status, hinted in ((run_generator.NOT_FOUND[-1], True), (3, False)):
            for fields in ([], ["search=1"], ["local=1"]):
                printed = self.generate(f"import os; os._exit({status})", "output=a", *fields, status=1)
                self.assertEqual("of this shell either" in printed, hinted and not fields, printed)
        self.assertIn("of this shell either", self.generate(
            "print('dyld[7]: Library not loaded: @rpath/a.dylib'); raise SystemExit(1)", "output=a", status=1))

    def test_libraries_of_the_shell(self):
        name = run_generator.LIBRARY_PATHS[0]
        environment = {**os.environ, name: os.pathsep.join(["/some/where", os.environ.get(name, "")])}
        for fields in ([], ["search=1"]):
            self.generate(f"import os; print(os.environ.get('{name}'), file=open('out.txt', 'w', encoding='utf-8'))",
                          "output=out.txt", *fields, env=environment)
            self.assertEqual("/some/where" in self.made()["out.txt"], bool(fields))

    @unittest.skipIf(os.name == "nt", "Windows derives them from the name")
    def test_permissions(self):
        for mode in (0o644, 0o755, 0o640):
            self.generate(f"import os; open('out.txt', 'w'); os.chmod('out.txt', {mode})", "output=out.txt")
            self.assertEqual(stat.S_IMODE((self.here / "out.txt").stat().st_mode), mode)

    def test_leaves_no_part_of_a_result(self):
        path = self.parameters("open('out.txt', 'w'); open('all/a', 'w')", "output=out.txt", "folder=all")
        with mock.patch.object(run_generator, "move", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, run_generator.main, path)
        self.assertEqual(self.made(), {})

    def test_the_first_result_comes_last(self):
        # Make looks at no other.
        path = self.parameters("[open(name, 'w') for name in 'abc']", "output=a", "output=b", "output=c")
        with mock.patch.object(run_generator, "copy", wraps=run_generator.copy) as copied:
            self.assertEqual(run_generator.main(path), 0)
        self.assertEqual([call[0][1][-1] for call in copied.call_args_list], ["c", "b", "a"])

    def test_a_process_that_the_tool_leaves_behind(self):
        flag = pathlib.Path(self.write(self.root / "flag", ""))
        wait = f"import os, time\nfor _ in range(600): os.path.exists({flag.as_posix()!r}) and time.sleep(0.05)"
        code = ("import subprocess, sys; open('out.txt', 'w').write(sys.argv[1])\n"
                f"subprocess.Popen([sys.executable, '-c', {wait!r}])")
        begin = time.monotonic()
        for text in "123":
            self.generate(code, "output=out.txt", arguments=[text], interrupted=True)
            self.assertEqual(self.made()["out.txt"], text)
        self.assertLess(time.monotonic() - begin, 25)
        flag.unlink()
        run_generator.remove(self.binary / "_targets")

    def test_equal_result_keeps_its_time(self):
        path = pathlib.Path(self.write(self.source / "a.txt", "1"))
        fields = [f"input={path.as_posix()}", "output=out.txt"]
        code = "open('out.txt', 'w').write('same')"
        self.generate(code, *fields)
        os.utime(self.here / "out.txt", ns=(10**18, 10**18))
        path.write_text("22")
        self.generate(code, *fields)
        self.assertEqual((self.here / "out.txt").stat().st_mtime_ns, 10**18)
        path.write_text("333")
        self.generate(code, *fields, "touch=1")
        self.assertGreaterEqual((self.here / "out.txt").stat().st_mtime_ns, path.stat().st_mtime_ns)

    def test_runs_once_for_the_same_state(self):
        path = pathlib.Path(self.write(self.source / "a.txt", "1"))
        log = self.root / "log.txt"
        code = f"open({log.as_posix()!r}, 'a').write('x'); open('out.txt', 'w'); open('more/b.txt', 'w')"
        def runs(*more):
            self.generate(code, f"input={path.as_posix()}", "output=out.txt", "folder=more", "stamp=stamp", *more)
            return len(log.read_text())
        self.assertEqual([runs(), runs()], [1, 1])
        os.utime(self.here / "stamp", ns=(10**18, 10**18))  # NMake does this after each run.
        self.assertEqual(runs(), 1)
        path.write_text("22")
        self.assertEqual([runs(), runs()], [2, 2])
        (self.here / "out.txt").unlink()
        self.assertEqual([runs(), runs()], [3, 3])
        (self.here / "more/b.txt").unlink()
        self.assertEqual([runs(), runs()], [4, 4])
        self.assertEqual([runs("env=A=1"), runs("env=A=1")], [5, 5])
        (self.here / "stamp").unlink()
        self.assertEqual([runs("env=A=1"), runs("env=A=1")], [6, 6])

    def test_a_configuration_without_results(self):
        for fields in (["output="], ["folder="], ["output=", "touch=1", "local=1"]):
            with self.subTest(fields=fields):
                self.generate("raise SystemExit(1)", "stamp=stamp", *fields)
                self.assertEqual(self.made(), {"stamp": ""})
                changed = (self.here / "stamp").stat().st_mtime_ns
                self.generate("raise SystemExit(1)", "stamp=stamp", *fields)
                self.assertEqual((self.here / "stamp").stat().st_mtime_ns, changed)
                (self.here / "stamp").unlink()
                self.generate("raise SystemExit(1)", "stamp=stamp", *fields)
                self.assertEqual(self.made(), {"stamp": ""})
                (self.here / "stamp").unlink()

    def test_a_rule_that_comes_back(self):
        # CMake gives its parameters a new time, because another rule can have made its files since.
        log = self.root / "log.txt"
        code = (f"open({log.as_posix()!r}, 'a').write('x')\n"
                "[open(name, 'w').write('ours') for name in ('one.txt', 'more/two.txt', 'more/three.txt')]")
        fields = ["output=one.txt", "output=more/two.txt", "folder=more", "stamp=stamp"]
        for touch in ([], ["touch=1"]):
            with self.subTest(touch=touch):
                for expected, change in (("x", None), ("x", None), ("xx", "more/three.txt"), ("xxx", "one.txt")):
                    if change:
                        self.write(self.here / change, "of another rule")
                    parameters = self.parameters(code, *fields, *touch)
                    time.sleep(0.02)
                    os.utime(parameters)
                    changed = parameters.stat().st_mtime_ns
                    self.generate(code, *fields, *touch)
                    self.assertEqual(log.read_text(), expected)
                    self.assertEqual({name: text for name, text in self.made().items() if name != "stamp"},
                                     dict.fromkeys(("one.txt", "more/two.txt", "more/three.txt"), "ours"))
                    times = [(self.here / name).stat().st_mtime_ns for name in ("one.txt", "more/two.txt", "stamp")]
                    if touch:  # Make and Visual Studio start this again until the results are newer.
                        self.assertGreaterEqual(min(times), changed)
                        self.assertEqual(times[0], min(times))  # Make would touch one that is older.
                    self.generate(code, *fields, *touch)
                    self.assertEqual(log.read_text(), expected)
                    self.assertEqual(times, [(self.here / name).stat().st_mtime_ns
                                             for name in ("one.txt", "more/two.txt", "stamp")])
                log.unlink()
                for path in (self.here, self.binary / "_targets"):
                    run_generator.remove(path)
                self.here.mkdir()

    def test_runs_again_after_an_edit_during_the_run(self):
        path = self.write(self.source / "a.txt", "1")
        # Backwards, so that it stays the path of the original.
        code = f"import shutil, sys; shutil.copy(sys.argv[1], 'out.txt'); open({path[::-1]!r}[::-1], 'a').write('2')"
        for expected in ("1", "12", "122"):
            self.generate(code, f"input={path}", "output=out.txt", arguments=[path])
            self.assertEqual(self.made(), {"out.txt": expected})

    def test_folder(self):
        names = self.write(self.source / "names.txt", "a b/c")
        code = ("import os, sys\n"
                "for name in open(sys.argv[1]).read().split():\n"
                "  os.makedirs(os.path.dirname('all/' + name), exist_ok=True)\n"
                "  open('all/' + name, 'w').write(name)")
        fields = [f"input={names}", "folder=all", "stamp=stamp"]
        self.generate(code, *fields, arguments=[names])
        made = self.made()
        self.assertEqual({name: made[name] for name in made if name != "stamp"}, {"all/a": "a", "all/b/c": "b/c"})
        os.utime(self.here / "stamp", ns=(10**18, 10**18))
        self.write(self.source / "names.txt", "a  b/c")
        self.generate(code, *fields, arguments=[names])
        self.assertEqual((self.here / "stamp").stat().st_mtime_ns, 10**18)
        self.write(self.source / "names.txt", "a d")
        self.generate(code, *fields, arguments=[names])
        self.assertNotEqual((self.here / "stamp").stat().st_mtime_ns, 10**18)
        self.assertEqual(sorted(self.made()), ["all/a", "all/d", "stamp"])
        self.assertFalse((self.here / "all/b").exists())

    def test_folder_with_files_of_others(self):
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                names = self.write(self.source / "names.txt", "a x/b")
                theirs = {"all/x/theirs": "1", "all/theirs": "2"}
                self.here.mkdir(exist_ok=True)
                for name, content in theirs.items():
                    self.write(self.here / name, content)
                code = ("import os, sys\n"
                        "for name in open(sys.argv[1]).read().split():\n"
                        "  os.makedirs(os.path.dirname('all/' + name), exist_ok=True)\n"
                        "  open('all/' + name, 'w').write(name)\n"
                        "sys.exit('fail' in name)")
                fields = [f"input={names}", "folder=all", *local]
                self.generate(code, *fields, arguments=[names])
                self.assertEqual(self.made(), {**theirs, "all/a": "a", "all/x/b": "x/b"})
                self.write(self.source / "names.txt", "x/c y/d/e")
                self.generate(code, *fields, arguments=[names])
                self.assertEqual(self.made(), {**theirs, "all/x/c": "x/c", "all/y/d/e": "y/d/e"})
                self.write(self.source / "names.txt", "x/theirs")
                self.generate(code, *fields, arguments=[names])
                self.assertEqual(self.made(), {"all/theirs": "2", "all/x/theirs": "x/theirs"})
                self.assertFalse((self.here / "all/y").exists())
                self.write(self.source / "names.txt", "failing")
                self.generate(code, *fields, arguments=[names], status=1)
                self.assertEqual(self.made(), {
                    "all/theirs": "2", **({} if local else {"all/x/theirs": "x/theirs"})})
                for path in (self.here, self.binary / "_targets"):
                    run_generator.remove(path)

    def test_folder_whose_files_have_new_times(self):
        # Some tools that copy or restore a build directory change them.
        code = "import sys; [open('all/' + name, 'w').write(name) for name in sys.argv[1]]"
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                self.generate(code, "folder=all", *local, arguments=["abc"])
                for path in self.here.glob("all/*"):
                    os.utime(path)
                self.write(self.here / "all/c", "theirs")
                self.generate(code, "folder=all", *local, arguments=["a"])
                self.assertEqual(self.made(), {"all/a": "a", "all/c": "theirs"})
                for path in (self.here, self.binary / "_targets"):
                    run_generator.remove(path)
                self.here.mkdir()

    def test_folder_that_somebody_writes_to_during_the_run(self):
        theirs = self.here / "all/theirs"
        theirs.parent.mkdir()
        # Backwards, so that it stays the real path.
        self.generate(f"open('all/a', 'w'); open({theirs.as_posix()[::-1]!r}[::-1], 'w')", "folder=all")
        self.assertEqual(sorted(self.made()), ["all/a", "all/theirs"])

    def test_a_file_becomes_a_folder_and_back(self):
        for local in ([], ["local=1"]):
            for field, name in (("output=a", "a"), ("folder=a", "a/b"), ("output=a", "a")):
                with self.subTest(local=local, field=field):
                    self.generate("import sys; open(sys.argv[1], 'w')", field, *local, arguments=[name])
                    self.assertEqual(list(self.made()), [name])

    def test_folder_whose_files_change_their_kind(self):
        code = ("import os, sys\n"
                "for name in sys.argv[1:]:\n"
                "  os.makedirs(os.path.dirname('all/' + name), exist_ok=True)\n"
                "  open('all/' + name, 'w').write('same')")
        for local in ([], ["local=1"]):
            for names in (["Intro", "x"], ["intro", "x/y/z"], ["INTRO", "x"]):
                with self.subTest(local=local, names=names):
                    self.generate(code, "folder=all", *local, arguments=names)
                    self.assertEqual(sorted(self.made()), [f"all/{name}" for name in names])

    def test_file_in_the_folder_named_as_well(self):
        for local in ([], ["local=1"]):
            for text in "12":
                self.generate("import sys; [open(name, 'w').write(sys.argv[1]) for name in ('all/a', 'all/b')]",
                              "folder=all", "output=all/a", *local, arguments=[text])
                self.assertEqual(self.made(), {"all/a": text, "all/b": text})
        self.assertIn("did not make", self.generate(
            "open('all/b', 'w')", "folder=all", "output=all/a", status=1))

    def test_a_rule_that_changes_its_outputs(self):
        code = ("import os, sys\n"
                "for name in sys.argv[1:]:\n"
                "  os.makedirs(os.path.dirname(name) or '.', exist_ok=True); open(name, 'w').write('1')")
        for local in ([], ["local=1"]):
            for versions in (
                    [("a", ["output=a"]), ("a/b a/c", ["output=a/b", "output=a/c"]), ("a", ["output=a"])],
                    [("a", ["output=a"]), ("a/b/c", ["folder=a/b"]), ("a", ["output=a"])],
                    [("a/b a/c", ["output=a/b", "output=a/c"]), ("a/c a/d", ["folder=a"])],
                    [("a/b/c a/b/d", ["folder=a/b"]), ("a/b/c a/b/e", ["folder=a"]), ("a/b/c", ["folder=a/b"])],
                    [("a/b", ["folder=a"]), ("a/b a/c a/x", ["output=a/x", "folder=a"]), ("a/b", ["folder=a"])]):
                self.here.mkdir(exist_ok=True)
                for names, fields in versions:
                    with self.subTest(local=local, versions=versions, fields=fields):
                        # CMake names the parameters after the first result.
                        name = f"step.{fields[0].split('=')[1].replace('/', '-')}.txt"
                        self.generate(code, *fields, *local, arguments=names.split(), name=name)
                        self.assertEqual(sorted(self.made()), names.split())
                for path in (self.here, self.binary / "_targets"):
                    run_generator.remove(path)

    def test_something_else_is_in_the_way(self):
        self.write(self.here / "one", "theirs")
        self.write(self.here / "two/x/y", "theirs")
        (self.here / "three/x").mkdir(parents=True)
        code = "import os, sys; os.makedirs('one', exist_ok=True); open(sys.argv[1], 'w')"
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                for path, name in (("one/a", "one"), ("two", "two/x/y")):
                    self.assertIn(f"{name} is in the way of {self.here.as_posix()}/{path}, and", self.generate(
                        code, f"output={path}", *local, arguments=[path], status=1))
                self.assertEqual(self.made(), {"one": "theirs", "two/x/y": "theirs"})
        self.generate("open('three', 'w')", "output=three")
        self.assertEqual(self.made()["three"], "")
        # Something has written to the folder of the rule since.
        code = "import os, sys; os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True); open(sys.argv[1], 'w')"
        for before, after, *local in (("a", "a/b"), ("a/b", "a"), ("a", "a/b", "local=1"), ("a/b", "a", "local=1")):
            with self.subTest(before=before, local=local):
                self.generate(code, "folder=all", *local, arguments=[f"all/{before}"])
                self.write(self.here / f"all/{before}", "theirs")
                here = f"{self.here.as_posix()}/all"
                self.assertIn(f"{here}/{before} is in the way of {here}/{after}, and", self.generate(
                    code, "folder=all", *local, arguments=[f"all/{after}"], status=1))
                self.assertEqual([path.read_text() for path in (self.here / "all").rglob("*") if path.is_file()],
                                 ["theirs"])
                run_generator.remove(self.here / "all")

    def test_a_run_that_stops_because_of_a_file_changes_nothing(self):
        code = ("import os, sys\n"
                "for name in sys.argv[1:]:\n"
                "  os.makedirs(os.path.dirname(name), exist_ok=True); open(name, 'w').write('made')")
        for local in ([], ["local=1"]):
            for blocked, fields in (("all/c", []), ("more/a", ["folder=more"])):
                with self.subTest(local=local, blocked=blocked):
                    self.here.mkdir(exist_ok=True)
                    self.generate(code, "folder=all", *local, arguments=["all/a", "all/b"])
                    theirs = {"all/c/x" if blocked == "all/c" else "more": "theirs"}
                    self.write(self.here / list(theirs)[0], "theirs")
                    # A tool that works in place notices the folder all/c by itself.
                    printed = self.generate(
                        code, "folder=all", *fields, *local, arguments=["all/a", "all/d", blocked], status=1)
                    self.assertIn("all/c" if local and not fields else "is in the way of", printed)
                    # One result that the user edits, and one that the rule has never made
                    theirs.update({"all/a": "edited", "all/d": "written"})
                    for name in ("all/a", "all/d"):
                        self.write(self.here / name, theirs[name])
                    self.generate(code, "folder=all", *local, arguments=["all/b"])
                    self.assertEqual(self.made(), {**theirs, "all/b": "made"})
                    for path in (self.here, self.binary / "_targets"):
                        run_generator.remove(path)

    def test_an_edited_result_that_the_tool_makes_with_another_case(self):
        code = "import sys; [open('all/' + name, 'w').write('made') for name in sys.argv[1]]"
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                self.generate(code, "folder=all", *local, arguments=["ab"])
                self.write(self.here / "all/a", "edited")
                self.generate(code, "folder=all", *local, arguments=["Ab"])
                # A Mac keeps the name of a file that another one replaces.
                self.assertEqual({name.lower(): text for name, text in self.made().items() if text == "made"},
                                 {"all/a": "made", "all/b": "made"})
                run_generator.remove(self.here / "all")

    def test_a_failure_after_an_edit_of_a_result_with_another_case(self):
        code = "import sys; open(sys.argv[1], 'w').write('made'); sys.exit(len(sys.argv) - 2)"
        for local in ([], ["local=1"]):
            for edited, output in (("all/a", ["output=all/A"]), ("all/A", [])):
                with self.subTest(local=local, edited=edited):
                    self.generate(code, "folder=all", *local, arguments=["all/a"])
                    os.replace(self.here / "all/a", self.here / edited)
                    self.write(self.here / edited, "edited")
                    self.generate(code, "folder=all", *output, *local, arguments=["all/a", "fail"], status=1)
                    self.assertIn("edited", self.made().values())
                    run_generator.remove(self.here / "all")

    def test_an_edited_result_where_a_folder_with_another_case_belongs(self):
        code = ("import os, sys; os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
                "open(sys.argv[1], 'w').write('made')")
        for local in ([], ["local=1"]):
            for before, after in (("all/d", "all/D/a"), ("all/D/a", "all/d")):
                with self.subTest(local=local, before=before):
                    self.generate(code, "folder=all", *local, arguments=[before])
                    path = pathlib.Path(self.write(self.here / before, "edited"))
                    same = (self.here / before.swapcase()).exists()
                    self.assertEqual("is in the way of" in self.generate(
                        code, "folder=all", *local, arguments=[after], status=int(same)), same)
                    self.assertEqual(path.read_text(), "edited")
                    run_generator.remove(self.here / "all")

    def test_an_edited_result_beside_one_in_a_folder_with_another_case(self):
        code = ("import os, sys; os.makedirs('all/' + sys.argv[1], exist_ok=True)\n"
                "[open(f'all/{sys.argv[1]}/{name}', 'w').write('made') for name in sys.argv[2]]")
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                self.generate(code, "folder=all", *local, arguments=["sub", "ab"])
                self.write(self.here / "all/sub/b", "edited")
                self.generate(code, "folder=all", *local, arguments=["Sub", "a"])
                self.assertEqual({name.lower(): text for name, text in self.made().items()},
                                 {"all/sub/a": "made", "all/sub/b": "edited"})
                run_generator.remove(self.here / "all")

    def test_an_edit_after_a_run_that_failed_in_the_middle(self):
        code = "import sys; [open('all/' + name, 'w').write(sys.argv[2]) for name in sys.argv[1]]"
        self.generate(code, "folder=all", arguments=["abc", "one"])
        put, done = run_generator.copy, []

        def copy(source, dest, temporary):
            if done:
                raise OSError(errno.ENOSPC, "No space")
            done.append(put(source, dest, temporary))
        parameters = self.parameters(code, "folder=all", arguments=["abd", "three"])
        with mock.patch.object(run_generator, "copy", copy), mock.patch.object(run_generator, "report"):
            self.assertEqual(run_generator.main(parameters.as_posix()), 1)
        self.assertEqual(self.made(), {"all/a": "one", "all/b": "one", "all/d": "three"})
        # The rule knows the former results and the new ones, but not this one.
        self.write(self.here / "all/a", "edited")
        self.generate(code, "folder=all", arguments=["e", "fifteen"])
        self.assertEqual(self.made(), {"all/a": "edited", "all/e": "fifteen"})

    def test_configurations_whose_results_have_different_sizes(self):
        code = ("import os, sys; os.makedirs(os.path.dirname(sys.argv[1]) or '.', exist_ok=True)\n"
                "open(sys.argv[1], 'w').write(sys.argv[2])")
        for local in ([], ["local=1"]):
            for first, second in (("Debug", "Release"), ("Release", "Debug")):
                for before, after in (("a/x", "a"), ("a", "a/x")):
                    with self.subTest(local=local, second=second, before=before):
                        for config in (first, second):
                            self.generate(code, f"output={before}", *local, arguments=[before, config],
                                          name=f"step.{config}.txt")
                        self.generate(code, f"output={after}", *local, arguments=[after, second],
                                      name=f"step.{second}.txt")
                        self.assertEqual(self.made(), {after: second})
                    for path in (self.here, self.binary / "_targets"):
                        run_generator.remove(path)
                    self.here.mkdir()

    def test_an_empty_folder_where_a_result_goes(self):
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                (self.here / "all/a/b").mkdir(parents=True)
                self.generate("import os; os.makedirs('all', exist_ok=True); open('all/a', 'w')", "folder=all", *local)
                self.assertEqual(self.made(), {"all/a": ""})
                run_generator.remove(self.here / "all")

    def test_a_file_that_something_else_writes_now(self):
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                self.here.mkdir(exist_ok=True)
                def make(names, status=0):
                    self.generate("import sys; [open('all/' + name, 'w') for name in sys.argv[1]]; sys.exit('x' in sys.argv[1])",
                                  "folder=all", *local, arguments=[names], status=status)
                make("ab")
                time.sleep(0.02)
                self.write(self.here / "all/b", "theirs")
                if local:
                    make("x", status=1)
                    self.assertEqual(self.made(), {"all/b": "theirs"})
                for names in ("a", "ac"):
                    make(names)
                    self.assertEqual(self.made(), {"all/b": "theirs", **{f"all/{name}": "" for name in names}})
                make("b")
                self.assertEqual(self.made(), {"all/b": ""})
                for path in (self.here, self.binary / "_targets"):
                    run_generator.remove(path)

    @unittest.skipUnless(os.name == "nt", "an open file is in nobody's way")
    def test_a_result_that_is_open(self):
        for local in ([], ["local=1"]):
            with self.subTest(local=local):
                fields = ["folder=all", *local]
                self.generate("open('all/a', 'w')", *fields)
                with open(self.here / "all/a"):
                    printed = self.generate("open('all/a', 'w').write('new')", *fields, status=1)
                self.assertIn(f"error: {self.here.as_posix()}/all/a: ", printed)
                self.write(self.here / "all/theirs", "")
                self.generate("open('all/a', 'w').write('new')", *fields)
                self.assertEqual(self.made(), {"all/a": "new", "all/theirs": ""})
                (self.here / "all/theirs").unlink()

    def test_a_full_disk_leaves_the_former_note(self):
        path = self.root / "note"
        run_generator.write(path.as_posix(), "former")
        with self.assertRaises(UnicodeEncodeError):  # Any error does.
            run_generator.write(path.as_posix(), "new \ud800")
        self.assertEqual(path.read_text(), "former")
        printed = io.StringIO()
        with mock.patch.object(run_generator, "report", printed.write), \
                mock.patch.object(run_generator, "generate", side_effect=OSError(errno.ENOSPC, "No space")):
            self.assertEqual(run_generator.main(self.parameters("", "output=a").as_posix()), 1)
        self.assertEqual(printed.getvalue(), "genrule: 'Test': error: No space\n")

    def test_two_configurations_make_the_same_files(self):
        def make(config, text):
            self.generate("import sys; open('out.txt', 'w').write(sys.argv[1]); open('all/' + sys.argv[1], 'w')",
                          "output=out.txt", "folder=all", f"stamp={config}", "rival=Debug", "rival=Release",
                          arguments=[text])
            return sorted(name for name in self.made() if name in ("Debug", "Release"))
        self.assertEqual(make("Debug", "1"), ["Debug"])
        self.assertEqual(make("Release", "1"), ["Debug", "Release"])
        self.assertEqual(make("Release", "2"), ["Release"])
        self.assertEqual(make("Debug", "1"), ["Debug"])
        self.assertEqual(self.made()["out.txt"], "1")

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_links(self):
        path = self.write(self.source / "a.txt", "content")
        fields = [f"input={path}", "output=out.txt", "folder=all"]
        self.generate("import os, sys; os.symlink(sys.argv[1], 'out.txt'); os.symlink('../out.txt', 'all/b')\n"
                      "os.symlink('/', os.environ['TMPDIR'] + '/link')", *fields, arguments=[path])
        self.assertEqual(self.made(), {"out.txt": "content", "all/b": "content"})
        self.assertFalse((self.here / "out.txt").is_symlink() or (self.here / "all/b").is_symlink())
        self.assertIn("all/b is a link to a folder", self.generate(
            "import os, sys; open('out.txt', 'w'); os.symlink('..', 'all/b')", *fields, status=1))
        # A copy takes the place of the link, so an equal result keeps its time.
        os.utime(self.here / "all/b", ns=(10**18, 10**18))
        self.generate("import os; open('out.txt', 'w').write('content'); os.symlink('../out.txt', 'all/b')", *fields)
        self.assertEqual((self.here / "all/b").stat().st_mtime_ns, 10**18)

    def test_files_from_elsewhere(self):
        one = self.write(self.root / "other/one/a.txt", "a")
        two = self.write(self.root / "other/two/b.txt", "b")
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w'))",
                      f"input={one}", f"input={two}", "output=out.txt",
                      arguments=[one, f"-I{self.root.as_posix()}/other/two", f"{self.root.as_posix()}/other"])
        self.assertEqual(self.made(), {"out.txt": "['../../ext/one/a.txt', '-I../../ext/two', '../../ext']\n"})

    def test_a_path_with_two_dots(self):
        one = self.write(self.root / "other/one/a.txt", "a")
        two = self.write(self.source / "two/b.txt", "b")
        code = "import os, sys; print(sys.argv[1:], os.environ['PLACE'], file=open('out.txt', 'w'))"
        source = self.source.as_posix()
        self.generate(code, f"input={one}", f"input={two}", "output=out.txt",
                      f"env=PLACE={source}/two/../../other;{source}/..",
                      arguments=[f"{source}/../other/one/a.txt", f"-I{source}/../other/one;{source}/two/..",
                                 f"{source}/one/../two/b.txt", f"{source}/../nothing"])
        self.assertEqual(self.made()["out.txt"], str([
            "../../ext/one/a.txt", "-I../../ext/one;../../src", "../../src/two/b.txt",
            f"{source}/../nothing"]) + f" ../../ext;{source}/..\n")

    def test_searches_a_folder_above_the_inputs(self):
        one = self.write(self.root / "other/one/a.txt", "a")
        two = self.write(self.source / "two/b.txt", "b")
        code = "import sys; print(sys.argv[1:], file=open('out.txt', 'w'))"
        self.generate(code, f"input={one}", f"input={two}", "output=out.txt",
                      arguments=[f"-I{self.root.as_posix()}/other", one, two])
        self.assertEqual(self.made(), {"out.txt": "['-I../../ext', '../../ext/one/a.txt', '../../src/two/b.txt']\n"})
        self.generate(code, f"input={one}", f"input={two}", "output=out.txt",
                      arguments=[f"-I{self.root.as_posix()}/", one, two])
        self.assertEqual(self.made(), {"out.txt": "['-I../../src/', '../../src/other/one/a.txt', "
                                                  "'../../src/src tree/two/b.txt']\n"})

    @without_disk
    def test_inputs_with_nothing_but_the_root_in_common(self):
        root = "S:" if os.name == "nt" else ""
        layout = Paths.layout(None, f"{root}/src", f"{root}/build", inputs=[
            f"{root}/{name}" for name in ("one/a/x.txt", "one/b/y.txt", "two/z.txt", "alone.txt")])
        self.assertEqual(layout.roots, [(f"{root}/{path}", name) for path, name in {
            "build": "bin", "src": "src", "one": "ext", "two": "ext1", "alone.txt": "ext2/alone.txt"}.items()])
        self.assertEqual(layout.rewrite(f"-I={root}/one/a;{root}/two;{root}/alone.txt;{root}/three"),
                         f"-I=../../ext/a;../../ext1;../../ext2/alone.txt;{root}/three")

    @without_disk
    def test_many_inputs_from_elsewhere(self):
        root = "S:" if os.name == "nt" else ""
        inputs = [f"{root}/data/{number % 50}/{number}.txt" for number in range(1000)]
        started = time.perf_counter()
        layout = Paths.layout(None, f"{root}/src", f"{root}/build", inputs=inputs, arguments=inputs)
        self.assertEqual(layout.rewrite(inputs[7]), "../../ext/7/7.txt")
        self.assertLess(time.perf_counter() - started, 5)  # Once it was a minute.

    def test_a_program_stays_where_it_is(self):
        program = self.write(self.binary / "bin/tool", "")
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w'))",
                      f"program={program}", "output=out.txt",
                      arguments=[f"--plugin=x={program}", f"{program}.txt"])
        self.assertEqual(self.made(), {"out.txt": f"['--plugin=x={program}', '../bin/tool.txt']\n"})

    def test_arguments(self):
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w', encoding='utf-8'))",
                      "output=out.txt", "args=x;y", "args=", "arg=", "arg=p;q", "arg=1\x1e2\x1f",
                      "arg=\x1ca\x1d\x1b", "arg=ü \"'$")
        self.assertEqual(self.made(), {
            "out.txt": repr(["x", "y", "", "p;q", "1\n2\r", "[a]\\", "ü \"'$"]) + "\n"})

    @unittest.skipUnless(os.name == "nt", "batch files")
    def test_batch_file(self):
        tool = self.write(self.source / "R&D (x86)/tool.cmd", f"""@echo off
"{sys.executable}" -c "import sys; print(sys.argv[1:], file=open('out.txt', 'w', encoding='utf-8'))" %*
""")
        arguments = ["a&b", "x|y", "100%", "%PATH%", "a^b", "<in>", "two words", "(1)", "!", "", "end\\"]
        self.generate("", "output=out.txt", tool=tool, arguments=arguments)
        self.assertEqual(self.made(), {"out.txt": repr(arguments) + "\n"})
        self.assertIn("cannot get an argument with a line break", self.generate(
            "", "output=out.txt", tool=tool, arguments=["1\x1e2"], status=1))

    def test_environment(self):
        self.generate("import os; print(os.environ['ABOVE'], os.environ['ROOT'], os.environ['GIT_CEILING_DIRECTORIES'],"
                      " os.getcwd(), file=open('out.txt', 'w', encoding='utf-8'))",
                      "output=out.txt", f"env=ABOVE={self.root.as_posix()}", f"env=ROOT={self.source.as_posix()}")
        self.generate("import os; path = os.environ['TEMP']; assert os.path.normpath(path) == path; open('a', 'w')",
                      "output=a")
        above, root, *rest = self.made()["out.txt"].replace(os.sep, "/").split(" ../../src ")
        self.assertEqual(above, self.root.as_posix())
        private = root.split("/_targets/run/")[1].split()[0]
        self.assertRegex(private, "^[0-9a-f]{8}$")
        # The same in the next run, since some tools write it down.
        self.generate("import os; print(os.getcwd(), file=open('out.txt', 'w', encoding='utf-8'))", "output=out.txt")
        self.assertIn(f"/{private}/bin/sub", self.made()["out.txt"].replace(os.sep, "/"))

    def test_modes_and_times(self):
        path = self.write(self.source / "a.sh", "")
        os.chmod(path, stat.S_IREAD | stat.S_IEXEC)
        self.addCleanup(os.chmod, path, stat.S_IRWXU)
        self.generate("import os, shutil, sys; print(int(os.stat(sys.argv[1]).st_mtime), file=open('time', 'w'))\n"
                      "shutil.copy(sys.argv[1], 'b.sh'); os.chmod('b.sh', 0o555)",
                      f"input={path}", "output=time", "output=b.sh", arguments=[path])
        self.assertEqual(self.made()["time"], f"{run_generator.FIXED_TIME}\n")
        self.assertTrue(os.access(self.here / "b.sh", os.W_OK))
        self.assertTrue(os.access(self.here / "b.sh", os.X_OK))

    def test_outputs_stay_in_the_build_directory(self):
        printed = self.generate("pass", f"output={self.source.as_posix()}/out.txt", status=1)
        self.assertIn("is outside of the build directory", printed)
        path = self.write(self.here / "a.txt", "theirs")
        self.assertIn("is an input and an output",
                      self.generate("pass", f"input={path}", "output=a.txt", status=1))
        # The same file, if the drive ignores the case of names.
        for local in ([], ["local=1"]) if (self.here / "A.txt").exists() else ():
            self.assertIn("is an input and an output",
                          self.generate("pass", f"input={path}", "output=A.txt", *local, status=1))
        self.assertEqual(self.made(), {"a.txt": "theirs"})

    def test_a_tool_that_something_holds(self):
        # Windows does not start a program that a virus scanner looks at or that it updates.
        step = mock.Mock(tool="tool")
        busy = PermissionError(errno.EACCES, "Access is denied")
        for windows, results, expected in ((True, [busy, busy, mock.Mock(returncode=3)], (3, "")),
                                           (False, [busy], None)):
            with self.subTest(windows=windows), mock.patch.object(run_generator, "WINDOWS", windows), \
                    mock.patch("subprocess.run", side_effect=results):
                if expected:
                    self.assertEqual(run_generator.execute(step, [], ".", {}, self.root.parent / "log"), expected)
                else:
                    with self.assertRaisesRegex(run_generator.Failure, "cannot run tool: Access is denied"):
                        run_generator.execute(step, [], ".", {}, self.root.parent / "log")

    def test_missing_tool_and_input(self):
        self.assertIn("error: cannot run", self.generate("", "output=a", tool=self.root / "none", status=1))
        self.assertIn("none.txt does not exist", self.generate("pass", "output=a", "input=none.txt", status=1))


class Local(Base):

    def test_runs_in_place(self):
        self.write(self.source / "a.txt", "a")
        os.environ["FROM_THE_BUILD"] = "1"
        self.addCleanup(os.environ.pop, "FROM_THE_BUILD")
        self.generate("import os, sys; print(os.getcwd().replace(os.sep, '/'), sys.argv[1:],"
                      " os.environ['FROM_THE_BUILD'], os.environ['MORE'], file=open('out.txt', 'w', encoding='utf-8'))",
                      "local=1", "output=out.txt", "env=MORE=2", arguments=[self.source.as_posix()])
        self.assertEqual(self.made(), {"out.txt": f"{self.here.as_posix()} ['{self.source.as_posix()}'] 1 2\n"})

    def test_equal_results_keep_their_time(self):
        path = pathlib.Path(self.write(self.source / "a.txt", "1"))
        code = ("import os, sys; text = open(sys.argv[1]).read(); os.makedirs('all', exist_ok=True)\n"
                "assert not os.path.exists('out.txt') and not os.listdir('all')\n"
                "open('out.txt', 'w').write('same')\n"
                "open('all/same', 'w'); open('all/' + text, 'w')")
        fields = ["local=1", f"input={path.as_posix()}", "output=out.txt", "folder=all", "stamp=stamp"]
        self.generate(code, *fields, arguments=[path.as_posix()])
        for name in ("out.txt", "all/same"):
            os.utime(self.here / name, ns=(10**18, 10**18))
        path.write_text("22")
        self.generate(code, *fields, arguments=[path.as_posix()])
        for name in ("out.txt", "all/same"):
            self.assertEqual((self.here / name).stat().st_mtime_ns, 10**18)
        self.assertEqual(sorted(self.made()), ["all/22", "all/same", "out.txt", "stamp"])

    def test_a_result_with_the_name_of_an_input(self):
        # A tool can repeat the whole path of an input in its folder.
        path = pathlib.Path(self.write(self.source / "a.txt", "1"))
        copy = self.here / "all" / path.relative_to(path.anchor)
        self.generate("import os, shutil, sys; os.makedirs(os.path.dirname(sys.argv[2])); shutil.copy(*sys.argv[1:])",
                      "local=1", "folder=all", f"input={path.as_posix()}",
                      arguments=[path.as_posix(), copy.as_posix()])
        self.assertEqual([path.read_text(), copy.read_text()], ["1", "1"])

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_result_that_is_a_link(self):
        for text in "12":
            path = self.write(self.source / f"{text}.txt", text)
            self.generate("import os, sys; os.symlink(sys.argv[1], 'out.txt')",
                          "local=1", "output=out.txt", f"input={path}", arguments=[path])
            self.assertEqual(os.readlink(self.here / "out.txt"), path)

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_link_to_an_old_file(self):
        # A result gets a new time for Make, but what it links to does not belong to the rule.
        path = self.write(self.source / "old.txt", "old")
        os.utime(path, ns=(10**18, 10**18))
        self.generate("import os, sys; open('out.txt', 'w'); os.symlink(sys.argv[1], 'link.txt')",
                      "local=1", "touch=1", "output=out.txt", "output=link.txt", arguments=[path])
        self.assertEqual(os.readlink(self.here / "link.txt"), path)
        self.assertEqual(os.stat(path).st_mtime_ns, 10**18)

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_tool_that_no_longer_makes_a_link_to_a_folder(self):
        self.write(self.here / "all/theirs", "")
        self.assertIn("all/b is a link to a folder", self.generate(
            "import os; open('all/a', 'w'); os.symlink('..', 'all/b')", "folder=all", "local=1", status=1))
        self.assertEqual(self.made(), {"all/theirs": ""})
        self.generate("open('all/b', 'w')", "folder=all", "local=1")
        self.assertEqual(self.made(), {"all/b": "", "all/theirs": ""})

    @unittest.skipIf(os.name == "nt", "needs signals")
    def test_a_run_that_is_stopped(self):
        self.write(self.here / "all/theirs", "")
        code = ("import os, sys; open('all/' + sys.argv[1], 'w')\n"
                "if sys.argv[1] == 'half': os.symlink('..', 'all/link'); os.kill(os.getppid(), 9)")
        fields = ["local=1", "folder=all"]
        self.generate(code, *fields, arguments=["half"], status=-9, interrupted=True)
        parameters = self.parameters(code, *fields, arguments=["whole"])
        with mock.patch.multiple(run_generator, move=mock.Mock(side_effect=PermissionError), report=mock.DEFAULT):
            self.assertEqual(run_generator.main(parameters.as_posix()), 1)  # Another program has one open.
        self.assertEqual(sorted(self.made()), ["all/half", "all/theirs"])
        self.generate(code, *fields, arguments=["whole"])
        self.assertEqual(sorted(self.made()), ["all/theirs", "all/whole"])

    def test_edited_results_and_one_that_is_open(self):
        code = "import sys; [open('all/' + name, 'w').write(name) for name in sys.argv[1]]; sys.exit(len(sys.argv) - 2)"
        fields = ["folder=all", "local=1"]

        def fail(busy, *arguments, place=0):
            """Another program has a file open that has to go, or one where another has to come (-1)."""
            def refuse(action):
                def act(*paths, **options):
                    if paths[place] == f"{self.here.as_posix()}/all/{busy}":
                        raise PermissionError(errno.EACCES, "Access is denied", busy)
                    return action(*paths, **options)
                return act
            parameters = self.parameters(code, *fields, arguments=arguments)
            with mock.patch.multiple(os, replace=refuse(os.replace), remove=refuse(os.remove)), \
                    mock.patch("time.sleep"), mock.patch.object(run_generator, "report") as report:
                self.assertEqual(run_generator.main(parameters.as_posix()), 1)
            return str(report.call_args)
        self.generate(code, *fields, arguments=["abcd"])
        for name in "bc":
            self.write(self.here / "all" / name, "edited")
        former = self.made()
        for name in "abcd":
            self.assertIn("Access is denied", fail(name, "ae"))
            self.assertEqual(self.made(), former)
        fail("a", "abe", "failure", place=-1)
        self.assertEqual(self.made(), {"all/a": "a", "all/b": "edited", "all/c": "edited"})
        fail("b", "abe", "failure", place=-1)
        self.assertEqual(self.made()["all/c"], "edited")
        self.generate(code, *fields, arguments=["be"])
        self.assertEqual(self.made(), {"all/b": "b", "all/c": "edited", "all/e": "e"})
        for name in "be":
            self.write(self.here / "all" / name, "edited")
        self.assertIn("Access is denied", fail("b", "a", place=-1))
        self.assertEqual(self.made(), {"all/c": "edited", "all/e": "edited"})

    def test_a_folder_with_the_name_of_an_edited_result(self):
        fields = ["folder=all", "local=1"]
        for status in (0, 1):
            self.generate("[open('all/' + name, 'w') for name in 'abc']", *fields)
            for name in "abc":
                self.write(self.here / "all" / name, "edited")
            former = self.made()
            self.generate(f"import os, sys; os.makedirs('all/a/empty'); sys.exit({status})", *fields, status=status)
            self.assertEqual(self.made(), former)

    def test_a_folder_that_is_in_use(self):
        fields = ["folder=all", "local=1"]
        self.generate("import os; os.mkdir('all/deep'); open('all/deep/a', 'w')", *fields)
        parameters = self.parameters("open('all/deep/b', 'w')", *fields)
        with mock.patch("os.rmdir", side_effect=PermissionError):
            self.assertEqual(run_generator.main(parameters.as_posix()), 0)
        self.assertEqual(self.made(), {"all/deep/b": ""})

    def test_failure_leaves_no_result(self):
        self.write(self.here / "out.txt", "old")
        self.generate("import sys; open('out.txt', 'w').write('half'); sys.exit(1)",
                      "local=1", "output=out.txt", status=1)
        self.assertEqual(self.made(), {})

    def test_depfile(self):
        include = pathlib.Path(self.write(self.source / "an include#1.txt", ""))
        log = self.root / "log.txt"
        code = (f"import sys; open({log.as_posix()!r}, 'a').write('x'); open('out.txt', 'w')\n"
                "open(sys.argv[1], 'w', encoding='utf-8').write('anything: rel.txt \\\\\\n  ' + sys.argv[2] + '\\n')")
        escaped = include.as_posix().replace(" ", "\\ ").replace("#", "\\#")
        fields = ["local=1", "output=out.txt", "depfile=out.d"]
        arguments = [f"{self.here.as_posix()}/out.d", escaped]
        self.generate(code, *fields, arguments=arguments)
        here = self.here.as_posix().replace(" ", "\\ ")
        self.assertEqual(self.made()["out.d"], f"{here}/out.txt: \\\n  {here}/rel.txt \\\n  {escaped} \n")
        self.generate(code, *fields, arguments=arguments)
        self.assertEqual(log.read_text(), "x")
        include.write_text("changed")
        self.generate(code, *fields, arguments=arguments)
        self.assertEqual(log.read_text(), "xx")
        if os.name == "nt":
            other = self.write(self.source / "é.txt", "")
            self.generate("import sys; open('out.txt', 'w');"
                          "open('out.d', 'w', encoding='mbcs').write('out.txt: ' + sys.argv[1].replace(' ', '\\\\ '))",
                          *fields, arguments=[other])
            self.assertIn("/é.txt", self.made()["out.d"])
        # A tool may find nothing. CMake 3.26 drops an empty list.
        self.generate("open('out.txt', 'w'); open('out.d', 'w').write('out.txt:')", *fields)
        self.assertRegex(self.made()["out.d"], r"/out\.txt: \\\n  \S.*/run_generator\.py \n$")
        printed = self.generate("open('out.txt', 'w')", *fields, status=1)
        self.assertIn("Give it <DEPFILE> in ARGUMENTS", printed)

    def test_make_remembers_what_the_tool_no_longer_reads(self):
        # It starts this in every build until the output is newer, or for ever if such a file is gone.
        include = pathlib.Path(self.write(self.source / "include.txt", ""))
        names = pathlib.Path(self.write(self.source / "names.txt", include.as_posix().replace(" ", "\\ ")))
        log = self.root / "log.txt"
        code = (f"open({log.as_posix()!r}, 'a').write('x'); open('out.txt', 'w');"
                f"open('out.d', 'w').write('out.txt: ' + open({names.as_posix()!r}).read())")
        def renewed():
            time.sleep(0.02)
            before = (self.here / "out.txt").stat().st_mtime_ns
            self.generate(code, "local=1", f"input={names.as_posix()}", "output=out.txt", *fields)
            return (self.here / "out.txt").stat().st_mtime_ns > before
        self.write(self.here / "out.txt", "")
        fields = ["depfile=out.d", "touch=1"]
        self.assertEqual([renewed(), renewed()], [True, False])
        names.write_text("")
        self.assertEqual([renewed(), renewed(), log.read_text()], [True, False, "xx"])
        for _ in range(2):
            include.write_text("changed")
            self.assertEqual([renewed(), renewed()], [True, False])
        self.assertEqual(log.read_text(), "xx")
        fields = ["touch=1"]  # The rule has no DEPFILE any more, but Make knows its files still.
        self.assertEqual([renewed(), renewed()], [True, False])
        include.write_text("again")
        self.assertEqual([renewed(), renewed(), log.read_text()], [True, False, "xxx"])
        include.unlink()
        self.assertFalse(renewed())

    def test_make_remembers_what_a_rule_with_a_folder_no_longer_reads(self):
        include = pathlib.Path(self.write(self.source / "include.txt", ""))
        names = pathlib.Path(self.write(self.source / "names.txt", include.as_posix().replace(" ", "\\ ")))
        log = self.root / "log.txt"
        code = (f"open({log.as_posix()!r}, 'a').write('x'); open('all/a', 'w');"
                f"open('out.d', 'w').write('x: ' + open({names.as_posix()!r}).read())")
        def renewed():
            time.sleep(0.02)
            before = self.made().get("stamp") and (self.here / "stamp").stat().st_mtime_ns
            self.generate(code, "local=1", f"input={names.as_posix()}", "folder=all", "stamp=stamp",
                          "depfile=out.d", "touch=1")
            return (self.here / "stamp").stat().st_mtime_ns != before
        self.assertEqual([renewed(), renewed()], [True, False])
        names.write_text("")
        self.assertEqual([renewed(), renewed(), log.read_text()], [True, False, "xx"])
        include.write_text("changed")
        self.assertEqual([renewed(), renewed(), log.read_text()], [True, False, "xx"])


class Shared(Base):

    def setUp(self):
        super().setUp()
        self.input = pathlib.Path(self.write(self.source / "a.txt", "1"))
        self.cache = self.root / "cache"

    def run_cached(self, *fields, code=None, **kwargs):
        code = code or ("import shutil, sys; print('hello'); shutil.copy(sys.argv[1], 'out.txt')\n"
                        "shutil.copy(sys.argv[1], 'all/' + open(sys.argv[1]).read())")
        printed = self.generate(
            code, f"cache={self.cache.as_posix()}", f"input={self.input.as_posix()}", "output=out.txt",
            "folder=all", "stamp=stamp", *fields, arguments=[self.input.as_posix()], **kwargs)
        self.assertEqual(printed.count("hello"), 1)
        return printed.split("cache ")[1].split()[0]

    def entries(self):
        return [path for path in self.cache.iterdir() if path.is_dir()]

    def test_other_checkout(self):
        self.assertEqual(self.run_cached(), "miss")
        made = self.made()
        self.source = self.root / "elsewhere/source"
        self.binary = self.source / "build"
        self.here = self.binary / "sub"
        self.input = pathlib.Path(self.write(self.source / "a.txt", "1"))
        self.assertEqual(self.run_cached(), "hit")
        self.assertEqual({**self.made(), "stamp": ""}, {**made, "stamp": ""})
        self.input.write_text("2")
        self.assertEqual(self.run_cached(), "miss")
        self.input.write_text("1")
        self.assertEqual(self.run_cached(), "hit")
        self.assertEqual(sorted(self.made()), ["all/1", "out.txt", "stamp"])
        self.assertEqual(self.run_cached("env=A=1"), "miss")

    def test_another_environment(self):
        self.assertEqual([self.run_cached(f"env=A={value}") for value in (1, 2, 1)], ["miss", "miss", "hit"])

    def test_another_tool(self):
        """A tool with the same name does something else."""
        windows = sys.platform == "win32"
        tool = self.source / ("tool.cmd" if windows else "tool.sh")
        states = []
        for word in ("one", "two", "one"):
            self.write(tool, f"@echo {word}> out.txt\n" if windows else f"#!/bin/sh\necho {word} > out.txt\n")
            tool.chmod(0o755)
            printed = self.generate("", f"cache={self.cache.as_posix()}", "output=out.txt", tool=tool)
            states.append(printed.split("cache ")[1].split()[0])
            self.assertEqual(self.made(), {"out.txt": f"{word}\n"})
        self.assertEqual(states, ["miss", "miss", "hit"])

    def test_program_of_the_project(self):
        for name in ("one", "two"):
            self.binary = self.root / name / "build"
            self.here = self.binary / "sub"
            program = self.write(self.binary / "bin/tool", "program")
            self.assertEqual(self.run_cached(f"program={program}", f"env=TOOL=x={program}"),
                             "miss" if name == "one" else "hit")

    def test_program_with_another_name(self):
        """Some programs do different things under different names."""
        for name in ("one/cc", "one/c++", "two/cc"):
            program = self.write(self.binary / name, "the same content")
            self.assertEqual(self.run_cached(f"program={program}", f"env=TOOL={program}"),
                             "hit" if name == "two/cc" else "miss")

    def test_damaged_entry(self):
        self.run_cached()
        entry = self.entries()[0]
        manifest = (entry / "manifest").read_text()
        for name, content in {"1": "damaged", "manifest": "", "text": None,
                              **{f"manifest{end}": manifest[:end] for end in (70, 90, len(manifest) - 1)}}.items():
            with self.subTest(name):
                path = entry / name.rstrip("0123456789") if name != "1" else entry / name
                path.unlink() if content is None else path.write_text(content)
                run_generator.remove(self.here / "all/1")
                self.assertEqual(self.run_cached(), "miss")
                self.assertEqual(self.made()["all/1"], "1")
                run_generator.remove(self.here / "all/1")
                self.assertEqual(self.run_cached(), "hit")
                self.assertEqual(self.made()["all/1"], "1")

    def test_message_names_the_files_of_this_checkout(self):
        code = ("import os, sys; print('hello'); print(sys.argv[1] + ': one'); print(os.path.abspath(sys.argv[1]) + ': two')\n"
                "open('out.txt', 'w'); open('all/1', 'w')")
        def run():
            printed = self.generate(
                code, f"cache={self.cache.as_posix()}", f"input={self.input.as_posix()}", "output=out.txt",
                "folder=all", arguments=[self.input.as_posix()])
            self.assertEqual([line.replace(os.sep, "/") for line in printed.splitlines()[2:]],
                             [f"{self.input.as_posix()}: one", f"{self.input.as_posix()}: two"])
            return printed.splitlines()[0]
        self.assertIn("cache miss", run())
        self.source = self.root / "elsewhere/source"
        self.binary = self.root / "elsewhere/build"
        self.here = self.binary / "sub"
        self.input = pathlib.Path(self.write(self.source / "a.txt", "1"))
        self.assertIn("cache hit", run())

    def test_several_builds_at_once(self):
        steps = []
        for number in range(6):
            self.source = self.root / f"{number}/src"
            self.binary = self.root / f"{number}/build"
            self.here = self.binary / "sub"
            path = self.write(self.source / "a.txt", "1")
            steps.append(self.parameters(
                "import sys; [open(f'all/{i}', 'w').write(open(sys.argv[1]).read()) for i in range(20)]",
                f"cache={self.cache.as_posix()}", f"input={path}", "folder=all", arguments=[path]))
        for text in "123":
            for number in range(6):
                self.write(self.root / f"{number}/src/a.txt", text * int(text))
            runs = [subprocess.Popen([sys.executable, "-I", "-S", "-B", SCRIPT, step], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT) for step in steps]
            for number, run in enumerate(runs):
                printed = run.communicate()[0].decode("utf-8")
                self.assertRegex(printed, r"^genrule: 'Test': cache (hit|miss)\s*$")
                self.assertEqual(run.returncode, 0)
                self.assertEqual({path.read_text() for path in self.root.glob(f"{number}/build/sub/all/*")},
                                 {text * int(text)})

    @unittest.skipIf(os.name == "nt" or not os.getuid(), "needs permissions")
    def test_cache_that_can_only_be_read(self):
        self.run_cached()
        for path in (self.entries()[0], self.cache):
            os.chmod(path, 0o555)
            self.addCleanup(os.chmod, path, 0o755)
        self.input.touch()
        self.assertEqual(self.run_cached(), "hit")

    def test_libraries_of_the_tool(self):
        beside = pathlib.Path(self.write(self.root / "tools/gen.dll", "1"))
        named = pathlib.Path(self.write(self.root / "lib/libgen.so.1", "1"))
        program = self.write(self.root / "tools/gen", "")
        fields = [f"program={program}", f"library={named.as_posix()}"]
        self.assertEqual(self.run_cached(*fields), "miss")
        for path in (beside, named):
            path.write_text("22")
            self.input.touch()
            self.assertEqual(self.run_cached(*fields), "miss")
            self.input.touch()
            self.assertEqual(self.run_cached(*fields), "hit")

    def test_libraries_in_the_build_directory(self):
        folder = self.binary / "bin"
        program = self.write(folder / "gen", "loads libone.so.1 and more")
        self.write(folder / "libone.so.1", "loads two.dll")
        self.write(folder / "two.dll", "1")
        self.assertEqual(self.run_cached(f"program={program}"), "miss")
        self.write(folder / "other.dll", "loads two.dll")
        self.input.touch()
        self.assertEqual(self.run_cached(f"program={program}"), "hit")
        self.write(folder / "two.dll", "2")
        self.input.touch()
        self.assertEqual(self.run_cached(f"program={program}"), "miss")

    def test_program_of_emscripten(self):
        program = self.write(self.binary / "bin/gen.js", "load('gen.wasm')")
        for content, expected in ("1", "miss"), ("2", "miss"), ("1", "hit"):
            self.write(self.binary / "bin/gen.wasm", content)
            self.input.touch()
            self.assertEqual(self.run_cached(f"program={program}"), expected)

    def test_unused_entries_go(self):
        self.run_cached()
        old = self.entries()[0]
        self.input.write_text("2")
        self.run_cached()
        used = next(path for path in self.entries() if path != old)
        month_ago = time.time() - 31 * run_generator.DAY
        for path in (old, used):
            os.utime(path, (month_ago, month_ago))
        self.input.touch()
        self.assertEqual(self.run_cached(), "hit")
        self.assertEqual(len(self.entries()), 2)
        os.utime(self.cache / "tidied", (month_ago, month_ago))
        self.input.write_text("3")
        self.run_cached()
        self.assertFalse(old.exists())
        self.assertEqual(len(self.entries()), 2)

    def test_other_folders_in_the_cache_stay(self):
        self.run_cached()
        others = [self.cache / name for name in ("ccache", "a" * 64, "0" * 63, "b" * 65)]
        interrupted = self.cache / ("c" * 64 + ".123")
        finished = self.cache / ("d" * 64)
        month_ago = time.time() - 31 * run_generator.DAY
        for folder in (*others, interrupted, finished):
            self.write(folder / ("manifest" if folder == finished else "file"), "")
            os.utime(folder, (month_ago, month_ago))
        os.utime(self.cache / "tidied", (month_ago, month_ago))
        self.input.write_text("2")
        self.run_cached()
        self.assertEqual([path.name for path in others if not path.exists()], [])
        self.assertFalse(interrupted.exists())
        self.assertFalse(finished.exists())

    def test_cache_that_cannot_be_written(self):
        self.write(self.root / "file", "")
        self.cache = self.root / "file/cache"
        self.assertEqual(self.run_cached(), "miss")
        self.assertEqual(self.made()["out.txt"], "1")


class Paths(unittest.TestCase):

    def layout(self, source, binary, **more):
        step = run_generator.Step.__new__(run_generator.Step)
        step.source, step.binary, step.directory = source, binary, f"{binary}/sub"
        step.inputs = step.trees = step.outputs = step.folders = step.programs = step.arguments = []
        step.environment = {}
        vars(step).update(more)
        return run_generator.Layout(step)

    @unittest.skipIf(os.name == "nt", "POSIX paths")
    def test_rewrite(self):
        layout = self.layout("/src", "/src/build")
        for text, expected in {
                "/src": "../../src", "/src/a": "../../src/a", "-I/src/a": "-I../../src/a",
                "/src/build/sub": ".", "/src/build/sub/x y": "x y", "/src/build/sub/*.h": "*.h",
                "/src/build/sub*/x": "../sub*/x", "/src/build/": "../", "-I/src/build/sub/": "-I./",
                "/srcs/a": "/srcs/a", "/src.old/a": "/src.old/a", "/src-2/a": "/src-2/a",
                "/home/src/a": "/home/src/a", "home/src/a": "home/src/a",
                "-DA=/src/a;/src/build/b": "-DA=../../src/a;../b",
                "a:/src:/src/b": "a:../../src:../../src/b", "'/src'": "'../../src'",
                "cc -c -I/src/a -I/src/build/sub/x '/src/b.c' /src/c.c -o /src/build/sub/c.o":
                    "cc -c -I../../src/a -Ix '../../src/b.c' ../../src/c.c -o c.o",
                "file:///src/a": "file://../../src/a", "-Wl,-L/src/a,-z": "-Wl,-L../../src/a,-z",
                "http://src/a": "http://src/a"}.items():
            with self.subTest(text):
                self.assertEqual(layout.rewrite(text), expected)

    @unittest.skipIf(os.name == "nt", "POSIX paths")
    def test_rewrite_in_the_build_directory(self):
        layout = self.layout("/src", "/build", directory="/build", inputs=["/build/a/b.txt"])
        for text, expected in {
                "/build": ".", "/build/": "./", "/build/a": "a", "-I/build/a": "-Ia",
                "/build/a/b.txt": "a/b.txt", "-DA=/build;/build/a": "-DA=.;a",
                "/build/;/src/a": "./;../src/a"}.items():
            with self.subTest(text):
                self.assertEqual(layout.rewrite(text), expected)

    def test_restore(self):
        root = "C:" if os.name == "nt" else ""
        layout = self.layout(f"{root}/src", f"{root}/build")
        for text, expected in {
                "../../src/a.txt:3: no": f"{root}/src/a.txt:3: no", "../x.txt": "../x.txt",
                "include '../common/x.txt'": "include '../common/x.txt'",
                "/tmp/run/src/a.txt": f"{root}/src/a.txt", "/tmp/run/bin/sub/b": f"{root}/build/sub/b"}.items():
            with self.subTest(text):
                self.assertEqual(layout.restore(text, "/tmp/run"), expected)

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    @without_disk
    def test_build_at_the_root_of_a_drive(self):
        layout = self.layout("C:/src", "D:/", directory="D:/")
        self.assertEqual([layout.rewrite(text) for text in ("D:/a.txt", "-ID:/sub/b", "C:/src/c")],
                         ["a.txt", "-Isub/b", "../src/c"])
        self.assertEqual(layout.real("bin/a.txt"), "D:/a.txt")

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    @without_disk
    def test_rewrite_on_windows(self):
        layout = self.layout("C:/My Src", "D:/build", outputs=["D:/build/sub/a b.h"], arguments=["C:/"])
        for text, expected in {
                r"c:\my src\a": r"..\..\src\a", "/IC:/My Src/a": "/I../../src/a",
                "-DX=C:/My Src/a": "-DX=../../src/a", "/oD:/build/sub/a b.h": "/oa b.h",
                "C:/My Srcs": "C:/My Srcs", "C:/": "C:/"}.items():
            with self.subTest(text):
                self.assertEqual(layout.rewrite(text), expected)


if __name__ == "__main__":
    unittest.main()

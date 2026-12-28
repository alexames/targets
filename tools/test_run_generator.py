import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import time
import unittest

import run_generator

SCRIPT = pathlib.Path(run_generator.__file__)
COPY = "import sys; open(sys.argv[2], 'w').write(open(sys.argv[1]).read())"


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

    def parameters(self, code, *fields, tool=sys.executable, arguments=()):
        lines = ["rule=genrule: 'Test'", f"base={self.here.as_posix()}", f"source={self.source.as_posix()}",
                 f"binary={self.binary.as_posix()}", f"directory={self.here.as_posix()}",
                 f"tool={pathlib.Path(tool).as_posix()}"]
        lines += [f"arg={argument}" for argument in (["-c", code.replace("\n", "\x1e")] if code else [])]
        lines += [f"arg={argument}" for argument in arguments]
        path = self.here / "step.txt"
        text = "\n".join([*lines, *fields, ""])
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            self.write(path, text)
        return path

    def generate(self, code, *fields, status=0, env=None, **kwargs):
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", SCRIPT, self.parameters(code, *fields, **kwargs)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        printed = result.stdout.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(result.returncode, status, printed)
        self.assertEqual(list((self.binary / "_targets").glob("run/*")), [])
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
                      "bin/sub/extra.txt", printed)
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
        path.write_text("22")
        self.assertEqual([runs(), runs()], [2, 2])
        (self.here / "out.txt").unlink()
        self.assertEqual([runs(), runs()], [3, 3])
        (self.here / "more/c.txt").write_text("")
        self.assertEqual([runs(), runs()], [4, 4])
        self.assertEqual([runs("env=A=1"), runs("env=A=1")], [5, 5])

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

    def test_files_from_elsewhere(self):
        one = self.write(self.root / "other/one/a.txt", "a")
        two = self.write(self.root / "other/two/b.txt", "b")
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w'))",
                      f"input={one}", f"input={two}", "output=out.txt",
                      arguments=[one, f"-I{self.root.as_posix()}/other/two", f"{self.root.as_posix()}/other"])
        self.assertEqual(self.made(), {"out.txt": "['../../ext/one/a.txt', '-I../../ext/two', '../../ext']\n"})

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

    def test_a_program_stays_where_it_is(self):
        program = self.write(self.binary / "bin/tool", "")
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w'))",
                      f"program={program}", "output=out.txt",
                      arguments=[f"--plugin=x={program}", f"{program}.txt"])
        self.assertEqual(self.made(), {"out.txt": f"['--plugin=x={program}', '../bin/tool.txt']\n"})

    def test_arguments(self):
        self.generate("import sys; print(sys.argv[1:], file=open('out.txt', 'w', encoding='utf-8'))",
                      "output=out.txt", "args=x;y", "args=", "arg=", "arg=p;q", "arg=1\x1e2", "arg=ü \"'$")
        self.assertEqual(self.made(), {"out.txt": repr(["x", "y", "", "p;q", "1\n2", "ü \"'$"]) + "\n"})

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
        path = self.write(self.here / "a.txt", "")
        self.assertIn("is an input and an output",
                      self.generate("pass", f"input={path}", "output=a.txt", status=1))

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
        self.assertEqual(self.made()["out.d"], f"{here}/out.txt: \\\n  {here}/rel.txt \\\n  {escaped}\n")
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
        printed = self.generate("open('out.txt', 'w')", *fields, status=1)
        self.assertIn("Give it <DEPFILE> in ARGUMENTS", printed)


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

    def test_program_of_the_project(self):
        for name in ("one", "two"):
            self.binary = self.root / name / "build"
            self.here = self.binary / "sub"
            program = self.write(self.binary / "bin/tool", "program")
            self.assertEqual(self.run_cached(f"program={program}", f"env=TOOL=x={program}"),
                             "miss" if name == "one" else "hit")

    def test_damaged_entry(self):
        self.run_cached()
        (self.entries()[0] / "1").write_text("damaged")
        self.input.touch()
        self.assertEqual(self.run_cached(), "miss")
        self.assertEqual(self.made()["all/1"], "1")
        os.utime(self.input, (1, 1))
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
        former = self.cache / ("d" * 64)
        month_ago = time.time() - 31 * run_generator.DAY
        for folder in (*others, interrupted, former):
            self.write(folder / ("complete" if folder == former else "file"), "")
            os.utime(folder, (month_ago, month_ago))
        os.utime(self.cache / "tidied", (month_ago, month_ago))
        self.input.write_text("2")
        self.run_cached()
        self.assertEqual([path.name for path in others if not path.exists()], [])
        self.assertFalse(interrupted.exists())
        self.assertFalse(former.exists())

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
                "/src/build/sub": ".", "/src/build/sub/x y": "../sub/x y",
                "/srcs/a": "/srcs/a", "/src.old/a": "/src.old/a", "/src-2/a": "/src-2/a",
                "/home/src/a": "/home/src/a", "home/src/a": "home/src/a", "/src x/a": "/src x/a",
                "-DA=/src/a;/src/build/b": "-DA=../../src/a;../b",
                "a:/src:/src/b": "a:../../src:../../src/b", "'/src'": "'../../src'"}.items():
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

    @unittest.skipUnless(os.name == "nt", "Windows paths")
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

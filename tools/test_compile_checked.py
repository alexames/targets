"""Tests of the include checks that need no compiler and no CMake."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_inputs  # noqa: E402
import compile_checked  # noqa: E402

LAUNCHER = [sys.executable, "-I", "-S", "-B", str(Path(__file__).with_name("compile_checked.py"))]
MSVC = "msvc:Note: including file: "


class Project(unittest.TestCase):
    """A directory with a map, and a fake compiler that prints what each test asks for."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "a b" / "proj\u00e9"
        self.root.mkdir(parents=True)
        self.fields = []

    def file(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def link(self, name, folder):
        """Give a folder a second path."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(folder)], check=True, capture_output=True)
        else:
            path.symlink_to(folder)

    def target(self, name, kind="target", **record):
        fields = dict.fromkeys(("SOURCE_DIR", "BINARY_DIR", "PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"), str(self.root))
        fields.update(dict.fromkeys(
            ("ALIAS", "HEADER_ROOT", "SOURCE_ROOT", "PUBLIC_HEADERS", "PRIVATE_FILES", "EXPORT_HEADER",
             "OTHER_PUBLIC", "OTHER_PRIVATE", "PUBLIC_ROOTS", "PRIVATE_ROOTS", "PUBLIC_DEPS",
             "PRIVATE_DEPS", "OTHER_DEPS", "UNCERTAIN_DEPS"), ""))
        for key, value in record.items():
            entries = [value] if isinstance(value, str) else value
            if not key.endswith("DEPS") and key != "CHECKED":
                entries = [str(self.root / entry) for entry in entries]
            fields[key] = ";".join(entries)
        self.fields.append(f"{kind}={name}\n" + "".join(f"{k}={v}\n" for k, v in fields.items()))

    def map(self):
        return self.file("map.txt", "".join(self.fields))

    def audit(self, target):
        return check_inputs.Scan(self.map()).audit(target)

    def compile(self, target, trace, status=0, stream="stderr", mode="gcc", arguments=(), scan=False):
        """Compile with a fake compiler that writes trace to one stream."""
        policy = str(self.root / "policy.txt")
        scan = check_inputs.Scan(self.map())
        scan.write_policy(policy, target)
        output = self.file("output.bin")
        Path(output).write_bytes(trace)
        compiler = self.file("compiler.py", (
            "import sys, pathlib\n"
            f"sys.{stream}.buffer.write(pathlib.Path({output!r}).read_bytes())\n"
            "pathlib.Path('arguments.txt').write_text(repr(sys.argv[1:]), encoding='utf-8')\n"
            f"sys.exit({status})\n"))
        result = subprocess.run([*LAUNCHER, policy, target, mode, sys.executable, compiler, *arguments],
                                cwd=self.root, capture_output=True)
        result.message = result.stderr.decode(errors="replace").replace(os.sep, "/")
        return result


class LauncherTest(Project):
    def test_passes_arguments_and_status(self):
        self.target("A", PRIVATE_FILES="a.cpp")
        arguments = ["", "a b", 'say "hi"', "back\\slash\\", "tail\\\\ ", '\\"', "$HOME", "%PATH%", "*"]
        result = self.compile("A", b"error: broken\n", status=7, arguments=arguments)
        self.assertEqual((result.returncode, result.stderr), (7, b"error: broken\n"))
        written = eval((self.root / "arguments.txt").read_text(encoding="utf-8"))
        self.assertEqual(written, [*arguments, "-H"])

    def test_finds_a_program_on_the_path(self):
        self.target("A")
        scan = check_inputs.Scan(self.map())
        scan.write_policy(str(self.root / "policy.txt"), "A")
        folder, name = os.path.split(sys.executable)
        result = subprocess.run([*LAUNCHER, "policy.txt", "A", "gcc", os.path.splitext(name)[0], "-c", "import sys; sys.exit(3)"],
                                cwd=self.root, capture_output=True, env={**os.environ, "PATH": folder})
        self.assertEqual(result.returncode, 3, result.stderr)

    def test_names_a_missing_program(self):
        self.target("A")
        check_inputs.Scan(self.map()).write_policy(str(self.root / "policy.txt"), "A")
        result = subprocess.run([*LAUNCHER, "policy.txt", "A", "gcc", "no-such-compiler"], cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"cannot run no-such-compiler", result.stderr)

    def test_names_a_missing_policy(self):
        result = subprocess.run([*LAUNCHER, "absent.txt", "A", "gcc", sys.executable], cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"Build the target _check_inputs_A first", result.stderr)

    def test_strips_the_trace_of_gcc(self):
        self.target("A", PRIVATE_FILES=["a.cpp", "a.h"])
        self.file("a.h")
        header = str(self.root / "a.h").encode()
        trace = (b"! CMakeFiles/A.dir/cmake_pch.hxx.gch\n. " + header + b"\n.. /usr/include/x.h\n"
                 b"a.cpp:1: warning: kept\nMultiple include guards may be useful for:\n"
                 + header + b"\n/usr/include/x.h\n")
        result = self.compile("A", trace)
        self.assertEqual((result.returncode, result.stderr), (0, b"a.cpp:1: warning: kept\n"))
        # The files in a precompiled header are not in the trace.
        result = self.compile("A", b"a.cpp:1: warning: kept\nEn-t\xc3\xaate :\n" + header + b"\n")
        self.assertEqual((result.returncode, result.stderr), (0, b"a.cpp:1: warning: kept\n"))

    def test_keeps_the_trace_of_msvc(self):
        self.target("A", PRIVATE_FILES=["a.cpp", "a.h"])
        trace = b"a.cpp\r\nNote: including file: " + str(self.root / "a.h").encode() + b"\r\n"
        result = self.compile("A", trace, stream="stdout", mode=MSVC)
        self.assertEqual((result.returncode, result.stdout), (0, trace))

    def test_rejects_an_undeclared_file(self):
        self.target("A", PRIVATE_FILES="a.cpp")
        path = self.file("caf\u00e9.h")
        for mode, stream, line in (("gcc", "stderr", ". "), (MSVC, "stdout", "Note: including file: ")):
            for encoding in ("utf-8", "oem") if os.name == "nt" else ("utf-8",):
                result = self.compile("A", (line + path + "\n").encode(encoding), stream=stream, mode=mode)
                self.assertEqual(result.returncode, 1, (mode, encoding))
                self.assertIn(b"undeclared file", result.stderr)

    def test_reports_the_failed_compile_only(self):
        self.target("A", PRIVATE_FILES="a.cpp")
        result = self.compile("A", b". " + self.file("undeclared.h").encode() + b"\n", status=1)
        self.assertEqual((result.returncode, result.stderr), (1, b""))

    def test_follows_the_include_stack(self):
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="B")
        self.target("B", PUBLIC_HEADERS="b.h", PUBLIC_DEPS="C")
        self.target("C", PUBLIC_HEADERS="c.h")
        b, c = (str(self.root / name).encode() for name in ("b.h", "c.h"))
        self.assertEqual(self.compile("A", b". " + b + b"\n.. " + c + b"\n").returncode, 0)
        result = self.compile("A", b". " + b + b"\n. " + c + b"\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"requires a direct PRIVATE dependency on C", result.stderr)

    def test_accepts_a_header_that_two_targets_declare(self):
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Lacks", "Has"])
        self.target("Lacks", PUBLIC_HEADERS="shared.h")
        self.target("Has", PUBLIC_HEADERS="shared.h", PUBLIC_DEPS="C")
        self.target("C", PUBLIC_HEADERS="c.h")
        trace = f". {self.root / 'shared.h'}\n.. {self.root / 'c.h'}\n".encode()
        self.assertEqual(self.compile("A", trace).returncode, 0)

    def test_accepts_a_directory_that_no_rule_provides(self):
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_ROOTS=".")
        header = self.file("third_party/zip.h")
        trace = f". {header}\n".encode()
        folder = str(self.root / "third_party")
        self.assertEqual(self.compile("A", trace).returncode, 1)
        for arguments in (["-I" + folder], ["-isystem", folder], ["-external:I" + folder]):
            self.assertEqual(self.compile("A", trace, arguments=arguments).returncode, 0, arguments)
        response = self.file("flags.rsp", f'-I"{folder}"')
        self.assertEqual(self.compile("A", trace, arguments=["@" + response]).returncode, 0)
        # A directory above the rule's own does not excuse the file.
        self.assertEqual(self.compile("A", trace, arguments=[f"-I{self.root.parent}"]).returncode, 1)

    def test_reads_response_files(self):
        folder = str(self.root)
        for text, expected in (
                (f'-DNAME=\\"a b\\" "-I{folder}" -c', ['-DNAME="a', 'b"', f"-I{folder}", "-c"]),
                (f'"-DNAME=\\"a b\\"" -I"{folder}"/x', ['-DNAME="a b"', f"-I{folder}/x"]),
                (f'-DQUOTE=\\" /I{folder} -DIT=it\'s', ['-DQUOTE="', f"/I{folder}".replace(" ", "\n"), "-DIT=it's"]),
                ('"never closed', ["never closed"])):
            expected = [part for argument in expected for part in argument.split("\n")]
            self.assertEqual(compile_checked.expand(["cc", "@" + self.file("flags.rsp", text)]), ["cc", *expected])

    def test_names_the_include_line(self):
        self.target("A", PRIVATE_FILES=self.file("a.cpp", '// First\n#include "sub/../lib/b.h"\n'),
                    PRIVATE_DEPS="B")
        self.target("B", PUBLIC_HEADERS=self.file("b.h", '#pragma once\n#include <lib/c.h>\n'))
        b, c = str(self.root / "b.h"), self.file("lib/c.h")
        result = self.compile("A", f". {b}\n.. {c}\n".encode(), arguments=["-c", "a.cpp"])
        line = "(2)" if os.name == "nt" else ":2"
        self.assertIn(f"b.h{line}: error: B includes lib/c.h: undeclared file", result.message)
        for arguments in (["-c", "a.cpp"], ["-c", "--", "a.cpp"]):
            result = self.compile("A", f". {self.file('lib/b.h')}\n".encode(), arguments=arguments)
            self.assertIn(f"a.cpp{line}: error: A includes sub/../lib/b.h: undeclared file", result.message)

    def test_explains_a_displaced_standard_header(self):
        self.target("A", PRIVATE_FILES=self.file("a.cpp", "#include <cstring>\n"), PRIVATE_ROOTS=".")
        header = self.file("string.h")
        trace = f". {self.root.parent / 'cstring'}\n.. {header}\n".encode()
        for status in 1, 0:
            result = self.compile("A", trace, status=status, arguments=["-c", "a.cpp"])
            self.assertEqual(result.returncode, 1)
            self.assertIn("a.cpp: ", result.message)
            self.assertIn("string.h takes the place of the standard header <string.h>", result.message)
        # What a package includes is its own business, and so is a header that a rule offers.
        trace = f". {self.root.parent / 'cstring'}\n.. {self.file('other.h')}\n".encode()
        self.assertEqual(self.compile("A", trace, arguments=["-c", "a.cpp"]).returncode, 0)
        self.target("B", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="C")
        self.target("C", PUBLIC_HEADERS="string.h")
        trace = f". {self.root.parent / 'cstring'}\n.. {header}\n".encode()
        self.assertEqual(self.compile("B", trace, arguments=["-c", "a.cpp"]).returncode, 0)

    def test_accepts_the_files_of_automoc(self):
        self.target("A", PRIVATE_FILES=["a.cpp", "a.h"])
        moc = self.file("A_autogen/mocs_compilation.cpp")
        trace = f". {moc}\n.. {self.file('a.h')}\n".encode()
        self.assertEqual(self.compile("A", trace).returncode, 0)
        trace = f". {moc}\n.. {self.file('b.h')}\n".encode()
        self.assertIn(b"A includes b.h: undeclared file", self.compile("A", trace).stderr)

    def test_accepts_the_other_folders_of_cmake(self):
        self.target("A", PRIVATE_FILES=["a.cpp", "a.h"], AUTOGEN_DIR="build/moc")
        for made in "build/moc/moc_a.cpp", "build/.o/0123abcd/cmake_pch.hxx":
            trace = f". {self.file(made)}\n.. {self.file('a.h')}\n".encode()
            self.assertEqual(self.compile("A", trace).returncode, 0, made)
        self.assertEqual(self.compile("A", f". {self.file('build/other/x.h')}\n".encode()).returncode, 1)

    def test_skips_the_files_of_unchecked_rules(self):
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="B")
        self.target("B", PUBLIC_HEADERS="lib/b.h", HEADER_ROOT="lib", PUBLIC_ROOTS="lib", CHECKED="FALSE")
        header, inner = self.root / "lib/b.h", self.file("lib/inner.h")
        self.assertEqual(self.compile("A", f". {header}\n.. {inner}\n".encode()).returncode, 0)

    def test_refuses_what_a_rule_no_longer_makes(self):
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="B")
        self.target("B", PUBLIC_HEADERS="made/b.h", HEADER_ROOT="made", PUBLIC_ROOTS=["made", "made/sub", "more"],
                    CHECKED="GENERATED")
        header, old = self.root / "made/b.h", self.file("made/old.h")
        self.assertEqual(self.compile("A", f". {header}\n.. {old}\n".encode()).returncode, 0)
        message = "made/old.h. B does not make it any more."
        self.assertIn(message, self.compile("A", f". {old}\n".encode()).message)
        self.file("a.cpp", "#include <old.h>\n")
        self.assertIn(message, "".join(self.audit("A")).replace(os.sep, "/"))
        inner = self.file("made/sub/old.h")
        self.assertIn("B does not make it any more.", self.compile("A", f". {inner}\n".encode()).message)
        # Another folder that B adds holds what others have put there.
        more = self.file("more/more.h")
        self.assertEqual(self.compile("A", f". {more}\n".encode()).returncode, 0)
        self.file("a.cpp", "#include <more.h>\n")
        self.assertEqual(self.audit("A"), [])
        self.target("C", PRIVATE_FILES="c.cpp")
        self.assertIn("requires a direct PRIVATE dependency on B",
                      self.compile("C", f". {more}\n".encode()).message)

    def test_reads_paths_without_symbolic_links(self):
        real = Path(self.file("real/a.h")).parent
        self.link("link", real)
        self.target("A", PRIVATE_FILES=["link/a.cpp", "link/a.h"], PROJECT_SOURCE_DIR="link",
                    PROJECT_BINARY_DIR="build")
        self.assertEqual(self.compile("A", f". {real / 'a.h'}\n".encode()).returncode, 0)
        result = self.compile("A", f". {self.file('real/b.h')}\n".encode())
        self.assertIn("link/b.h", result.message)

    def test_knows_a_header_behind_a_link_in_the_project(self):
        real = Path(self.file("net/include/net.h")).parent
        self.link("modules/net", real)
        self.target("Net", PUBLIC_HEADERS="modules/net/net.h", PUBLIC_ROOTS="modules/net")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="Net")
        self.assertEqual(self.compile("A", f". {real / 'net.h'}\n".encode()).returncode, 0)
        result = self.compile("A", f". {self.file('net/include/other.h')}\n".encode())
        self.assertIn("undeclared file", result.message)

    @unittest.skipUnless(os.name == "nt", "Only Windows runs these files with a shell")
    def test_runs_a_batch_file(self):
        self.target("A")
        check_inputs.Scan(self.map()).write_policy(str(self.root / "policy.txt"), "A")
        for name in "wrap.cmd", "wrap per.bat":
            self.file(name, "@echo [%~1] [%2] [%3]\n@exit /b 5\n")
            result = subprocess.run([*LAUNCHER, "policy.txt", "A", MSVC, str(self.root / name), "a b", "c", "d&e"],
                                    cwd=self.root, capture_output=True)
            self.assertEqual((result.returncode, result.stderr), (5, b""))
            self.assertIn(b'[a b] [c] ["d&e"]', result.stdout)


class ScanTest(Project):
    @unittest.skipIf(os.name == "nt", "norm() does this on Windows")
    def test_finds_a_file_by_another_case(self):
        declared = Path(self.file("Include/a.h"))
        other = self.root / "include"
        self.target("A", PUBLIC_HEADERS="Include/a.h", PUBLIC_ROOTS="Include")
        self.target("B", PRIVATE_FILES=self.file("b.cpp", '#include "a.h"\n'), HEADER_ROOT="include",
                    PRIVATE_ROOTS="include", PRIVATE_DEPS="A")
        if not other.exists():
            other.mkdir()
            (other / "a.h").touch()
            self.assertIn("undeclared file", "".join(self.audit("B")))
            (other / "a.h").unlink()
            (other / "a.h").symlink_to(declared)
        self.assertEqual(self.audit("B"), [])

    def test_leaves_standard_headers_alone(self):
        self.file("VERSION")
        self.file("a.cpp", "#include <version>\n#include <VERSION>\n#include <vector>\n")
        self.target("A", PRIVATE_FILES="a.cpp", SOURCE_ROOT=".")
        self.assertEqual(self.audit("A"), [])

    def test_explains_a_directory_without_declared_headers(self):
        self.file("Include/lib/a.h")
        self.file("a.cpp", "#include <lib/a.h>\n")
        self.target("A", PRIVATE_FILES="a.cpp", HEADER_ROOT="Include")
        self.assertIn("undeclared file", "".join(self.audit("A")))

    def test_one_of_several_plain_libraries_is_enough(self):
        self.file("packages/zlib.h")
        self.file("a.cpp", '#include "packages/zlib.h"\n')
        self.target("fmt", "plain", PUBLIC_ROOTS="packages")
        self.target("zlib", "plain", PUBLIC_ROOTS="packages")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="zlib")
        self.target("B", PRIVATE_FILES="a.cpp")
        self.assertEqual(self.audit("A"), [])
        self.assertIn("requires a direct PRIVATE dependency on fmt or zlib", "".join(self.audit("B")))

    def test_reads_include_lines(self):
        for text, expected in (
                ('// #include "x.h"\n/* #include "x.h"\n*/ #include "y.h"\nconst char* s = "/*"; \n#include "z.h"\n',
                 [(3, "y.h"), (5, "z.h")]),
                ('auto s = R"(\n#include "x.h"\n)";\nauto t = R"--(\n)"\n#include "x.h"\n)--";\n#include "y.h"\n',
                 [(8, "y.h")]),
                ("char q = '\"', r = '\\'';\n#include \"y.h\"\nint n = 1'000'000; /*\n#include \"x.h\" */\n",
                 [(2, "y.h")]),
                ("int n = 0x1'f; // '\n#include <y.h>\nauto c = u8'\"';\n#include <z.h>\n", [(2, "y.h"), (4, "z.h")]),
                ('#define LONG \\\n  one \\\n  two\n#include "y.h"\n// comment \\\n#include "x.h"\n#include "z.h"\n',
                 [(4, "y.h"), (7, "z.h")]),
                ('#define HEADER "y.h"\n# include HEADER\n#import <z.h>\n', [(2, "y.h"), (3, "z.h")])):
            self.assertEqual([(line, name) for line, _, name in check_inputs.includes(text)], expected, text)

    def test_follows_the_order_of_the_include_path(self):
        self.file("hoarder/config.h")
        self.target("Hoarder", PUBLIC_HEADERS="hoarder/own.h", HEADER_ROOT="hoarder", PUBLIC_ROOTS="hoarder")
        self.target("Settings", PUBLIC_HEADERS=self.file("settings/config.h"), PUBLIC_ROOTS="settings")
        self.target("User", PUBLIC_HEADERS="user.h", PUBLIC_DEPS=["Hoarder", "Settings"])
        self.file("a.cpp", "#include <config.h>\n")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Hoarder", "Settings"])
        self.target("B", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Settings", "Hoarder"])
        self.target("C", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["User", "Settings"])
        for target in "A", "C":
            problem = "".join(self.audit(target))
            self.assertIn("hoarder/config.h. Declare it in SOURCES of Hoarder. It takes the place of", problem)
            self.assertIn("settings/config.h of Settings.", problem)
        self.assertEqual(self.audit("B"), [])

    def test_names_a_file_in_the_place_of_a_standard_header(self):
        self.file("lib/version")
        self.file("a.cpp", "#include <vector>\n#include <version>\n")
        self.target("Lib", PUBLIC_HEADERS="lib/lib.h", HEADER_ROOT="lib", PUBLIC_ROOTS="lib")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="Lib")
        self.target("B", PRIVATE_FILES="a.cpp")
        problems = self.audit("A")
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], "a.cpp.2.*: error: A includes version: .*lib/version takes the place of the standard")
        self.assertEqual(self.audit("B"), [])

    def test_asks_which_of_two_files_is_meant(self):
        self.file("a.cpp", "#include <backend.h>\n")
        for name in "Here", "There":
            self.target(name, PUBLIC_HEADERS=self.file(f"{name}/backend.h"), PUBLIC_ROOTS=name)
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Here", "There"])
        # An expression chooses between these two.
        self.target("B", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Here", "There"], UNCERTAIN_DEPS="There")
        self.assertRegex("".join(self.audit("A")),
                         "ambiguous include, of .*Here/backend.h of Here or .*There/backend.h of There")
        self.assertEqual(self.audit("B"), [])
        # Nobody means the private header of another library.
        self.target("Hides", PUBLIC_HEADERS="hides/own.h", PRIVATE_FILES=self.file("hides/backend.h"), PUBLIC_ROOTS="hides")
        self.target("C", PRIVATE_FILES="a.cpp", PRIVATE_DEPS=["Here", "Hides"])
        self.assertEqual(self.audit("C"), [])

    def test_knows_the_code_of_other_platforms(self):
        self.file("a.cpp", "#ifdef _WIN32\n#include <windows_api.h>\n#endif\n")
        self.target("Api", PUBLIC_HEADERS=self.file("api/windows_api.h"), PUBLIC_ROOTS="api")
        self.target("A", PRIVATE_FILES="a.cpp", OTHER_DEPS="Api")
        self.target("B", PRIVATE_FILES="a.cpp")
        self.target("C", PRIVATE_FILES=self.file("c.cpp", '#include "c_windows.h"\n'),
                    OTHER_PRIVATE=self.file("c_windows.h"))
        self.target("D", PRIVATE_FILES=self.file("d.cpp", '#include "c_windows.h"\n'))
        self.assertEqual(self.audit("A"), [])
        self.assertIn("requires a direct PRIVATE dependency on Api", "".join(self.audit("B")))
        self.assertEqual(self.audit("C"), [])
        self.assertIn("private file", "".join(self.audit("D")))

    def test_offers_both_remedies_where_folders_meet(self):
        self.file("lib/stray.h")
        self.file("a.cpp", "#include <stray.h>\n")
        self.target("plain", "plain", PUBLIC_ROOTS="lib")
        self.target("Lib", PUBLIC_HEADERS="lib/lib.h", HEADER_ROOT="lib", PUBLIC_ROOTS="lib")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="Lib")
        self.assertIn("Declare it in SOURCES of Lib, or depend on plain.", "".join(self.audit("A")))

    def test_leaves_the_folders_of_a_plain_library_to_it(self):
        header = self.file("ui/backends/gl.h")
        self.file("a.cpp", "#include <backends/gl.h>\n")
        self.target("ui", "plain", PUBLIC_ROOTS="ui")
        self.target("A", PRIVATE_FILES="a.cpp", PRIVATE_DEPS="ui")
        for keys in {"PRIVATE_ROOTS": "ui/backends"}, {"PUBLIC_ROOTS": "ui/backends"}:
            self.target("Other", PRIVATE_FILES="other.cpp", **keys)
            self.assertEqual(self.audit("A"), [])
            self.assertEqual(self.compile("A", f". {header}\n".encode()).returncode, 0)
        self.target("Owner", PUBLIC_HEADERS="ui/backends/vk.h", HEADER_ROOT="ui/backends")
        self.assertIn("undeclared file", "".join(self.audit("A")))
        self.assertEqual(self.compile("A", f". {header}\n".encode()).returncode, 1)

    def test_reads_code_only(self):
        for name in "README.md", "app.ico", "config.h.in", "a.hlsl":
            self.target("A", PRIVATE_FILES=self.file(name, '#include "stray.h"\n'))
            self.file("stray.h")
            self.assertEqual(self.audit("A"), [], name)
        for name in "a.C", "a.cppm", "Dense", "a.tpp", "a.rc":
            self.target("A", PRIVATE_FILES=self.file(name, '#include "stray.h"\n'))
            self.assertEqual(len(self.audit("A")), 1, name)

    def test_reads_long_lines_in_no_time(self):
        start = time.monotonic()
        text = 'auto s = R"(' + "x" * 1_000_000 + ')";\n#include "a.h"\n'
        self.assertEqual([name for _, _, name in check_inputs.includes(text)], ["a.h"])
        self.assertLess(time.monotonic() - start, 5)

    def test_waits_for_a_header_that_nobody_offers(self):
        """Another target can offer it one day, and the check would pass or fail without a reason."""
        self.target("A", PRIVATE_FILES=self.file("a.cpp", "#include <tracy.h>\n#include <vector>\n"))
        self.target("B", PRIVATE_FILES=self.file("b.cpp", "#include <vector>\n"))
        for target, waits in ("A", True), ("B", False):
            scan = check_inputs.Scan(self.map())
            self.assertEqual(scan.audit(target), [])
            scan.write_policy(str(self.root / "policy.txt"), target)
            depfile = (self.root / "policy.txt.d").read_text(encoding="utf-8")
            self.assertEqual("map.txt" in depfile, waits, target)


if __name__ == "__main__":
    unittest.main()

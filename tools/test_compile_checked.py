"""Tests of the include checks that need no compiler and no CMake."""
import os
import subprocess
import sys
import tempfile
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

    def target(self, name, kind="target", **record):
        fields = dict.fromkeys(("SOURCE_DIR", "BINARY_DIR", "PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"), str(self.root))
        fields.update(dict.fromkeys(
            ("ALIAS", "HEADER_ROOT", "SOURCE_ROOT", "PUBLIC_HEADERS", "PRIVATE_FILES", "EXPORT_HEADER",
             "OTHER_PUBLIC", "OTHER_PRIVATE", "PUBLIC_ROOTS", "PRIVATE_ROOTS", "PUBLIC_DEPS",
             "PRIVATE_DEPS", "OTHER_DEPS"), ""))
        for key, value in record.items():
            entries = [value] if isinstance(value, str) else value
            if not key.endswith("DEPS"):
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
        return subprocess.run([*LAUNCHER, policy, target, mode, sys.executable, compiler, *arguments],
                              cwd=self.root, capture_output=True)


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


class ScanTest(Project):
    @unittest.skipIf(os.name == "nt", "norm() does this on Windows")
    def test_finds_a_file_by_another_case(self):
        declared = Path(self.file("Include/a.h"))
        other = self.root / "include"
        self.target("A", PUBLIC_HEADERS="Include/a.h", PUBLIC_ROOTS="Include")
        self.target("B", PRIVATE_FILES=self.file("b.cpp", '#include "a.h"\n'), HEADER_ROOT="include",
                    PRIVATE_DEPS="A")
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
        self.assertIn("dependency on the library that provides", "".join(self.audit("B")))

    def test_ignores_comments(self):
        text = '// #include "x.h"\n/* #include "x.h"\n*/ #include "y.h"\nconst char* s = "/*"; \n#include "z.h"\n'
        self.assertEqual([(line, name) for line, _, name in check_inputs.includes(text)], [(3, "y.h"), (5, "z.h")])


if __name__ == "__main__":
    unittest.main()

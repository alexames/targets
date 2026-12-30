"""Tests of the documentation: links, signatures, calls, messages, and the skill for coding agents."""
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from documents import REPOSITORY, blocks

DOCUMENTS = [REPOSITORY / name for name in ("README.md", "CHANGELOG.md", "CONTRIBUTING.md")]
DOCUMENTS += sorted((REPOSITORY / "docs").glob("*.md")) + sorted((REPOSITORY / "skills").rglob("*.md"))
API = REPOSITORY / "docs/API.md"
USAGE = REPOSITORY / "ports/targets/usage"

# Words of a signature that belong to the values.
VALUES = {"PUBLIC", "PRIVATE", "INTO", "ON", "OFF", "AUTO"}
# Arguments that a rule knows, but only to say that they are wrong, to do nothing, or because
# they are older names.
INTERNAL = {"TYPE", "HEADERS"}
NOT_FOR_LIBRARIES = INTERNAL | {"WORKING_DIRECTORY", "COMMAND_ARGUMENTS"}
NOT_FOR_PROGRAMS = INTERNAL | {
    "STATIC", "SHARED", "EXPORT_HEADER", "WINDOWS_EXPORT_ALL_SYMBOLS", "HEADER_DIR", "VERSION", "SOVERSION"}


def cmake(*definitions):
    command = [os.environ.get("CMAKE_COMMAND", "cmake"), f"-Drepo={REPOSITORY.as_posix()}", *definitions,
               "-P", str(REPOSITORY / "tests/published/rules.cmake")]
    with tempfile.TemporaryDirectory() as folder:
        return subprocess.run(command, cwd=folder, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)


def is_signature(code):
    return re.search(r"(?<!\w)<[a-z]|^ *\[", code, re.MULTILINE) is not None


def anchors(document):
    """The anchors that GitHub gives to the headings of a document."""
    text = re.sub(r"^```.*?^```$", "", document.read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL)
    found = set()
    for heading in re.findall(r"^#+ (.*)$", text, re.MULTILINE):
        slug = re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
        number = 1
        unique = slug
        while unique in found:
            unique = f"{slug}-{number}"
            number += 1
        found.add(unique)
    return found


def links(document):
    text = re.sub(r"^```.*?^```$|`[^`\n]*`", "", document.read_text(encoding="utf-8"),
                  flags=re.MULTILINE | re.DOTALL)
    return [link for link in re.findall(r"\]\(([^()\s]+)\)", text) if "://" not in link]


class Documents(unittest.TestCase):
    def test_versions_agree(self):
        text = (REPOSITORY / "cmake/TargetsVersion.cmake").read_text(encoding="utf-8")
        version = re.search(r'^set\(TARGETS_VERSION "(\d+[.]\d+[.]\d+)"\)', text, re.MULTILINE).group(1)
        minor = version.rpartition(".")[0]
        for manifest in ("vcpkg.json", "ports/targets/vcpkg.json"):
            with self.subTest(manifest=manifest):
                fields = json.loads((REPOSITORY / manifest).read_text(encoding="utf-8"))
                self.assertEqual(fields["version"], version)
        for name, text in (("CHANGELOG.md", f"## [{version}] - "),
                           ("docs/API.md", f"find_package(Targets {minor} CONFIG REQUIRED)"),
                           ("skills/targets-cmake/SKILL.md", f"This describes version {minor}.")):
            with self.subTest(document=name):
                self.assertIn(text, (REPOSITORY / name).read_text(encoding="utf-8"))

    def test_links_lead_somewhere(self):
        for document in DOCUMENTS:
            for link in links(document):
                with self.subTest(document=document.name, link=link):
                    path, _, anchor = link.partition("#")
                    target = (document.parent / path).resolve() if path else document
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))

    def test_installed_documents_link_to_installed_files(self):
        installed = {"README.md", "CHANGELOG.md", "LICENSE", "docs", "skills"}  # See the top CMakeLists.txt
        for document in DOCUMENTS:
            if document.relative_to(REPOSITORY).parts[0] not in installed:
                continue
            for link in links(document):
                target = (document.parent / link).resolve() if link[0] != "#" else document
                with self.subTest(document=document.name, link=link):
                    self.assertIn(target.relative_to(REPOSITORY).parts[0].partition("#")[0], installed)

    def test_signatures_list_every_argument(self):
        signatures = {}
        for _, language, code, _ in blocks(API):
            if language == "cmake" and is_signature(code):
                name = re.match(r"\w+", code)
                words = re.findall(r"\b[A-Z][A-Z_]+\b", re.sub(r"<[^<>]*>", "", code))
                signatures[name.group()] = set(words) - VALUES
        rules = sorted(signatures)
        self.assertGreater(len(rules), 20)
        result = cmake(f"-Drules={';'.join(rules)}")
        self.assertEqual(result.returncode, 0, result.stdout)
        accepted = {}
        for rule, words in re.findall(r"^(\w+)=(.*)$", result.stdout, re.MULTILINE):
            accepted[rule] = set(filter(None, words.split(";")))
        self.assertEqual(sorted(accepted), rules)
        signatures["cpp_test"] |= signatures["cpp_binary"]
        for rule in rules:
            internal = {"cpp_library": NOT_FOR_LIBRARIES, "cpp_binary": NOT_FOR_PROGRAMS,
                        "cpp_test": NOT_FOR_PROGRAMS, "flatbuffer_cpp_library": {"VERBOSE"}}.get(rule, set())
            with self.subTest(rule=rule):
                self.assertEqual(signatures[rule], accepted[rule] - internal)

    def test_reference_has_every_function(self):
        reference = API.read_text(encoding="utf-8")
        for module in (REPOSITORY / "cmake").rglob("*.cmake"):
            for name in re.findall(r"^(?:function|macro)\(([a-z]\w*)", module.read_text(encoding="utf-8"),
                                   re.MULTILINE):
                with self.subTest(function=name):
                    self.assertIn(f"{name}(", reference)

    def test_calls_have_known_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for document in [*DOCUMENTS, USAGE]:
                for line, language, code, _ in blocks(document):
                    if language == "cmake" and not is_signature(code):
                        files.append(pathlib.Path(folder, f"{document.name}-{line}.cmake"))
                        files[-1].write_text(code, encoding="utf-8")
            self.assertGreater(len(files), 40)
            result = cmake(f"-Dsnippets={';'.join(file.as_posix() for file in files)}")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_messages_exist(self):
        sources = ""
        for path in [*(REPOSITORY / "cmake").rglob("*.cmake"), *(REPOSITORY / "tools").glob("*.py")]:
            text = path.read_text(encoding="utf-8")
            # Join the parts of a text that spans several lines.
            text = re.sub(r'"\s*\n\s*f?"', "", text)
            sources += text.replace("{kind}", "PUBLIC dependency") + text.replace("{kind}", "PRIVATE dependency")
            sources += text.replace("{kind}", "dependency")
        checked = 0
        for document in DOCUMENTS:
            for table in re.findall(r"^\| (?:Message|Symptom) .*\n\|.*\n((?:\|.*\n)+)",
                                    document.read_text(encoding="utf-8"), re.MULTILINE):
                for row in table.splitlines():
                    message = row.split(" | ")[0]
                    if not re.match(r"\| (`|\.\.\.)", message):
                        continue
                    for phrase in re.findall(r"`([^`]+)`", message):
                        for part in phrase.split("..."):
                            with self.subTest(document=document.name, message=phrase):
                                # assertIn() would print all of the sources.
                                self.assertTrue(part.strip() in sources, part)
                                checked += 1
        self.assertGreater(checked, 30)


class Skills(unittest.TestCase):
    """The rules of https://agentskills.io/specification."""

    def test_format(self):
        skills = sorted((REPOSITORY / "skills").iterdir())
        self.assertTrue(skills)
        for skill in skills:
            with self.subTest(skill=skill.name):
                text = (skill / "SKILL.md").read_text(encoding="utf-8")
                header, body = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL).groups()
                fields = dict(line.split(": ", 1) for line in header.splitlines())
                self.assertLessEqual(set(fields), {"name", "description", "license", "compatibility"})
                self.assertEqual(fields["name"], skill.name)
                self.assertRegex(skill.name, r"^(?=.{1,64}$)[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertLessEqual(len(fields["description"]), 1024)
                # Without quotes, YAML would take these for its own.
                self.assertNotRegex(fields["description"], r": | #|^[\"'\[{>|*&!%@`]")
                self.assertLess(body.count("\n"), 500)

    def test_links_stay_inside(self):
        for skill in (REPOSITORY / "skills").iterdir():
            referred = set()
            for document in skill.rglob("*.md"):
                for link in links(document):
                    target = (document.parent / link.partition("#")[0]).resolve()
                    with self.subTest(document=document.name, link=link):
                        self.assertIn(skill.resolve(), target.parents)
                    if document.name == "SKILL.md":
                        referred.add(target)
            # Agents read what SKILL.md names, and nothing that only another file mentions.
            for document in skill.rglob("*.md"):
                if document.name != "SKILL.md":
                    self.assertIn(document.resolve(), referred)

    def test_plugin_has_the_skills(self):
        catalog = json.loads((REPOSITORY / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual([plugin["source"] for plugin in catalog["plugins"]], ["./"])
        readme = (REPOSITORY / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"claude plugin install {catalog['plugins'][0]['name']}@{catalog['name']}", readme)


if __name__ == "__main__":
    unittest.main()

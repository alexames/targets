"""Validate declared C++ include edges using the generated configuration map."""
import os
import re
import sys
from collections import defaultdict
from pathlib import Path


def norm(path):
    """Use the host filesystem's case conventions, including on Windows."""
    return os.path.normcase(os.path.normpath(path))


def values(record, key):
    return [s for s in record.get("TARGETS_" + key, "").split(";") if s]


def read_map(filename):
    """Load a generated map without executing any project-provided code."""
    records = {}
    for line in Path(filename).read_text(encoding="utf-8").splitlines():
        key, value = line.split("=", 1)
        if key == "target":
            current = records[value] = {}
        else:
            current[key] = value
    return records


class Inputs:
    def __init__(self, records):
        self.records = records
        self.owners = defaultdict(dict)
        self.names = defaultdict(set)
        self.aliases = {}
        self.views = {}
        self.spellings = defaultdict(set)
        for target, record in records.items():
            alias = record["TARGETS_ALIAS"]
            if alias:
                self.aliases[alias] = target
            for scope, key, root in (("PUBLIC", "PUBLIC_HEADERS", "HEADER_ROOT"),
                                     ("PRIVATE", "PRIVATE_FILES", "SOURCE_ROOT")):
                base = record["TARGETS_" + root]
                view = record["TARGETS_" + scope + "_VIEW"]
                for path in values(record, key):
                    path = norm(path)
                    self.owners[path][target] = scope
                    if base and path.startswith(norm(base) + os.sep):
                        name = os.path.relpath(path, norm(base))
                        self.names[name].add(path)
                        if view:
                            self.views[norm(os.path.join(view, name))] = path
            for path in values(record, "EXPORT_HEADER"):
                self.owners[norm(path)][target] = "PUBLIC"
                self.names[norm(os.path.basename(path))].add(norm(path))

        if sys.platform == "darwin":
            for path in (*self.owners, *self.views):
                self.spellings[path.casefold()].add(path)

    def canonical(self, path):
        # macOS supports both case-sensitive and case-insensitive volumes.
        if sys.platform == "darwin" and path not in self.views and path not in self.owners:
            for candidate in self.spellings.get(path.casefold(), ()):
                if os.path.isfile(candidate) and os.path.isfile(path) and os.path.samefile(path, candidate):
                    return candidate
        return path

    def deps(self, target, scope):
        return {self.aliases.get(d, d) for d in values(self.records[target], scope + "_DEPS")}

    def check(self, target, public, path):
        """Return a violation for a resolved edge, or None for a permitted one."""
        path = self.views.get(path, path)
        owners = self.owners.get(path, {})
        if not owners:
            return f"undeclared file {path}. Declare it in SOURCES."
        if target in owners:
            if public and owners[target] == "PRIVATE":
                return f"public header includes its own private file {path}"
            return None
        exposed = {t for t in owners if owners[t] == "PUBLIC"}
        if not exposed:
            return f"private file {path} belongs to {', '.join(sorted(owners))}"
        if exposed & self.deps(target, "PUBLIC"):
            return None
        if not public and exposed & self.deps(target, "PRIVATE"):
            return None
        scope = "PUBLIC" if public else "PRIVATE"
        labels = [self.records[t]["TARGETS_ALIAS"] or t for t in sorted(exposed)]
        return f"{path} requires a direct {scope} dependency on {' or '.join(labels)}"

    def resolve(self, target, source, quote, name):
        """Resolve adjacent quoted files before consulting declared include roots."""
        record = self.records[target]
        roots = []
        if quote == '"':
            roots.append(os.path.dirname(source))
        for key in ("HEADER_ROOT", "PUBLIC_ROOTS", "SOURCE_ROOT", "PRIVATE_ROOTS"):
            roots.extend(os.path.join(record["SOURCE_DIR"], r) for r in values(record, key))
        for root in roots:
            path = self.canonical(norm(os.path.join(root, name)))
            if path in self.owners or path in self.views:
                return path
            if os.path.isfile(path):
                # An explicitly supplied external SDK is an opaque dependency.
                if not any(path.startswith(norm(record[k]) + os.sep)
                           for k in ("SOURCE_DIR", "BINARY_DIR", "PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR")):
                    if not os.path.isabs(name) and ".." not in Path(name).parts:
                        continue
                return path
        candidates = self.names.get(norm(name), set())
        direct = self.deps(target, "PUBLIC") | self.deps(target, "PRIVATE") | {target}
        visible = [p for p in candidates if direct.intersection(self.owners[p])]
        if len(visible) > 1:
            raise ValueError(f"ambiguous include {name}: {', '.join(sorted(visible))}")
        if visible:
            return visible[0]
        if candidates:
            return sorted(candidates)[0]
        # Unresolved system and imported headers are left to the toolchain.
        return None

    def audit(self, target):
        record = self.records[target]
        errors = []
        for key in ("PUBLIC_HEADERS", "PRIVATE_FILES"):
            for source in values(record, key):
                if not os.path.isfile(source):
                    continue
                text = Path(source).read_text(encoding="utf-8-sig", errors="replace")
                for number, quote, name in includes(text):
                    try:
                        path = self.resolve(target, source, quote, name)
                        issue = path and self.check(target, key == "PUBLIC_HEADERS", path)
                    except ValueError as exc:
                        issue = str(exc)
                    if issue:
                        errors.append(f"{source}:{number}: {target} includes {name}: {issue}")
        return errors


DIRECTIVE = re.compile(r'^\s*#\s*(?:include|import|include_next)\s*([<"])([^">]+)[">]')
DEFINE = re.compile(r'^\s*#\s*define\s+(\w+)\s+([<"])([^">]+)[">]')
MACRO = re.compile(r'^\s*#\s*include\s+(\w+)\s*$')
COMMENTS = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.S)


def includes(text):
    """Keep line numbers when removing comments, including multiline blocks."""
    def clean(match):
        token = match.group()
        return token if token.startswith('"') else ' ' + '\n' * token.count('\n')

    text = COMMENTS.sub(clean, text.replace("\\\n", ""))
    definitions = defaultdict(set)
    for line, directive in enumerate(text.splitlines(), 1):
        definition = DEFINE.match(directive)
        if definition:
            definitions[definition[1]].add((definition[2], definition[3]))
        macro = MACRO.match(directive)
        if macro:
            for quote, name in sorted(definitions[macro[1]]):
                yield line, quote, name
        match = DIRECTIVE.match(directive)
        if match:
            yield line, *match.groups()


def compile_checked(policy, target, mode, command):
    """Validate the actual include stack, preserving Ninja's dependency stream."""
    import subprocess

    msvc = mode.startswith("msvc:")
    prefix = (mode[5:] or "Note: including file: ").encode()
    if not msvc:
        command.append("-H")
    process = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    roots = tuple(norm(policy.records[target][k]) + os.sep
                  for k in ("PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"))
    problems = set()
    stack = []
    for stream, data in ((sys.stdout.buffer, process.stdout), (sys.stderr.buffer, process.stderr)):
        for line in data.splitlines(keepends=True):
            if msvc:
                stream.write(line)
                if not line.startswith(prefix):
                    continue
                rest = line[len(prefix):]
                level = len(rest) - len(rest.lstrip())
                raw = rest.strip()
            else:
                match = re.match(rb"^(\.+) (.+)", line)
                if not match:
                    stream.write(line)
                    continue
                level = len(match.group(1)) - 1
                raw = match.group(2).strip()
            path = policy.canonical(norm(os.path.abspath(os.fsdecode(raw))))
            path = policy.views.get(path, path)
            del stack[level:]
            parent = stack[-1] if stack else None
            stack.append(path)
            owner = target
            public = False
            if parent:
                owners = policy.owners.get(parent)
                if not owners:
                    continue  # Inside an external library.
                owner = target if target in owners else next(iter(owners))
                public = owners[owner] == "PUBLIC"
            if path not in policy.owners:
                if not path.startswith(roots):
                    continue
                relative = Path(os.path.relpath(path, next(r for r in roots if path.startswith(r))))
                if any(p in ("_deps", "vcpkg_installed", "CMakeFiles") for p in relative.parts):
                    continue
            issue = policy.check(owner, public, path)
            if issue:
                problems.add(f"{parent or target}: {owner}: {issue}")
    if process.returncode:
        sys.exit(process.returncode)
    return sorted(problems)


if __name__ == "__main__":
    policy = Inputs(read_map(sys.argv[1]))
    if len(sys.argv) > 3:
        problems = compile_checked(policy, sys.argv[2], sys.argv[3], sys.argv[4:])
    elif len(sys.argv) == 3:
        problems = policy.audit(sys.argv[2])
    else:
        problems = [issue for target in policy.records for issue in policy.audit(target)]
    if problems:
        sys.exit("Targets include violations:\n" + "\n".join(problems))

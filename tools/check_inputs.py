"""Check that the files each target declares include only what the target may include.

  check_inputs.py <map>                    check every target
  check_inputs.py <map> <target> <policy>  check one target, then write the policy that
                                           compile_checked.py applies to its compiles

This reads the files and runs no compiler. It sees an include line whatever #if surrounds it,
and misses one that needs a macro from another file.
"""
import functools
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compile_checked import Policy, norm, values  # noqa: E402


class Inputs(Policy):
    """The map of the whole project, which can also explain a violation."""

    def __init__(self, filename):
        super().__init__(filename)
        self.other = {}  # Files declared for other platforms, owned as in self.owners
        for target, record in self.records.items():
            for scope in ("PRIVATE", "PUBLIC"):
                for path in values(record, "OTHER_" + scope):
                    self.other.setdefault(norm(path), {})[target] = scope
        self.spellings = {}
        if os.name != "nt":
            for path in self.owners:
                self.spellings.setdefault(path.casefold(), []).append(path)

    def canonical(self, path):
        # macOS has volumes that ignore case, and so do the Windows drives in WSL. norm() does not
        # know which one a path is on.
        if self.spellings and path not in self.owners:
            for candidate in self.spellings.get(path.casefold(), ()):
                if os.path.isfile(candidate) and os.path.isfile(path) and os.path.samefile(path, candidate):
                    return candidate
        return path

    def unowned(self, target, public, path):
        if path in self.other:
            return f"{path} is declared for another platform. Declare it in SOURCES for this one."
        libraries, folder = self.libraries(path)
        if libraries:
            return self.missing(target, public, path, libraries[0] if len(libraries) == 1 else
                                f"the library that provides {folder}")
        return super().unowned(target, public, path)

    def libraries(self, path):
        """The plain CMake libraries that provide a file, unless a rule's directory is closer."""
        longest = self.closest(path, self.records.values())
        found = []
        for name, record in self.plain.items():
            length = self.closest(path, (record,))
            if length > longest:
                longest, found = length, [name]
            elif found and length == longest:
                found.append(name)
        return found, path[:longest]


class Scan(Inputs):
    """Resolves and judges include lines, which may belong to another platform."""

    def __init__(self, filename):
        super().__init__(filename)
        self.names = {}  # Name that consumers write -> public headers
        for record in self.records.values():
            base = norm(record["HEADER_ROOT"]) + os.sep if record["HEADER_ROOT"] else None
            for path in map(norm, values(record, "PUBLIC_HEADERS")):
                if base and path.startswith(base):
                    self.names.setdefault(path[len(base):], set()).add(path)
            for path in map(norm, values(record, "EXPORT_HEADER")):
                self.names.setdefault(os.path.basename(path), set()).add(path)

    def deps(self, target, public):
        return super().deps(target, public) + values(self.records[target], "OTHER_DEPS")

    def check(self, target, public, path):
        if path not in self.owners and path in self.other:
            return self.judge(target, public, path, self.other[path])
        return super().check(target, public, path)

    def unowned(self, target, public, path):
        if self.provided(target, path):
            return None
        if any(library in self.reach(target, public) for library in self.libraries(path)[0]):
            return None
        return super().unowned(target, public, path)

    @functools.lru_cache(maxsize=None)
    def reach(self, target, public):
        """The targets whose headers are on the include path of target, or of its consumers."""
        queue = self.deps(target, public)
        found = {}
        while queue:
            name = queue.pop()
            if name not in found and name != target:
                found[name] = None
                queue += values(self.records.get(name) or self.plain.get(name) or {}, "PUBLIC_DEPS")
        return found

    @functools.lru_cache(maxsize=None)
    def listing(self, root):
        try:
            return {entry.casefold() for entry in os.listdir(root)}
        except OSError:
            return set()

    def find(self, target, public, source, quoted, name):
        """Return the file an include line names, or None when only the toolchain can tell."""
        name = norm(name)
        beside = quoted and self.probe(target, os.path.dirname(source), name)
        # A directory without declared headers is not on the include path. Search it as well, to
        # explain why the compiler finds no file there, unless <name> may be a standard header.
        return beside or self.search(target, public, name, quoted or os.sep in name)

    def probe(self, target, root, name):
        path = self.canonical(norm(os.path.join(root, name)))
        if path in self.owners or path in self.other:
            return path
        # A header of an external SDK is the toolchain's business, unless a path leads there.
        explicit = os.path.isabs(name) or os.pardir in name.split(os.sep)
        if (explicit or path.startswith(self.project(target))) and os.path.isfile(path):
            return path
        return None

    @functools.lru_cache(maxsize=None)
    def search(self, target, public, name, everywhere):
        """Look a name up in the include directories of a target and its dependencies."""
        def folders(owner, *keys):
            return [root for key in keys for root in values(self.records.get(owner, {}), key)]

        roots = folders(target, "PUBLIC_ROOTS", "PRIVATE_ROOTS")
        if everywhere:
            roots += folders(target, "HEADER_ROOT", "SOURCE_ROOT")
        for root in roots:
            path = self.probe(target, root, name)
            if path:
                return path
        candidates = self.names.get(name, ())
        direct = {target, *self.deps(target, False)}
        visible = sorted(path for path in candidates if direct.intersection(self.owners[path]))
        if len(visible) > 1:
            raise ValueError(f"ambiguous include {name}: {', '.join(visible)}")
        if visible:
            return visible[0]
        # The include directories of a dependency also hold files that it does not declare.
        found = None
        first = name.split(os.sep)[0].casefold()
        for dep in self.reach(target, False):
            for root in folders(dep, "PUBLIC_ROOTS", *["HEADER_ROOT"] * everywhere):
                if first in self.listing(root) or first == os.pardir:
                    path = self.probe(dep, root, name)
                    if path and not self.check(target, public, path):
                        return path
                    found = found or path
        return found or min(candidates, default=None)

    def audit(self, target):
        """List the include lines of a target's files that it may not write."""
        errors = []
        for public, key in ((True, "PUBLIC_HEADERS"), (False, "PRIVATE_FILES")):
            for source in values(self.records[target], key):
                if not os.path.isfile(source):
                    continue
                with open(source, encoding="utf-8-sig", errors="replace") as file:
                    text = file.read()
                for number, quoted, name in includes(text):
                    try:
                        path = self.find(target, public, source, quoted, name)
                        issue = path and self.check(target, public, path)
                    except ValueError as error:
                        issue = str(error)
                    if issue:
                        errors.append(f"{source}:{number}: {target} includes {name}: {issue}")
        return errors

    def write_policy(self, filename, target):
        """Write the records that the compiles of one target need, with every path normalized."""
        def field(record, key):
            return f"{key}={';'.join(map(norm, values(record, key)))}"

        reachable = [target, *(name for name in self.reach(target, False) if name in self.records)]
        lines = [f"map={os.path.abspath(self.map)}"]
        for name in reachable:
            record = self.records[name]
            lines += [f"target={name}", f"PUBLIC_DEPS={record['PUBLIC_DEPS']}"]
            keys = ["PUBLIC_HEADERS", "EXPORT_HEADER", "HEADER_ROOT", "SOURCE_ROOT", "PUBLIC_ROOTS"]
            if name == target:
                lines.append(f"PRIVATE_DEPS={record['PRIVATE_DEPS']}")
                lines.append(f"TYPE={record.get('TYPE', '')}")
                keys += ["PRIVATE_FILES", "PRIVATE_ROOTS", "PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"]
            lines += [field(record, key) for key in keys]
        # A plain library may offer a directory that holds the files of unrelated rules.
        shared = tuple(norm(root) + os.sep for record in self.plain.values()
                       for root in values(record, "PUBLIC_ROOTS"))
        nested = {norm(root) for name, record in self.records.items() if name not in reachable
                  for key in ("HEADER_ROOT", "SOURCE_ROOT") for root in values(record, key)
                  if (norm(root) + os.sep).startswith(shared)} if shared else ()
        lines += ["target=", f"PUBLIC_ROOTS={';'.join(sorted(nested))}"]
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        with open(filename + ".tmp", "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            file.write("\n".join(lines) + "\n")
        os.replace(filename + ".tmp", filename)


DIRECTIVE = re.compile(r'^\s*#\s*(?:include|import|include_next)\s*([<"])([^">]+)[">]')
DEFINE = re.compile(r'^\s*#\s*define\s+(\w+)\s+([<"])([^">]+)[">]')
MACRO = re.compile(r'^\s*#\s*include\s+(\w+)\s*$')
COMMENTS = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.S)


def includes(text):
    """Yield (line, quoted, name) for each include line outside comments."""
    def clean(match):
        token = match.group()
        return token if token.startswith('"') else ' ' + '\n' * token.count('\n')

    text = COMMENTS.sub(clean, text.replace("\\\n", ""))
    definitions = {}
    for line, directive in enumerate(text.splitlines(), 1):
        if "#" not in directive:
            continue
        definition = DEFINE.match(directive)
        if definition:
            definitions.setdefault(definition[1], set()).add((definition[2] == '"', definition[3]))
        macro = MACRO.match(directive)
        if macro:
            for quoted, name in sorted(definitions.get(macro[1], ())):
                yield line, quoted, name
        match = DIRECTIVE.match(directive)
        if match:
            yield line, match[1] == '"', match[2]


def main(filename, target=None, policy=None):
    scan = Scan(filename)
    problems = [issue for name in ([target] if target else scan.records) for issue in scan.audit(name)]
    if problems:
        return "Targets include violations:\n" + "\n".join(problems)
    if policy:
        scan.write_policy(policy, target)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

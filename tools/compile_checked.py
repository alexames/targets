"""Run one compile and reject includes that its target does not declare.

  compile_checked.py <policy> <target> <mode> <command>...

This starts once per compile, so it imports only os and sys. <policy> is what check_inputs.py
wrote for the target: its own record and those of the targets whose headers it can reach. An
include that the policy does not allow is judged again by the map of the whole project, which
either names the problem or clears it.

An error of the compiler gets an explanation if a file of the project took the place of a standard
header.
"""
import os
import sys

# Package managers put files here that no rule declares, whatever include path reaches them.
PACKAGES = tuple(os.path.normcase(name) for name in ("_deps", "vcpkg_installed"))
# CMake writes precompiled headers and unity sources here, on behalf of the target compiled. The
# second name comes with CMAKE_INTERMEDIATE_DIR_STRATEGY=SHORT.
CMAKE_FILES = (os.path.normcase("CMakeFiles"), ".o")
# The folders of a rule, whose files it has to declare. INCLUDES can name those of others.
HOMES = ("HEADER_ROOT", "SOURCE_ROOT")


def norm(path):
    """Use the host filesystem's case conventions, including on Windows."""
    return os.path.normcase(os.path.normpath(path))


def values(record, key):
    return [value for value in record.get(key, "").split(";") if value]


class Policy:
    """Who declares each file, and which targets each target may include.

    The records describe the targets of the rules. The plain ones are the other libraries, whose
    include directories stand for the files that they provide.
    """

    def __init__(self, filename, clean=norm):
        self.records = {}
        self.plain = {}
        self.clean = clean
        self.header = record = {}
        with open(filename, encoding="utf-8", errors="surrogateescape") as lines:
            for line in lines:
                key, _, value = line.rstrip("\n").partition("=")
                if key == "target":
                    record = self.records[value] = {}
                elif key == "plain":
                    record = self.plain[value] = {}
                else:
                    record[key] = value
        self.map = self.header.get("map", filename)
        self.owners = {}
        for target, record in self.records.items():
            for scope, key in (("PRIVATE", "PRIVATE_FILES"), ("PUBLIC", "PUBLIC_HEADERS"),
                               ("PUBLIC", "EXPORT_HEADER")):
                if record.get("TYPE") == "EXECUTABLE":
                    scope = "PRIVATE"  # Nothing links a program, whichever list its header is in.
                for path in values(record, key):
                    self.owners.setdefault(clean(path), {})[target] = scope

    def canonical(self, path):
        return path

    def show(self, path):
        return path

    def project(self, target):
        """The source and build directory of the project that declares a target."""
        record = self.records[target]
        return tuple(self.clean(record[key]) + os.sep
                     for key in ("PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"))

    def links(self, target, public):
        """The direct dependencies of a target, or of its consumers."""
        found = values(self.records[target], "PUBLIC_DEPS")
        return found if public else values(self.records[target], "PRIVATE_DEPS") + found

    def allowed(self, target, public):
        """The targets whose headers a file may include."""
        return self.links(target, public)

    def check(self, target, public, path):
        """Return why target may not include a file, or None when it may."""
        owners = self.owners.get(path)
        return self.judge(target, public, path, owners) if owners else self.unowned(target, public, path)

    def judge(self, target, public, path, owners):
        if target in owners:
            if public and owners[target] == "PRIVATE":
                return f"public header includes its own private file {self.show(path)}"
            return None
        exposed = [owner for owner in owners if owners[owner] == "PUBLIC"]
        if not exposed:
            return f"private file {self.show(path)} belongs to {', '.join(sorted(owners))}"
        if not set(exposed).isdisjoint(self.allowed(target, public)):
            return None
        return self.missing(target, public, path, " or ".join(map(self.label, sorted(exposed))))

    def label(self, target):
        return self.records.get(target, {}).get("ALIAS") or target

    def missing(self, target, public, path, label):
        kind = "PUBLIC dependency" if public else "PRIVATE dependency"
        if self.records[target].get("TYPE") == "EXECUTABLE":
            kind = "dependency"
        return f"{self.show(path)} requires a direct {kind} on {label}"

    def unowned(self, target, public, path):
        """Return why target may not include a file that no rule declares, or None when it may."""
        if self.provided(target, path):
            return None
        length = self.closest(path, self.plain.values())
        if length and length >= self.closest(path, self.records.values(), HOMES):
            return None
        return f"undeclared file {self.show(path)}"

    def folders(self, target, path):
        """The names of the folders between the project of a target and a file."""
        inner = next((path[len(root):] for root in self.project(target) if path.startswith(root)), "")
        return inner.split(os.sep)[:-1]

    def generated(self, target, path):
        """Whether CMake wrote a file on behalf of a target, whose own includes are in it."""
        folder = self.records[target].get("AUTOGEN_DIR")
        if folder and path.startswith(self.clean(folder) + os.sep):
            return True
        names = (*CMAKE_FILES, os.path.normcase(f"{target}_autogen"))
        return any(name in names for name in self.folders(target, path))

    def provided(self, target, path):
        """Whether CMake or a package manager put a file below the project."""
        return self.generated(target, path) or any(
            name in PACKAGES for name in self.folders(target, path))

    def closest(self, path, records, keys=(*HOMES, "PUBLIC_ROOTS", "PRIVATE_ROOTS")):
        """The length of the longest include directory of any record that holds a file."""
        longest = 0
        for record in records:
            for key in keys:
                for root in values(record, key):
                    root = self.clean(root)
                    if len(root) > longest and path.startswith(root + os.sep):
                        longest = len(root)
        return longest


def quote(argument, special=""):
    """Quote one argument as the Microsoft C runtime reads a command line."""
    if argument and not any(character in argument for character in ' \t"' + special):
        return argument
    result, slashes = '"', 0
    for character in argument:
        if character == "\\":
            slashes += 1
            continue
        result += "\\" * (slashes * 2 + 1 if character == '"' else slashes) + character
        slashes = 0
    return result + "\\" * (slashes * 2) + '"'


def spawn(command):
    """Start a program on Windows, where the standard streams are inherited."""
    program = command[0]
    if not os.path.dirname(program):
        import shutil  # spawnv does not search PATH.
        program = shutil.which(program) or program
    if program.lower().endswith((".bat", ".cmd")):
        # Windows runs these with the shell, which removes the outer quotes of what follows /c.
        line = " ".join(quote(item, "&|<>^()") for item in command)
        return os.spawnv(os.P_NOWAIT, os.environ["COMSPEC"], ["cmd.exe", "/d", "/s", "/c", f'"{line}"'])
    return os.spawnv(os.P_NOWAIT, program, [quote(item) for item in command])


def run(command, descriptor):
    """Run a command, and return its exit status and what it wrote to one descriptor."""
    read, write = os.pipe()
    try:
        if os.name == "nt":
            saved = os.dup(descriptor)
            os.dup2(write, descriptor)
            try:
                child = spawn(command)
            finally:
                os.dup2(saved, descriptor)
                os.close(saved)
        else:
            child = os.posix_spawnp(command[0], command, os.environ,
                                    file_actions=[(os.POSIX_SPAWN_DUP2, write, descriptor)])
    except OSError as error:
        sys.exit(f"Targets: cannot run {command[0]}: {error.strerror}")
    finally:
        os.close(write)
    chunks = []
    while True:
        chunk = os.read(read, 1 << 16)
        if not chunk:
            break
        chunks.append(chunk)
    os.close(read)
    status = os.waitpid(child, 0)[1]
    if os.name != "nt" and os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status), b"".join(chunks)
    return status >> 8, b"".join(chunks)


def decode(name):
    """Decode a path from compiler output, which cl writes in the console's code page."""
    try:
        return name.decode()
    except UnicodeDecodeError:
        return name.decode("oem", "replace") if os.name == "nt" else os.fsdecode(name)


def trace(policy, target, mode, output):
    """Split compiler output into the text to print and (includer, file) pairs.

    The files are those of the project. The includer is empty for the file that is compiled, and
    None for one outside of the project. Such a file has a pair only for what a rule does not offer.
    """
    msvc = mode.startswith("msvc:")
    prefix = mode[5:] or "Note: including file: "
    prefixes = {prefix.encode(), prefix.encode("oem", "replace")} if os.name == "nt" else {prefix.encode()}
    project = policy.project(target)
    real = [entry.split("|") for entry in values(policy.records[target], "REAL_DIRS")]
    known = {}  # Path as the compiler spells it -> path, or None outside the project
    lines = []
    edges = {}
    stack = []
    for line in output.splitlines(keepends=True):
        if msvc:
            lines.append(line)
            name = next((line[len(start):] for start in prefixes if line.startswith(start)), None)
            if name is None:
                continue
            level = len(name) - len(name.lstrip())
        else:
            level = line.find(b" ") - 1
            if level < 0 or line[:level + 1].strip(b"."):
                if not line.rstrip().endswith(b".gch"):  # GCC also lists precompiled headers.
                    lines.append(line)
                continue
            name = line[level + 2:]
        name = name.strip()
        if name not in known:
            path = norm(os.path.abspath(decode(name)))
            for resolved, spelled in real:
                if path.startswith(resolved):
                    path = spelled + path[len(resolved):]
                    break
            known[name] = path if path in policy.owners or path.startswith(project) else None
        path = known[name]
        del stack[level:]
        includer = stack[-1] if stack else ""
        stack.append(path)
        if path is None:
            continue
        if includer is None:
            owners = policy.owners.get(path, {})
            if target in owners or "PUBLIC" in owners.values():
                continue
        edges[includer, path] = None
    if not msvc:
        # GCC ends its trace with a heading and the files that lack an include guard. Those of a
        # precompiled header are only there.
        end = len(lines)
        while end and (lines[end - 1].strip() in known or os.path.isfile(lines[end - 1].strip())):
            end -= 1
        if end < len(lines):
            del lines[max(end - 1, 0):]
    return b"".join(lines), list(edges)


def split(text):
    """The arguments in a response file. A backslash separates folders, unless a quote follows."""
    import re
    return [re.sub(r'\\?"', lambda quote: quote[0][1:], word)
            for word in re.findall(r'(?:\\"|"(?:\\"|[^"])*(?:"|$)|[^\s"])+', text)]


def expand(command):
    """The arguments of a compile command, with those in response files."""
    arguments = []
    for argument in command:
        if argument.startswith("@") and os.path.isfile(argument[1:]):
            with open(argument[1:], encoding="utf-8-sig", errors="replace") as file:
                arguments += split(file.read())
        else:
            arguments.append(argument)
    return arguments


def include_dirs(command):
    """The include directories that a compile command names."""
    flags = ("-isystem", "-iquote", "-idirafter", "-imsvc", "-external:I", "-I")
    flags += ("/external:I", "/I") if os.name == "nt" else ("-iframework", "-F")
    arguments = expand(command)
    dirs = []
    for index, argument in enumerate(arguments):
        for flag in flags:
            if argument.startswith(flag):
                name = argument[len(flag):] or "".join(arguments[index + 1:index + 2])
                dirs.append(norm(os.path.abspath(name)))
                break
    return dirs


def violations(policy, target, edges, command):
    """Return an (includer, file, target, problem) for each include that a compile may not have."""
    problems = {}
    dirs = None
    for includer, path in edges:
        path = policy.canonical(path)
        if includer is None:
            if path in policy.owners or policy.unowned(target, False, path):
                problems[None, path, target, "hides a standard header"] = None
            continue
        includer = policy.canonical(includer)
        owners = policy.owners.get(includer, {})
        generated = policy.generated(target, includer)
        if generated and "PUBLIC" in policy.owners.get(path, {}).values():
            continue  # A library can ask those who link it to precompile its headers.
        if not includer or target in owners or generated:
            owners = {target: owners.get(target)}
        elif any(policy.records[owner].get("CHECKED") == "FALSE" for owner in owners):
            continue
        # The scan judges every target that declares the includer. Here, one that may include
        # the file is enough, because the compile does not show which of them it went through.
        # A file that no rule declares may include anything.
        issues = [(owner, policy.check(owner, owners[owner] == "PUBLIC", path)) for owner in owners]
        if not issues or not all(issue for _, issue in issues):
            continue
        if path not in policy.owners:
            # The map does not know every directory that a plain library adds. The closest one
            # decides, so one that covers the whole project hides no undeclared file.
            if dirs is None:
                dirs = include_dirs(command)
            closest = max((len(root) for root in dirs if path.startswith(root + os.sep)), default=0)
            if closest > policy.closest(path, policy.records.values()):
                continue
        problems[(includer, path, *issues[0])] = None
    return list(problems)


def main(filename, target, mode, *command):
    try:
        policy = Policy(filename, clean=str)
    except FileNotFoundError:
        return f"Targets: {filename} is missing. Build the target _check_inputs_{target} first."
    msvc = mode.startswith("msvc:")
    status, output = run(command if msvc else (*command, "-H"), 1 if msvc else 2)
    text, edges = trace(policy, target, mode, output)
    stream = sys.stdout if msvc else sys.stderr
    stream.buffer.write(text)
    stream.flush()
    if status:  # Whatever else is wrong can wait.
        edges = [edge for edge in edges if edge[0] is None]
    if violations(policy, target, edges, command):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from check_inputs import explain
        problems = explain(policy.map, target, edges, command)
        if problems:
            sys.stderr.write("Targets include violations:\n" + "\n".join(problems) + "\n")
            return status or 1
    return status


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)

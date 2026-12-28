"""Run one compile and reject includes that its target does not declare.

  compile_checked.py <policy> <target> <mode> <command>...

This starts once per compile, so it imports only os and sys. <policy> is what check_inputs.py
wrote for the target: its own record and those of the targets whose headers it can reach. An
include that the policy does not allow is judged again by the map of the whole project, which
either names the problem or clears it.
"""
import os
import sys

# Package managers put files here that no rule declares, whatever include path reaches them.
PACKAGES = tuple(os.path.normcase(name) for name in ("_deps", "vcpkg_installed"))
# CMake writes precompiled headers and unity sources here, on behalf of the target compiled.
CMAKE_FILES = os.path.normcase("CMakeFiles")


def norm(path):
    """Use the host filesystem's case conventions, including on Windows."""
    return os.path.normcase(os.path.normpath(path))


def values(record, key):
    return [value for value in record.get(key, "").split(";") if value]


class Policy:
    """Who declares each file, and which targets each target may include."""

    def __init__(self, filename, clean=norm):
        self.records = {}
        self.plain = {}
        self.clean = clean
        header = record = {}
        with open(filename, encoding="utf-8", errors="surrogateescape") as lines:
            for line in lines:
                key, _, value = line.rstrip("\n").partition("=")
                if key == "target":
                    record = self.records[value] = {}
                elif key == "plain":
                    record = self.plain[value] = {}
                else:
                    record[key] = value
        self.map = header.get("map", filename)
        self.owners = {}
        for target, record in self.records.items():
            for scope, key in (("PRIVATE", "PRIVATE_FILES"), ("PUBLIC", "PUBLIC_HEADERS"),
                               ("PUBLIC", "EXPORT_HEADER")):
                for path in values(record, key):
                    self.owners.setdefault(clean(path), {})[target] = scope

    def canonical(self, path):
        return path

    def project(self, target):
        """The source and build directory of the project that declares a target."""
        record = self.records[target]
        return tuple(self.clean(record[key]) + os.sep
                     for key in ("PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"))

    def deps(self, target, public):
        found = values(self.records[target], "PUBLIC_DEPS")
        return found if public else found + values(self.records[target], "PRIVATE_DEPS")

    def check(self, target, public, path):
        """Return why target may not include a file, or None when it may."""
        owners = self.owners.get(path)
        return self.judge(target, public, path, owners) if owners else self.unowned(target, public, path)

    def judge(self, target, public, path, owners):
        if target in owners:
            if public and owners[target] == "PRIVATE":
                return f"public header includes its own private file {path}"
            return None
        exposed = [owner for owner in owners if owners[owner] == "PUBLIC"]
        if not exposed:
            return f"private file {path} belongs to {', '.join(sorted(owners))}"
        if not set(exposed).isdisjoint(self.deps(target, public)):
            return None
        labels = [self.records[owner].get("ALIAS") or owner for owner in sorted(exposed)]
        return self.missing(target, public, path, " or ".join(labels))

    def missing(self, target, public, path, label):
        kind = "PUBLIC dependency" if public else "PRIVATE dependency"
        if self.records[target].get("TYPE") == "EXECUTABLE":
            kind = "dependency"
        return f"{path} requires a direct {kind} on {label}"

    def unowned(self, target, public, path):
        return f"undeclared file {path}. Declare it in SOURCES."

    def provided(self, target, path):
        """Whether CMake or a package manager put a file below the project."""
        for root in self.project(target):
            if path.startswith(root):
                folders = path[len(root):].split(os.sep)[:-1]
                return CMAKE_FILES in folders or any(name in folders for name in PACKAGES)
        return False

    def closest(self, path, records):
        """The length of the longest include directory of any record that holds a file."""
        longest = 0
        for record in records:
            for key in ("HEADER_ROOT", "SOURCE_ROOT", "PUBLIC_ROOTS", "PRIVATE_ROOTS"):
                for root in values(record, key):
                    root = self.clean(root)
                    if len(root) > longest and path.startswith(root + os.sep):
                        longest = len(root)
        return longest


def quote(argument):
    """Quote one argument the way the Microsoft C runtime reads a command line."""
    if argument and not any(character in argument for character in ' \t"'):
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
    program, arguments = command[0], [quote(item) for item in command]
    if not os.path.dirname(program):
        import shutil  # spawnv does not search PATH.
        program = shutil.which(program) or program
    return os.spawnv(os.P_NOWAIT, program, arguments)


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
    """Split compiler output into the text to print and the project's (includer, file) pairs."""
    msvc = mode.startswith("msvc:")
    prefix = mode[5:] or "Note: including file: "
    prefixes = {prefix.encode(), prefix.encode("oem", "replace")} if os.name == "nt" else {prefix.encode()}
    project = policy.project(target)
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
            known[name] = path if path in policy.owners or path.startswith(project) else None
        path = known[name]
        del stack[level:]
        includer = stack[-1] if stack else ""
        stack.append(path)
        if path is not None and includer is not None:
            edges[includer, path] = None
    if not msvc:
        # GCC ends its trace with a heading and the files that lack an include guard.
        for index, line in enumerate(lines):
            if line.strip() in known:
                lines[index] = b""
                if index and lines[index - 1]:
                    lines[index - 1] = b""
    return b"".join(lines), list(edges)


def include_dirs(command):
    """The include directories that a compile command names."""
    flags = ("-isystem", "-iquote", "-idirafter", "-imsvc", "-external:I", "-I")
    if os.name == "nt":
        flags += ("/external:I", "/I")
    arguments = []
    for argument in command:
        if argument.startswith("@") and os.path.isfile(argument[1:]):
            import shlex
            with open(argument[1:], encoding="utf-8-sig", errors="replace") as file:
                arguments += shlex.split(file.read().replace("\\", "/"))
        else:
            arguments.append(argument)
    dirs = []
    for index, argument in enumerate(arguments):
        for flag in flags:
            if argument.startswith(flag):
                name = argument[len(flag):] or "".join(arguments[index + 1:index + 2])
                dirs.append(norm(os.path.abspath(name)))
                break
    return dirs


def violations(policy, target, edges, command):
    """Judge the includes of one compile."""
    problems = set()
    dirs = None
    for includer, path in edges:
        includer, path = policy.canonical(includer), policy.canonical(path)
        owners = policy.owners.get(includer, {})
        if not includer or target in owners or CMAKE_FILES in includer.split(os.sep):
            owners = {target: owners.get(target)}
        elif not owners:
            continue  # Inside a file that no rule declares.
        if path not in policy.owners:
            if policy.provided(target, path):
                continue
            # A plain CMake target or a package can provide the file. The closest include
            # directory decides, so one that covers the whole project hides no undeclared file.
            if dirs is None:
                dirs = include_dirs(command)
            closest = max((len(root) for root in dirs if path.startswith(root + os.sep)), default=0)
            if closest > policy.closest(path, policy.records.values()):
                continue
        # The scan judges every target that declares the includer. Here, one that may include
        # the file is enough, because the compile does not show which of them it went through.
        issues = [(owner, policy.check(owner, owners[owner] == "PUBLIC", path)) for owner in owners]
        if all(issue for _, issue in issues):
            problems.add(f"{includer or target}: {issues[0][0]}: {issues[0][1]}")
    return sorted(problems)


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
    if status:
        return status
    problems = violations(policy, target, edges, command)
    if problems:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from check_inputs import Inputs
        problems = violations(Inputs(policy.map), target, edges, command)
    if problems:
        return "Targets include violations:\n" + "\n".join(problems)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)

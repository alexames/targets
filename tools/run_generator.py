"""Run one command of a genrule() and put what it makes in place.

usage: run_generator.py <parameters>

CMake writes <parameters> for each command and configuration, with one key=value on a line and
separators of ASCII for line breaks inside a value. Unless they say local, the tool runs in a
folder of its own that holds copies of the declared inputs and nothing else of the project.
"""
import contextlib
import errno
import filecmp
import functools
import itertools
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import time
import zlib

WINDOWS = os.name == "nt"
# What genrule() writes for characters that CMake would misread
SEPARATORS = str.maketrans("\x1b\x1c\x1d\x1e\x1f", "\\[]\n\r")
# Inputs get one time, so that a tool that stores it, such as an archiver, repeats its result.
FIXED_TIME = 315619200  # 1980-01-02, which every archive format can hold
DAY = 24 * 60 * 60
# Where the system looks for the shared libraries of a program
LIBRARY_PATHS = ("PATH",) if WINDOWS else ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")
# What a loader reports for a library that it does not find, and a shell for a program
NOT_FOUND = (0xC0000135, 9009) if WINDOWS else (127,)


class Failure(Exception):
    """A problem to report without a traceback."""


def clean(path):
    return os.path.abspath(path).replace("\\", "/")


def fold(path):
    return path.replace("\\", "/").lower() if WINDOWS else path


def below(path, root):
    """The part of a path below root, "" for root itself, or None outside of it."""
    if fold(path) == fold(root):
        return ""
    root = root.rstrip("/") + "/"
    return path[len(root):] if fold(path).startswith(fold(root)) else None


def text_file(path, mode="r"):
    """Open a file of this script, whose paths can have bytes that are not UTF-8 on POSIX."""
    return open(path, mode, encoding="utf-8", errors="surrogateescape",
                newline="\n" if mode == "w" else None)


def write(path, text):
    """Write a file of this script in one step, so that a full disk leaves the former one."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with text_file(path + ".tmp", "w") as file:
        file.write(text)
    patiently(lambda: os.replace(path + ".tmp", path))


def walk(folder, skip=None):
    """The files below a folder, without those of the folder skip."""
    for parent, folders, files in os.walk(folder):
        folders[:] = sorted(name for name in folders if clean(os.path.join(parent, name)) != skip)
        for name in folders:
            if os.path.islink(os.path.join(parent, name)):
                raise Failure(f"{clean(os.path.join(parent, name))} is a link to a folder, whose files "
                              "a rule cannot keep track of. Copy the files instead")
        for name in sorted(files):
            yield clean(os.path.join(parent, name))


def identity(path):
    """Size and time of a file, or "" without one."""
    try:
        status = os.stat(path)
    except OSError:
        return ""
    return f"{status.st_size} {status.st_mtime_ns}"


def checksum(text):
    return f"{len(text)} {zlib.crc32(text.encode('utf-8', 'surrogateescape'))}"


def rewritten(state, former):
    """Whether something else has written a file. This gets its identity(), and each one that it had
    after a run of the rule. The time does not tell, because tools that copy or restore a build
    directory can change that of every file."""
    return bool(state) and all(known and state.split()[0] not in known.split()[::2] for known in former)


def same(path, other):
    """Whether two files have the same content and permissions."""
    if not os.path.isfile(other) or not filecmp.cmp(path, other, shallow=False):
        return False

    def differ():
        return stat.S_IMODE(os.stat(path).st_mode ^ os.stat(other).st_mode) & ~stat.S_IWUSR
    if WINDOWS or not differ():  # Windows derives the permissions from the name.
        return True
    # Some drives give all files the same permissions, such as those of Windows in WSL.
    with contextlib.suppress(OSError):
        os.chmod(other, stat.S_IMODE(os.stat(path).st_mode) | stat.S_IWUSR)
        return bool(differ())
    return False


def in_the_way(path, result):
    return f"{path} is in the way of {result}, and this rule did not make it. Delete it, or choose another name"


def writable(path):
    os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) | stat.S_IWUSR)


def patiently(action):
    """Do something with a file that a virus scanner, an editor or an update may hold for a moment."""
    for attempt in range(40):
        try:
            return action()
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)


def remove(path):
    """Delete a file or folder, whatever its attributes."""
    if os.path.isdir(path) and not os.path.islink(path):
        try:
            shutil.rmtree(path)
        except OSError:
            for parent, folders, files in os.walk(path):
                for name in map(lambda name: os.path.join(parent, name), folders + files):
                    if not os.path.islink(name):
                        os.chmod(name, stat.S_IRWXU)
            patiently(lambda: shutil.rmtree(path))
    elif os.path.lexists(path):
        if WINDOWS:
            writable(path)
        os.remove(path)


def lock(file):
    """Wait until no other process holds this lock. It goes with the process that has it."""
    if WINDOWS:
        import msvcrt
        while True:
            try:
                return msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except PermissionError:
                time.sleep(0.02)
    import fcntl
    with contextlib.suppress(OSError):  # Some network drives do not have locks.
        fcntl.flock(file, fcntl.LOCK_EX)


def read(path):
    """The text of a file of this script, or None without one."""
    try:
        with patiently(lambda: text_file(path)) as file:
            return file.read()
    except FileNotFoundError:
        return None


def noted(path):
    """The files that a note of this script lists with their identity(), or None without a note."""
    text = read(path)
    if text is None:
        return None
    lines = (line.partition("\t") for line in text.split("\n"))
    return {name: state for state, tab, name in lines if tab}


def listing(files):
    return "".join(f"{state}\t{name}\n" for name, state in files.items())


def move(source, dest):
    """Rename a file, also if its folder is a link to another drive."""
    try:
        patiently(lambda: os.replace(source, dest))
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        temporary = f"{dest}.{os.getpid()}.tmp"
        try:
            shutil.copy2(source, temporary)
            patiently(lambda: os.replace(temporary, dest))
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
        os.remove(source)


def copy(source, dest, temporary):
    """Copy a file in one step, so that an interrupted build leaves no half of it. The other name,
    in the private folder, keeps everything else out of the folder of the results."""
    shutil.copy(source, temporary)
    writable(temporary)
    if WINDOWS and os.path.isfile(dest):
        writable(dest)
    move(temporary, dest)


class Step:
    """What the parameters say."""

    def __init__(self, filename):
        self.filename = clean(filename)
        fields = {}
        self.arguments = []
        with text_file(filename) as file:
            parameters = file.read()
        self.checksum = checksum(parameters)
        folder, name = os.path.split(self.filename)
        self.caseless = os.path.exists(f"{folder}/{name.swapcase()}")  # As on Windows and on most Macs
        for line in parameters.split("\n"):
            key, _, value = line.partition("=")
            value = value.translate(SEPARATORS)
            if key == "arg":
                self.arguments.append(value)
            elif key == "args":  # A generator expression, which can stand for any number
                self.arguments += [item for item in value.split(";") if item]
            else:
                fields.setdefault(key, []).append(value)
        self.base = clean(fields["base"][0])

        def paths(key):
            return [clean(os.path.join(self.base, name))
                    for value in fields.get(key, ()) for name in value.split(";") if name]

        self.rule = fields["rule"][0]
        self.source, self.binary, self.directory = (
            paths(key)[0] for key in ("source", "binary", "directory"))
        self.private = clean(f"{self.binary}/_targets")
        self.tool = paths("tool")[0]
        self.programs = paths("program")
        self.libraries = paths("library")
        self.inputs = paths("input")
        self.trees = paths("tree")
        self.outputs = paths("output")
        self.folders = paths("folder")
        self.stamp = "".join(paths("stamp"))
        self.watched = paths("watch")  # Stamps of other rules, for folders that this one reads
        self.rivals = paths("rival")
        self.depfile = "".join(paths("depfile"))
        self.cache = "".join(paths("cache"))
        self.local = "local" in fields
        self.touch = "touch" in fields
        self.search = "search" in fields
        self.environment = dict(value.split("=", 1) for value in fields.get("env", ()))
        self.states = {}
        self.foreign = {}
        self.rewritten = []
        self.discovered = []
        inputs = set(map(self.key, self.inputs))
        for path in self.outputs + self.folders:
            # An output can be a link to a file elsewhere.
            place = path if path in self.folders else os.path.dirname(path)
            if not below(path, self.binary) or below(os.path.realpath(place), os.path.realpath(self.binary)) is None:
                raise Failure(f"{path} is outside of the build directory {self.binary}")
            if self.key(path) in inputs:
                raise Failure(f"{path} is an input and an output")

    def key(self, path):
        """What the names of one file have in common, which can differ in their case."""
        return fold(path).lower() if self.caseless else fold(path)

    def files(self):
        """Every input file, with those of whole folders."""
        return self.inputs + [path for tree in self.trees for path in walk(tree)]

    def reads(self):
        return [clean(__file__), self.filename, self.tool, *self.programs, *self.libraries,
                *self.watched, *self.files()]

    def state(self, path):
        """The identity() of a file. For the parameters and the stamp, only the contents count. CMake gives
        a new time to the one, and NMake to the other."""
        if path == self.filename:
            return self.checksum
        if path == self.stamp:
            text = read(path)
            return "" if text is None else checksum(text)
        return identity(path)

    def finished(self):
        """Whether this ran before and nothing that it read or made has changed since.

        Visual Studio and Make attach a command to every target that uses its outputs, and start
        it again for each of them. CMake gives the parameters a new time to have this look at a
        rule that the project has again, see _targets_check_step().
        """
        # From before the run, so that an edit during it counts for the next one.
        self.states = {path: self.state(path) for path in self.reads()}
        read, made = noted(self.filename + ".read"), noted(self.filename + ".made")
        return (read is not None and made is not None
                and all(path in read for path in self.states)
                and all({**read, **made}.get(path) for path in (*self.outputs, self.stamp, self.depfile) if path)
                and all(self.state(path) == state for path, state in (*read.items(), *made.items()))
                # Another version of the rule can have made more since.
                and all((noted(self.note(folder)) or {}).keys() == {path for path in made if below(path, folder)}
                        for folder in self.folders))

    def edited(self):
        """Whether an input has changed since this started."""
        return any(self.state(path) != state for path, state in self.states.items())

    def former(self):
        """What the tool has ever read according to its dependency files."""
        return noted(self.filename + ".former") or {}

    def renew(self):
        """Make the results newer than the parameters, and than a file that the tool has read once and
        does not read any more. Many versions of CMake never forget such a file. Other build systems
        than Ninja would start this in every build."""
        results = [path for path in (*self.outputs, self.stamp) if path]
        times = [os.stat(path).st_mtime_ns for path in (self.filename, *self.former()) if os.path.exists(path)]
        if max(times) < min(os.stat(path).st_mtime_ns for path in results):
            return
        for path in self.outputs[:1]:
            touch(path)
            align(self.outputs)
        for note in (self.stamp, self.filename + ".made", self.filename + ".read"):
            if note:  # Writing the stamp gives it a new time.
                write(note, listing({path: self.state(path) if path in results else state
                                     for path, state in noted(note).items()}))

    def finish(self, made):
        if self.touch and self.discovered:
            write(self.filename + ".former", listing({**self.former(), **dict.fromkeys(self.discovered, "")}))
        self.states.update((path, self.state(path)) for path in (*self.discovered, self.stamp, self.depfile) if path)
        write(self.filename + ".made", listing({path: identity(path) for path in made}))
        write(self.filename + ".read", listing(self.states))

    def note(self, folder, kind="made"):
        """The note about the files in a folder that the rule made, or about the foreign ones. While a
        run replaces a file, both have their identity() there: the former one and the next one."""
        import hashlib
        name = (below(folder, self.binary) or folder).encode("utf-8", "surrogateescape")
        return f"{self.private}/folders/{hashlib.sha256(name).hexdigest()[:16]}.{kind}"

    def former_notes(self, folder):
        """The notes about folders around this one and in it. The rule had those before."""
        places = [clean(parent) for parent, _, _ in os.walk(folder)][1:]
        while below(folder, self.binary):
            folder = os.path.dirname(folder)
            places.append(folder)
        return [note for note in map(self.note, places) if os.path.exists(note)]

    def made_before(self, folder):
        """What the rule has ever made, whatever its OUTPUTS and OUTPUT_DIRECTORIES were, as far as
        that matters in this folder. Each configuration can have given a file another identity()."""
        place = os.path.dirname(self.filename)
        made = {}
        for note in (*(f"{place}/{name}" for name in os.listdir(place) if name.endswith(".made")),
                     *self.former_notes(folder), self.note(folder)):
            for path, state in (noted(note) or {}).items():
                made.setdefault(path, []).append(state)
        return made

    def made_in(self, folder):
        """The files that the rule has made in one of its folders."""
        made = noted(self.note(folder))
        if made is None:
            return self.made_before(folder) if any(walk(folder)) else {}
        return {path: [state] for path, state in made.items()}

    def check_way(self, result, place):
        """Stop at a file where a result needs a folder, or at a folder where it is a file, unless the
        rule has made that before. A file that something else has written since is not its own."""
        former = {}
        for path, states in self.made_before(place).items():
            former.setdefault(self.key(path), []).extend(states)
        for path in walk(place) if os.path.isdir(place) else [place]:
            if self.key(path) not in former or rewritten(identity(path), former[self.key(path)]):
                raise Failure(in_the_way(path, result))

    def make_way(self, result, place):
        """Remove what is in the way of a result."""
        self.check_way(result, place)
        remove(place)

    def make_folder(self, folder, result=None):
        """Make a folder for a result, or one that is a result itself."""
        place = existing(folder)
        if not os.path.isdir(place):
            self.make_way(result or folder, place)
        os.makedirs(folder, exist_ok=True)

    def find_foreign(self):
        """Remember the files in the folders of the rule that it did not make, such as a result of
        configure_file(). They stay as they are. Only a tool that works in place needs this, because
        nobody else knows what it makes."""
        for folder in self.folders:
            note = self.note(folder, "foreign")
            others = noted(note)
            if others is None:
                made = self.made_in(folder)
                keys = set(map(self.key, made))
                others = [path for path in walk(folder) if self.key(path) not in keys]
                self.rewritten += [path for path in made if rewritten(identity(path), made[path])]
            else:  # Something ended the last run, which had made the rest.
                remove_links(folder)
            foreign = {path: identity(path) for path in walk(folder)
                       if path in others and path not in self.outputs}
            self.foreign.update((self.key(path), state) for path, state in foreign.items())
            write(note, listing(foreign))

    def forget_foreign(self):
        for folder in self.folders:
            remove(self.note(folder, "foreign"))

    def results(self):
        """The outputs of a tool that works in place, and its files in the folders."""
        return dict.fromkeys((*self.outputs, *(path for root in self.folders for path in self.own(root))))

    def own(self, folder):
        """The files in a folder of the rule that it made, and that nothing else has written since."""
        if self.local:
            return [path for path in walk(folder) if self.foreign.get(self.key(path)) != identity(path)]
        made = self.made_in(folder)
        return [path for path in walk(folder) if path in made and not rewritten(identity(path), made[path])]


class Layout:
    """Where things are in the folder that a tool runs in: src, bin, and ext for the rest.

    The tool gets relative paths. They are the same in every checkout and build directory, so
    whatever the tool writes about them is, too.
    """

    SEPARATOR = r"[/\\]" if WINDOWS else "/"
    # A path starts an argument, follows an option such as -I, or comes after a sign such as =.
    BEFORE = rf"(?:^|file:///?|(?:^|[^\w.+~/\\-]){'[-/]' if WINDOWS else '-'}{{1,2}}[A-Za-z]+|[^\w.+~/\\-])"
    # These end a name in the middle of an argument, unless a file with a longer name exists.
    ENDS = r"\s\"'`;,:|<>=)\]}&#" + ("" if WINDOWS else r"\\")
    AFTER = rf"(?={SEPARATOR}|[{ENDS}]|$)"
    NAMES = re.compile(rf"(?:{SEPARATOR}[^/\\{ENDS}]+{AFTER})*")
    FLAGS = re.IGNORECASE | re.MULTILINE if WINDOWS else re.MULTILINE

    def __init__(self, step):
        def joined(texts):
            text, length = fold("\n".join(texts)), 0
            while length != len(text):  # Resolve what ".." stands for.
                length = len(text)
                text = re.sub(rf"/(?!\.\.?/)[^/\n]+/\.\.(?=/|[{self.ENDS}]|$)", "", text, flags=re.MULTILINE)
            return text

        def names(text, folder):
            """Whether a text has the path of this folder itself."""
            name = rf"{re.escape(fold(folder))}/?(?=[{self.ENDS}]|$)"
            # The first one is fast. Most folders are only a part of other paths.
            return (re.search(name, text, re.MULTILINE)
                    and re.search(self.BEFORE + name, text, self.FLAGS))

        @functools.lru_cache(maxsize=None)
        def named(folder):
            """Whether an argument has this path. A variable can have it as well, but if the project is
            in that folder, as in HOME, it means the real one."""
            return names(arguments, folder) or below(step.source, folder) is None and names(settings, folder)

        @functools.lru_cache(maxsize=None)
        def highest(folder):
            """The highest folder around this one that the rule names, such as one to search."""
            result, parent = folder, os.path.dirname(folder)
            while os.path.dirname(parent) != parent:  # Not the root, which has every path
                if named(parent):
                    result = parent
                parent = os.path.dirname(parent)
            return result

        arguments, settings = joined(step.arguments), joined(step.environment.values())
        self.roots = [(step.binary, "bin"), (highest(step.source), "src")]
        groups = {}
        for path in dict.fromkeys((*step.inputs, *step.trees, step.directory)):
            if self.find(path) is None:
                # Those with only the drive in common stay apart, because it has every path.
                drive, rest = os.path.splitdrive(path)
                _, top, *inside = rest.split("/")
                group = groups.setdefault((drive, top), ["" if inside else f"/{top}"])
                group.append(highest(os.path.dirname(path)) if inside else path)
        for index, (end, *paths) in enumerate(groups.values()):
            self.roots.append((clean(os.path.commonpath(paths)), f"ext{index or ''}{end}"))
        self.start = self.find(step.directory)
        self.used = set()  # Folders that an argument names

        def bare(path):
            """A path without a slash at its end, which only the root of a drive has."""
            return path.rstrip("/") or path

        starts = {step.source, step.directory, *(path for path, _ in self.roots)}
        self.names = {fold(bare(path)): self.name(path) for path in (
            *starts, *step.inputs, *step.trees, *step.outputs, *step.folders)}
        # A program stays where it is, because it may need the files around it.
        self.names.update((fold(path), path) for path in step.programs)
        pattern = "|".join(re.escape(bare(path)).replace("/", self.SEPARATOR) for path in
                           sorted((*starts, *step.programs), key=len, reverse=True))
        self.pattern = re.compile(rf"{self.BEFORE}(?P<path>{pattern}){self.AFTER}", self.FLAGS)

    def find(self, path):
        for root, name in self.roots:
            rest = below(path, root)
            if rest is not None:
                return f"{name}/{rest}" if rest else name
        return None

    def name(self, path):
        """How the tool sees a path."""
        return posixpath.relpath(self.find(path), self.start)

    def real(self, name):
        """The path that a name in the folder of the tool stands for."""
        for root, place in self.roots:
            rest = below(name, place)
            if rest is not None:
                return clean(f"{root}/{rest}")
        return name

    def end(self, text, begin, end):
        """Where the path that begins here ends. A name can have spaces, so look for what exists."""
        stop = re.compile(r"[\"';|<>\n]|$").search(text, end).start()
        spaces = [match.start() for match in re.compile(r"\s").finditer(text, end, stop)][:8]
        for candidate in (len(text), stop, *reversed(spaces)):
            path = text[begin:candidate].rstrip("/\\" if WINDOWS else "/")
            if fold(path) in self.names or os.path.exists(path):
                return begin + len(path)
        return self.NAMES.match(text, end).end()

    def rewrite(self, text):
        """Replace the paths in an argument by those that the tool sees."""
        result, position = "", 0
        while True:
            match = self.pattern.search(text, position)
            if not match:
                return result + text[position:]
            begin = match.start("path")
            end = self.end(text, begin, match.end("path"))
            path = text[begin:end]
            real = os.path.normpath(path)  # Without ".."
            real = real.replace("\\", "/") if WINDOWS else real
            name = self.names.get(fold(real))
            if name is None:
                place = self.find(real)
                name = posixpath.relpath(place, self.start) if place else path
                if place and os.path.isdir(path):
                    self.used.add(place)
            if WINDOWS and "\\" in path:
                name = name.replace("/", "\\")
            result += text[position:begin] + name
            position = end

    def restore(self, text, folder):
        """Replace the paths in a message of the tool by the real ones."""
        real = {}
        for root, name in self.roots:
            relative = posixpath.relpath(name, self.start)
            for form in (relative, f"{folder}/{name}", f"{folder}/{self.start}/{relative}"):
                if form.strip("./"):  # "../x.h" is often what a file says.
                    real[form] = root
        pattern = "|".join(re.escape(name).replace("/", r"[/\\]")
                           for name in sorted(real, key=len, reverse=True))
        return re.sub(rf"(?<![\w./\\])({pattern})(?=[/\\])",
                      lambda match: real[match[0].replace("\\", "/")], text)


def batch_line(command):
    """The command line for a batch file. Windows hands it to cmd.exe, for which signs such as & have
    a meaning outside of quotes, and a percent sign everywhere."""
    def quote(text):
        if "\n" in text or "\r" in text:
            raise Failure(f"{command[0]} is a batch file, which cannot get an argument with a line break")
        if re.fullmatch(r"[\w#$*+\-./:?@\\]*[\w#$*+\-./:?@]", text):
            return text
        text = re.sub(r'(\\*)("|\Z)', lambda match: match[1] * 2 + match[2] * 2, text)
        # The second variable is empty, and keeps the first sign from starting a name.
        return '"{}"'.format(text.replace("%", "%%cd:~,%"))
    shell = os.environ.get("COMSPEC", "cmd.exe")
    return '"{}" /e:on /v:off /d /s /c "{}"'.format(shell, " ".join(map(quote, command)))


def execute(step, arguments, directory, environment, log):
    """Run the tool, and return its exit status and what it printed."""
    command = [step.tool, *arguments]
    if WINDOWS and step.tool.lower().endswith((".bat", ".cmd")):
        command = batch_line([step.tool.replace("/", "\\"), *arguments])
    # A server that the tool leaves behind would keep a pipe open.
    with open(log, "w+b") as file:
        def run():
            return subprocess.run(command, cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                                  stdout=file, stderr=subprocess.STDOUT).returncode
        try:
            status = patiently(run) if WINDOWS else run()
        except OSError as error:
            raise Failure(f"cannot run {step.tool}: {error.strerror}") from None
        file.seek(0)
        return status, file.read().decode("utf-8", "surrogateescape")


def report(text):
    sys.stdout.flush()
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    sys.stdout.flush()


def check(step, status, text):
    report(text)
    if status:
        command = [step.tool, *step.arguments]
        if WINDOWS:
            command = subprocess.list2cmdline(command)
        else:
            import shlex
            command = " ".join(map(shlex.quote, command))
        hint = "" if step.local else " It saw only the files that the rule declares."
        # The loader of macOS aborts a program, as many other errors do.
        missing = status in NOT_FOUND or "Library not loaded" in text
        if missing and not step.local and not step.search:
            library_path = "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"
            hint += (f" It did not see the {'PATH' if WINDOWS else f'PATH and {library_path}'} of this "
                     "shell either. If it needs that to find a program or a library, set it under "
                     "ENVIRONMENT.")
        if status > 0xFFFF:
            status = f"{status:#x}"
        raise Failure(f"{os.path.basename(step.tool)} failed with exit status {status}.{hint}\n  {command}")


def private_environment(step, layout, folder, temporary):
    """Little more than what the rule declares, so that a user's settings change nothing."""
    path = [os.path.dirname(step.tool)]
    temporary = os.path.normpath(temporary)
    # Git would find the repository around the build directory, which no rule declares.
    environment = {"TZ": "UTC", "LC_ALL": "C", "TMP": temporary, "TEMP": temporary,
                   "TMPDIR": temporary, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0",
                   "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1", "GIT_CEILING_DIRECTORIES": folder}
    if WINDOWS:
        for name in ("SystemRoot", "SystemDrive", "WINDIR", "COMSPEC", "PATHEXT",
                     "PROCESSOR_ARCHITECTURE"):
            if name in os.environ:
                environment[name] = os.environ[name]
        system = os.environ.get("SystemRoot", r"C:\Windows")
        path += [os.path.join(system, "System32"), system]
    else:
        path.append(os.defpath)
    environment["PATH"] = os.pathsep.join(path)
    if step.search:
        for name in LIBRARY_PATHS:
            if os.environ.get(name):
                environment[name] = os.pathsep.join(filter(None, (environment.get(name), os.environ[name])))
    environment.update((name, layout.rewrite(value)) for name, value in step.environment.items())
    return environment


def run_apart(step, layout, folder):
    """Run the tool in a folder of its own. Return its results by destination, and what it printed,
    which has the names of files in this folder."""
    staged = set()
    for path in step.files():
        dest = f"{folder}/{layout.find(path)}"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            shutil.copy(path, dest)
        except FileNotFoundError:
            if os.path.exists(path):
                raise
            raise Failure(f"the input {path} does not exist") from None
        writable(dest)
        os.utime(dest, (FIXED_TIME, FIXED_TIME))
        staged.add(dest)
    temporary = f"{folder}/tmp"
    os.makedirs(temporary)
    arguments = [layout.rewrite(argument) for argument in step.arguments]
    environment = private_environment(step, layout, folder, temporary)
    for path in (step.source, step.directory, *map(os.path.dirname, step.outputs), *step.folders,
                 *step.trees):
        layout.used.add(layout.find(path))
    for name in layout.used:
        os.makedirs(f"{folder}/{name}", exist_ok=True)
    status, text = execute(step, arguments, f"{folder}/{layout.start}", environment, folder + ".txt")
    check(step, status, layout.restore(text, folder))

    results = {dest: f"{folder}/{layout.find(dest)}" for dest in step.outputs}
    for dest in step.folders:
        root = f"{folder}/{layout.find(dest)}"
        results.update((dest + path[len(root):], path) for path in walk(root))
    expected = {fold(path) for path in (*results.values(), *staged)}
    extra = [layout.real(path[len(folder) + 1:]) for path in walk(folder, skip=temporary)
             if fold(path) not in expected]
    if extra:
        # Name them as the rule would do it.
        extra = [below(path, step.base) or path for path in extra]
        raise Failure(f"the tool wrote files that the rule does not declare: {', '.join(extra)}")
    missing(step, results)
    return results, text


def missing(step, results):
    for dest in step.outputs:
        if not os.path.isfile(results[dest]):
            raise Failure(f"the tool did not make {dest}")


def remove_links(folder):
    """Remove the links to folders that a tool has just made in a folder of the rule."""
    for parent, folders, _ in os.walk(folder):
        for path in (os.path.join(parent, name) for name in folders):
            if os.path.islink(path):
                os.remove(path)


def run_in_place(step, folder):
    """Run the tool where the project is, and keep the previous results that are still right."""
    os.makedirs(folder)
    for path in step.outputs:
        if os.path.isdir(path):
            step.make_way(path, path)
    for path in step.outputs:
        step.make_folder(os.path.dirname(path), path)
    for path in (step.directory, *step.folders):
        step.make_folder(path)
    notes = [step.note(root, "foreign") for root in step.folders]
    notes = [note for note in notes if not os.path.exists(note)]
    previous = {}

    def former(path):
        """Where the previous version of a file is, whose name can have had another case."""
        return previous.get(path) or next(
            (place for name, place in previous.items() if step.key(name) == step.key(path)), "")

    def give_back(path):
        place = former(path)
        if os.path.lexists(place):
            if os.path.isdir(path):  # The tool can have made an empty folder of that name.
                step.make_way(path, path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            move(place, path)
            step.foreign[step.key(path)] = identity(path)

    def give_back_all(paths):
        for path in paths:
            with contextlib.suppress(OSError, Failure):  # Those after this one go back, too.
                give_back(path)
    try:
        step.find_foreign()
        for index, path in enumerate(step.results()):
            if os.path.lexists(path):
                previous[path] = f"{folder}/{index}"
                move(path, previous[path])
    except BaseException:
        # Another program can have one open. The tool has not run, so everything stays as it was.
        give_back_all([path for path in previous if not os.path.lexists(path)])
        for note in notes:  # A former one says that something ended the last run.
            remove(note)
        raise
    try:
        for root in step.folders:
            # A tool can insist on making a folder itself.
            for parent, _, _ in os.walk(root, topdown=False):
                if not os.listdir(parent):
                    with contextlib.suppress(PermissionError):  # Another program is in there.
                        os.rmdir(parent)
        for path in (*map(os.path.dirname, step.outputs), step.directory, *step.folders):
            os.makedirs(path, exist_ok=True)
        if step.depfile:
            remove(step.depfile)
        status, text = execute(step, step.arguments, step.directory,
                               {**os.environ, **step.environment}, folder + ".txt")
        check(step, status, text)
        missing(step, {path: path for path in step.outputs})
        if step.depfile:
            step.discovered = read_depfile(step)
        results = step.results()
        keys = {step.key(path): path for path in results}
        for path in step.rewritten:
            for key, result in keys.items() if former(path) else ():
                if below(key, step.key(path)) or below(step.key(path), key):
                    raise Failure(in_the_way(path, result))
        # What something else has written since the rule made it stays, unless the tool made it again.
        for path in step.rewritten:
            if step.key(path) not in keys:
                give_back(path)
        for path in results:
            if (path in previous and os.path.islink(path) == os.path.islink(previous[path])
                    and same(path, previous[path])):
                remove(path)
                move(previous[path], path)
    except BaseException:
        # Half a result must not pass for one in the next build.
        try:
            step.forget_foreign()
            for root in step.folders:
                remove_links(root)
            for path in step.results():
                with contextlib.suppress(PermissionError):  # Another program has it open.
                    discard(path, step.folders)
        finally:
            give_back_all(step.rewritten)
            remove(step.stamp)
        raise
    return {path: path for path in results}


def read_depfile(step):
    """List the files that the tool names in its dependency file."""
    try:
        with open(step.depfile, "rb") as file:
            data = file.read()
    except FileNotFoundError:
        raise Failure(f"the tool did not write {step.depfile}. Give it <DEPFILE> in ARGUMENTS") from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        # Many tools for Windows use the code page of the system.
        text = data.decode("mbcs") if WINDOWS else data.decode("utf-8", "surrogateescape")
    text = re.sub(r"\\\r?\n", " ", text)
    found = {}
    for line in text.splitlines():
        # The colon after the targets has a space behind it, unlike that of a drive.
        parts = re.split(r":(?=\s|$)", line, maxsplit=1)
        for name in re.findall(r"(?:\\[ #]|\$\$|\S)+", parts[1]) if len(parts) == 2 else ():
            name = re.sub(r"\\([ #])", r"\1", name).replace("$$", "$")
            found[clean(os.path.join(step.directory, name))] = None
    return [path for path in found if path not in step.outputs]


def write_depfile(step):
    """Name the first output as CMake does, whatever the tool called it."""
    def escape(name):
        return name.replace("$", "$$").replace("#", "\\#").replace(" ", "\\ ")
    with text_file(step.depfile, "w") as file:
        # Up to 3.26, CMake drops a list without a file, and Ninja would start this in every build. The
        # command depends on this script anyway.
        file.write(f"{escape((step.outputs + [step.stamp])[0])}: ")
        found = step.discovered or [os.path.abspath(__file__).replace(os.sep, "/")]
        file.writelines(f"\\\n  {escape(name)} " for name in found)
        file.write("\n")


def newest(step):
    return max(os.stat(path).st_mtime_ns for path in step.reads() + step.discovered
               if os.path.exists(path))


def touch(path):
    # No later than now, even if an input is from a computer whose clock is ahead. The next edit of
    # that input would go unnoticed.
    if not os.path.islink(path):  # The file behind it is not a result.
        os.utime(path)


def align(paths):
    """Give the first time to all of these files that are older. Make would start a process for each."""
    changed = os.stat(paths[0]).st_mtime_ns
    for path in paths[1:]:
        if os.stat(path).st_mtime_ns < changed and not os.path.islink(path):
            os.utime(path, ns=(changed, changed))


def existing(path):
    """The path itself, or else the closest folder or file above it that exists."""
    while not os.path.lexists(path):
        path = os.path.dirname(path)
    return path


def discard(path, folders):
    """Delete a file, and the folders that have nothing else in them, up to one of those listed."""
    remove(path)
    parent = os.path.dirname(path)
    while any(below(parent, folder) for folder in folders):
        if os.path.isdir(parent):
            if os.listdir(parent):
                break
            os.rmdir(parent)
        parent = os.path.dirname(parent)


def publish(step, results, temporary):
    """Put the results in place, except where an equal file is, and return their paths.

    Ninja sees that such a file kept its time, and does not rebuild what uses it. Other build
    systems would run the command in every build, so there the file has to be newer than what
    it is made from.
    """
    made = {folder: [path for path in results if below(path, folder)] for folder in step.folders}
    # Before anything changes, so that a rule that has to stop leaves its former results
    for path in (*step.folders, *results):
        place = existing(path)
        needs_file = place == path and path not in step.folders
        if os.path.isdir(place) == needs_file and results.get(path) != path:
            step.check_way(path, place)
    for folder in step.folders:
        step.make_folder(folder)
        old = step.own(folder)
        note = step.note(folder)
        former = [] if os.path.exists(note) else step.former_notes(folder)
        # All of them, in case that this is interrupted. An edit after that is not the rule's own.
        states = {path: identity(path) for path in old}
        for path in made[folder]:
            states[path] = f"{states.get(path, '')} {identity(results[path])}".strip()
        write(note, listing(states))
        for other in former:
            remove(other)
        # Before the new ones come, because a file can become a folder, or change only the case of
        # its name.
        for path in old:
            if path not in results:
                discard(path, step.folders)
    # Make looks only at the first output. That one comes last, so that an interrupted build goes on.
    order = list(results)[::-1]
    for dest in order:
        if results[dest] != dest and not same(results[dest], dest):
            if os.path.isdir(dest):
                step.make_way(dest, dest)
            step.make_folder(os.path.dirname(dest), dest)
            copy(results[dest], dest, temporary)
    if step.touch:
        limit = newest(step)
        for path in order:
            if os.stat(path).st_mtime_ns <= limit:
                touch(path)
        if step.outputs:
            align(step.outputs)
    for folder in step.folders:
        write(step.note(folder), listing({path: identity(path) for path in made[folder]}))
    step.forget_foreign()
    if step.stamp:
        # Stands for the folders, whose files the build system does not know.
        states = {path: identity(path) for path in sorted(results)}
        if read(step.stamp) != listing(states) or (
                step.touch and os.stat(step.stamp).st_mtime_ns <= limit):
            write(step.stamp, listing(states))
        for path in step.rivals:
            if conflict(step, states, noted(path) or {}):
                os.remove(path)
    return list(results)


def conflict(step, states, others):
    """Whether another configuration has to run again, because it made other files in a place that it
    shares with this one."""
    return any(states.get(path) != others.get(path) for path in {**states, **others}
               if path in states and path in others
               or others and any(below(path, folder) for folder in step.folders))


class Cache:
    """Results of earlier runs, in one folder for each combination of tool, inputs and command."""

    # Stands for the folder that the tool ran in, in the text that it printed.
    FOLDER = "\x1fFOLDER\x1f"

    def __init__(self, step, layout):
        import hashlib
        self.sha256 = hashlib.sha256
        self.step = step
        key = self.sha256()

        def add(*values):
            for value in values:
                key.update(f"{len(value)}:{value};".encode("utf-8", "surrogateescape"))
        programs = {path: self.program(path) for path in step.programs}

        def portable(text):
            text = layout.rewrite(text)
            for path, content in programs.items():
                text = text.replace(path, content)
            return text
        add(self.digest(__file__), self.program(step.tool))
        add(*sorted(map(self.program, self.companions())))
        add(layout.start, *map(portable, step.arguments), "environment")
        for name, value in sorted(step.environment.items()):
            add(name, portable(value))
        for path in step.files():
            try:
                add("input", layout.find(path), self.digest(path))
            except FileNotFoundError:
                raise Failure(f"the input {path} does not exist") from None
        add("outputs", *map(layout.find, step.outputs), "folders", *map(layout.find, step.folders))
        self.entry = f"{step.cache}/{key.hexdigest()}"

    def digest(self, path):
        digest = self.sha256()
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(1 << 20), b""):
                digest.update(block)
        return digest.hexdigest()

    def program(self, path):
        """The name and the content of a program. Some do different things under another name."""
        try:
            # To read a compiler with its libraries can take longer than to run it.
            status = os.stat(path)
            state = f"{path} {status.st_size} {status.st_mtime_ns} {status.st_ctime_ns}"
            name = self.sha256(state.encode("utf-8", "surrogateescape")).hexdigest()
            note = f"{self.step.private}/programs/{name[:32]}"
            digest = None
            with contextlib.suppress(OSError):
                digest = read(note)
            if len(digest or "") != 64:
                digest = self.digest(path)
                with contextlib.suppress(OSError):
                    os.makedirs(os.path.dirname(note), exist_ok=True)
                    with text_file(note, "w") as file:
                        file.write(digest)
            return f"{os.path.basename(path)} {digest}"
        except OSError:
            return f"{path} {identity(path)}"  # Windows cannot read what the Store installs.

    def companions(self):
        """The libraries that a tool may load: those that the rule names and those beside it. The
        code of a program that Emscripten made is such a file, too.

        In the build directory, other targets put libraries beside a tool as well, at any time.
        There, only those count whose name is in the tool or in a library that it loads.
        """
        found = {*self.step.libraries, *self.step.programs}
        beside = set()
        for folder in {os.path.dirname(path) for path in (self.step.tool, *self.step.programs)}:
            if WINDOWS and below(folder, clean(os.environ.get("SystemRoot", "C:/Windows"))) is not None:
                continue
            paths = found if below(folder, self.step.binary) is None else beside
            paths.update(f"{folder}/{name}" for name in os.listdir(folder)
                         if re.search(r"\.(dll|dylib|so|wasm)(\.[0-9.]+)?$", name.lower()))
        beside -= found
        unread = [self.step.tool, *found]
        while beside and unread:
            try:
                with open(unread.pop(), "rb") as file:
                    content = file.read()
            except OSError:
                continue  # Windows cannot read what the Store installs.
            if WINDOWS:
                content = content.lower()
            loaded = {path for path in beside if os.fsencode(fold(os.path.basename(path))) in content}
            unread += loaded
            found |= loaded
            beside -= loaded
        return found

    def load(self, folder):
        """Return the results by destination and what the tool printed, or None without a complete
        entry."""
        try:
            with text_file(f"{self.entry}/manifest") as file:
                *lines, end = file.read().split("\n")
            if end != f"{len(lines)} files":
                return None
            results = {}
            for index, line in enumerate(lines):
                digest, name = line.split("\t")
                path = f"{self.entry}/{index}"
                if self.digest(path) != digest:
                    return None
                results[f"{self.step.binary}/{name}"] = path
            with open(f"{self.entry}/text", "rb") as file:
                text = file.read().decode("utf-8", "surrogateescape")
        except (OSError, ValueError):
            return None
        with contextlib.suppress(OSError):
            os.utime(self.entry)
        return results, text.replace(self.FOLDER, folder)

    def store(self, results, text, folder):
        text = re.sub(re.escape(folder).replace("/", r"[/\\]"), lambda match: self.FOLDER, text)
        # Complete before it has its name, so that no other build sees a part of it.
        partial = f"{self.entry}.{os.getpid()}"
        try:
            remove(partial)
            os.makedirs(partial)
            with text_file(f"{partial}/manifest", "w") as file:
                for index, (dest, path) in enumerate(results.items()):
                    shutil.copy(path, f"{partial}/{index}")
                    file.write(f"{self.digest(path)}\t{below(dest, self.step.binary)}\n")
                file.write(f"{len(results)} files")
            with open(f"{partial}/text", "wb") as file:
                file.write(text.encode("utf-8", "surrogateescape"))
            try:
                patiently(lambda: os.rename(partial, self.entry))
            except OSError:
                if self.load(folder):
                    return  # Another build has just stored the same, and a third one may read it.
                # There is a damaged entry. Others may be at it, too, so it goes in one step.
                patiently(lambda: os.rename(self.entry, partial + "0"))
                patiently(lambda: os.rename(partial, self.entry))
        finally:
            remove(partial)
            remove(partial + "0")

    def tidy(self):
        """Once a day, remove entries that no build has used for 30 days, and nothing else that is
        in the folder."""
        marker = f"{self.step.cache}/tidied"
        now = time.time()
        if os.path.exists(marker) and now - os.stat(marker).st_mtime < DAY:
            return
        with open(marker, "w", encoding="utf-8"):
            pass
        for entry in os.scandir(self.step.cache):
            name = re.fullmatch(r"[0-9a-f]{64}(\.[0-9]+)?", entry.name)
            if not name or not entry.is_dir(follow_symlinks=False):
                continue
            # An interrupted build leaves one with a number behind.
            ours = name[1] or os.path.exists(f"{entry.path}/manifest")
            with contextlib.suppress(FileNotFoundError):  # Another build may have just finished it.
                if ours and now - os.stat(entry.path).st_mtime > 30 * DAY:
                    shutil.rmtree(entry.path, ignore_errors=True)


def generate(step, folder):
    """Make the files of a step, or take them from the cache. Put them in place, and return their
    paths."""
    temporary = folder + ".tmp"
    if not step.outputs and not step.folders:  # Only other configurations have the files.
        return publish(step, {}, temporary)
    if step.local:
        return publish(step, run_in_place(step, folder), temporary)
    layout = Layout(step)
    if not step.cache:
        return publish(step, run_apart(step, layout, folder)[0], temporary)
    cache = Cache(step, layout)
    found = cache.load(folder)
    report(f"{step.rule}: cache {'hit' if found else 'miss'}\n")
    if found:
        results, text = found
        with contextlib.suppress(FileNotFoundError):  # Somebody has just emptied the cache.
            made = publish(step, results, temporary)
            report(layout.restore(text, folder))
            return made
    results, text = run_apart(step, layout, folder)
    try:
        os.makedirs(step.cache, exist_ok=True)
        if not step.edited():
            cache.store(results, text, folder)
        cache.tidy()
    except OSError as error:
        report(f"{step.rule}: cannot write to the cache {step.cache}: {error.strerror}\n")
    return publish(step, results, temporary)


@contextlib.contextmanager
def private_folder(step):
    """The folder for a run of this step, which no other run of it uses until this one ends.

    Its name does not change from run to run, because some tools write it into their results.
    """
    def clear(folder):
        remove(folder)
        for path in (folder + ".txt", folder + ".tmp"):  # What the tool printed, half a result
            patiently(lambda: remove(path))
    name = (below(step.filename, step.binary) or step.filename).encode("utf-8", "surrogateescape")
    place = f"{step.private}/run/{zlib.crc32(name):08x}"
    os.makedirs(os.path.dirname(place), exist_ok=True)
    with open(place + ".lock", "ab") as file:
        lock(file)
        for number in itertools.count():
            folder = f"{place}-{number}" if number else place
            try:
                clear(folder)  # An interrupted build leaves it behind.
                break
            except OSError:  # A process that the tool started and did not end can be in there.
                if number == 9:
                    raise
        try:
            yield folder
        finally:
            with contextlib.suppress(OSError):
                clear(folder)


def main(filename):
    rule = "genrule"
    try:
        step = Step(filename)
        rule = step.rule
        with private_folder(step) as folder:
            if not step.finished():
                made = generate(step, folder)
                if step.depfile:
                    write_depfile(step)
                step.finish(made)
            elif step.touch:
                step.renew()
    except Failure as error:
        report(f"{rule}: error: {error}\n")
        return 1
    except OSError as error:
        # Nobody knows the names in the private folder.
        names = [str(name) for name in (error.filename, error.filename2) if name]
        names = [name for name in names if "/_targets/run/" not in clean(name)] or names
        report(": ".join([rule, "error", *names[:1], str(error.strerror or error)]) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)

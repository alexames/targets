"""Run one command of a genrule() and put what it makes in place.

usage: run_generator.py <parameters>

CMake writes <parameters> for each command and configuration, with one key=value on a line and
a record separator for a line break inside a value. Unless they say local, the tool runs in a
folder of its own that holds copies of the declared inputs and nothing else of the project.
"""
import filecmp
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import time

WINDOWS = os.name == "nt"
# Inputs get one time, so that a tool that stores it, such as an archiver, repeats its result.
FIXED_TIME = 315619200  # 1980-01-02, which every archive format can hold
DAY = 24 * 60 * 60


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


def walk(folder):
    for parent, folders, files in os.walk(folder):
        folders.sort()
        for name in sorted(files):
            yield clean(os.path.join(parent, name))


def identity(path):
    """Size and time of a file, or "" without one."""
    try:
        status = os.stat(path)
    except OSError:
        return ""
    return f"{status.st_size} {status.st_mtime_ns}"


def writable(path):
    os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) | stat.S_IWUSR)


def patiently(action):
    """Do something with a file that a virus scanner or an editor may hold for a moment."""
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


def copy(source, dest):
    """Copy a file in one step, so that an interrupted build leaves no half of it."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    temporary = f"{dest}.{os.getpid()}.tmp"
    try:
        shutil.copy(source, temporary)
        writable(temporary)
        if WINDOWS and os.path.isfile(dest):
            writable(dest)
        patiently(lambda: os.replace(temporary, dest))
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


class Step:
    """What the parameters say."""

    def __init__(self, filename):
        self.filename = clean(filename)
        fields = {}
        self.arguments = []
        with text_file(filename) as file:
            for line in file:
                key, _, value = line.rstrip("\n").partition("=")
                value = value.replace("\x1e", "\n")
                if key == "arg":
                    self.arguments.append(value)
                elif key == "args":  # A generator expression, which can stand for any number
                    self.arguments += [item for item in value.split(";") if item]
                else:
                    fields.setdefault(key, []).append(value)
        base = fields["base"][0]

        def paths(key):
            return [clean(os.path.join(base, name))
                    for value in fields.get(key, ()) for name in value.split(";") if name]

        self.rule = fields["rule"][0]
        self.source, self.binary, self.directory = (
            paths(key)[0] for key in ("source", "binary", "directory"))
        self.tool = paths("tool")[0]
        self.programs = paths("program")
        self.libraries = paths("library")
        self.inputs = paths("input")
        self.trees = paths("tree")
        self.outputs = paths("output")
        self.folders = paths("folder")
        self.stamp = "".join(paths("stamp"))
        self.depfile = "".join(paths("depfile"))
        self.cache = "".join(paths("cache"))
        self.local = "local" in fields
        self.touch = "touch" in fields
        self.environment = dict(value.split("=", 1) for value in fields.get("env", ()))
        self.record = self.filename + ".done"
        self.discovered = []
        for path in self.outputs + self.folders:
            if not below(path, self.binary) or below(os.path.realpath(path), os.path.realpath(self.binary)) is None:
                raise Failure(f"{path} is outside of the build directory {self.binary}")
            if path in self.inputs:
                raise Failure(f"{path} is an input and an output")

    def files(self):
        """Every input file, with those of whole folders."""
        return self.inputs + [path for tree in self.trees for path in walk(tree)]

    def reads(self):
        return [clean(__file__), self.filename, self.tool, *self.programs, *self.libraries,
                *self.files()]

    def makes(self):
        return [*self.outputs, *(path for folder in self.folders for path in walk(folder)),
                *filter(None, (self.stamp, self.depfile))]

    def finished(self):
        """Whether this ran before and nothing that it read or made has changed since.

        Visual Studio attaches a command to every target that uses its outputs, and starts it
        again for each of them.
        """
        try:
            with text_file(self.record) as file:
                known = dict(reversed(line.rstrip("\n").split("\t")) for line in file)
        except (OSError, ValueError):
            return False
        return (all(path in known for path in self.reads() + self.makes())
                and all(identity(path) == state for path, state in known.items()))

    def finish(self):
        states = {path: identity(path) for path in self.reads() + self.discovered + self.makes()}
        with text_file(self.record, "w") as file:
            file.writelines(f"{state}\t{path}\n" for path, state in states.items())


class Layout:
    """Where things are in the folder that a tool runs in: src, bin, and ext for the rest.

    The tool gets relative paths. They are the same in every checkout and build directory, so
    whatever the tool writes about them is, too.
    """

    # A path starts an argument, follows its option, or comes after a sign such as = or ;.
    BEFORE = rf"(?:^|{'^[-/][A-Za-z]+' if WINDOWS else '^-[A-Za-z]+'}|[^\w.+~/\\-])"
    FLAGS = re.IGNORECASE | re.MULTILINE if WINDOWS else re.MULTILINE

    def __init__(self, step):
        text = fold("\n".join((*step.arguments, *step.environment.values())))

        def highest(folder):
            """The highest folder around this one that an argument names, such as one to search."""
            result, parent = folder, posixpath.dirname(folder)
            while posixpath.dirname(parent) not in ("", parent):  # Up to the root or the drive
                name = fold(parent)
                if name in text and re.search(
                        rf"{self.BEFORE}{re.escape(name)}/?(?![\w.+~@% /-])", text, self.FLAGS):
                    result = parent
                parent = posixpath.dirname(parent)
            return result

        self.roots = [(step.binary, "bin"), (highest(step.source), "src")]
        outside = [path for path in (*step.inputs, *step.trees, step.directory)
                   if self.find(path) is None]
        folders = {}
        for folder in dict.fromkeys(map(posixpath.dirname, outside)):
            folders.setdefault(os.path.splitdrive(folder)[0], []).append(highest(folder))
        for index, group in enumerate(folders.values()):
            self.roots.append((clean(os.path.commonpath(group)), f"ext{index or ''}"))
        self.start = self.find(step.directory)
        self.used = set()  # Folders that an argument names

        starts = {step.source, *(path for path, _ in self.roots), *outside}
        for path in outside:
            # A tool may be told to search the folder of an input, too.
            path = posixpath.dirname(path)
            while self.find(path) and path != posixpath.dirname(path):
                starts.add(path)
                path = posixpath.dirname(path)
        self.names = {fold(path): self.name(path) for path in (
            *starts, step.directory, *step.inputs, *step.trees, *step.outputs, *step.folders)}
        # A program stays where it is, because it may need the files around it.
        self.names.update((fold(path), path) for path in step.programs)
        pattern = "|".join(re.escape(path).replace("/", r"[/\\]") for path in
                           sorted((*starts, *step.programs), key=len, reverse=True))
        self.pattern = re.compile(rf"{self.BEFORE}(?P<path>{pattern})(?![\w.+~@% -])", self.FLAGS)

    def find(self, path):
        for root, name in self.roots:
            rest = below(path, root)
            if rest is not None:
                return f"{name}/{rest}" if rest else name
        return None

    def name(self, path):
        """How the tool sees a path."""
        return posixpath.relpath(self.find(path), self.start)

    def rewrite(self, text):
        """Replace the paths in an argument by those that the tool sees."""
        result, position = "", 0
        while True:
            match = self.pattern.search(text, position)
            if not match:
                return result + text[position:]
            begin, end = match.span("path")
            if fold(text[begin:]) in self.names:
                end = len(text)
            elif self.find(text[begin:]) and os.path.isdir(text[begin:]):
                self.used.add(self.find(text[begin:]))
            name = self.names[fold(text[begin:end])]
            if name == "." and re.match(r"[/\\][\w.+~@%-]", text[end:]):
                name, end = "", end + 1  # Some tools compare the paths that they get.
            if "\\" in text[begin:end]:
                name = name.replace("/", "\\")
            result += text[position:begin] + name
            position = end

    def restore(self, text, folder):
        """Replace the paths in a message of the tool by the real ones."""
        real = {}
        for root, name in self.roots:
            relative = posixpath.relpath(name, self.start)
            for form in (relative, f"{folder}/{name}", f"{folder}/{self.start}/{relative}"):
                real[form] = root
        pattern = "|".join(re.escape(name).replace("/", r"[/\\]")
                           for name in sorted(real, key=len, reverse=True) if name != ".")
        return re.sub(rf"(?<![\w./\\])({pattern})(?=[/\\])",
                      lambda match: real[match[0].replace("\\", "/")], text)


def execute(step, arguments, directory, environment):
    """Run the tool, and return its exit status and what it printed."""
    try:
        result = subprocess.run([step.tool, *arguments], cwd=directory, env=environment,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
    except OSError as error:
        raise Failure(f"cannot run {step.tool}: {error.strerror}") from None
    return result.returncode, result.stdout.decode("utf-8", "surrogateescape")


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
        raise Failure(f"{os.path.basename(step.tool)} failed with exit status {status}.{hint}\n  {command}")


def private_environment(step, layout, temporary):
    """Little more than what the rule declares, so that a user's settings change nothing."""
    path = [os.path.dirname(step.tool)]
    environment = {"TZ": "UTC", "LC_ALL": "C", "TMP": temporary, "TEMP": temporary,
                   "TMPDIR": temporary, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0",
                   "PYTHONUTF8": "1"}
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
    environment.update((name, layout.rewrite(value)) for name, value in step.environment.items())
    return environment


def run_apart(step, layout, folder):
    """Run the tool in a folder of its own. Return its results by destination, and its text."""
    staged = set()
    for path in step.files():
        dest = f"{folder}/{layout.find(path)}"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            shutil.copy(path, dest)
        except FileNotFoundError:
            raise Failure(f"the input {path} does not exist") from None
        writable(dest)
        os.utime(dest, (FIXED_TIME, FIXED_TIME))
        staged.add(dest)
    temporary = f"{folder}/tmp"
    os.makedirs(temporary)
    arguments = [layout.rewrite(argument) for argument in step.arguments]
    environment = private_environment(step, layout, temporary)
    for path in (step.source, step.directory, *map(os.path.dirname, step.outputs), *step.folders):
        layout.used.add(layout.find(path))
    for name in layout.used:
        os.makedirs(f"{folder}/{name}", exist_ok=True)
    status, text = execute(step, arguments, f"{folder}/{layout.start}", environment)
    text = layout.restore(text, folder)
    check(step, status, text)

    results = {dest: f"{folder}/{layout.find(dest)}" for dest in step.outputs}
    for dest in step.folders:
        root = f"{folder}/{layout.find(dest)}"
        results.update((dest + path[len(root):], path) for path in walk(root))
    expected = {fold(path) for path in (*results.values(), *staged)}
    extra = [path[len(folder) + 1:] for path in walk(folder)
             if fold(path) not in expected and not path.startswith(temporary + "/")]
    if extra:
        raise Failure(f"the tool wrote files that the rule does not declare: {', '.join(extra)}")
    missing(step, results)
    return results, text


def missing(step, results):
    for dest in step.outputs:
        path = results[dest]
        if os.path.islink(path) or not os.path.isfile(path):
            raise Failure(f"the tool did not make {dest}")


def run_in_place(step, folder):
    """Run the tool where the project is, and keep the previous results that are still right."""
    os.makedirs(folder)
    previous = {}
    for index, path in enumerate(step.outputs + step.folders):
        if os.path.lexists(path):
            previous[path] = f"{folder}/{index}"
            patiently(lambda: os.replace(path, previous[path]))
    for path in (*map(os.path.dirname, step.outputs), step.directory, *step.folders):
        os.makedirs(path, exist_ok=True)
    if step.depfile:
        remove(step.depfile)
    try:
        status, text = execute(step, step.arguments, step.directory,
                               {**os.environ, **step.environment})
        check(step, status, text)
        missing(step, {path: path for path in step.outputs})
        if step.depfile:
            step.discovered = read_depfile(step)
    except BaseException:
        # Half a result must not pass for one in the next build.
        for path in filter(None, (*step.outputs, *step.folders, step.stamp)):
            remove(path)
        raise
    results = {path: previous.get(path, "") for path in step.outputs}
    for root in step.folders:
        results.update((path, previous.get(root, "") + path[len(root):]) for path in walk(root))
    for path, old in results.items():
        if os.path.isfile(old) and filecmp.cmp(old, path, shallow=False):
            remove(path)
            os.replace(old, path)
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
        file.write(f"{escape((step.outputs + [step.stamp])[0])}:")
        file.writelines(f" \\\n  {escape(name)}" for name in step.discovered)
        file.write("\n")


def newest(step):
    return max(os.stat(path).st_mtime_ns for path in step.reads() + step.discovered
               if os.path.exists(path))


def publish(step, results):
    """Put the results in place, except where an equal file is.

    Ninja sees that such a file kept its time, and does not rebuild what uses it. Other build
    systems would run the command in every build, so there the file has to be newer than what
    it is made from.
    """
    for dest, path in results.items():
        if path != dest and not (
                os.path.isfile(dest) and filecmp.cmp(path, dest, shallow=False)):
            copy(path, dest)
    for folder in step.folders:
        os.makedirs(folder, exist_ok=True)
        for path in list(walk(folder)):
            if path not in results:
                remove(path)
        for parent, _, _ in os.walk(folder, topdown=False):
            if parent != folder and not os.listdir(parent):
                os.rmdir(parent)
    if step.touch:
        limit = newest(step)
        for path in results:
            if os.stat(path).st_mtime_ns <= limit:
                os.utime(path)
    if step.stamp:
        # Stands for the folders, whose files the build system does not know.
        text = "".join(f"{identity(path)}\t{path}\n"
                       for folder in step.folders for path in walk(folder))
        old = None
        if os.path.exists(step.stamp):
            with text_file(step.stamp) as file:
                old = file.read()
        if old != text or (step.touch and os.stat(step.stamp).st_mtime_ns <= limit):
            with text_file(step.stamp, "w") as file:
                file.write(text)


class Cache:
    """Results of earlier runs, in one folder for each combination of tool, inputs and command."""

    def __init__(self, step, layout):
        import hashlib
        self.sha256 = hashlib.sha256
        self.step = step
        key = self.sha256()

        def add(*values):
            for value in values:
                key.update(f"{len(value)}:{value};".encode("utf-8", "surrogateescape"))
        try:
            add(self.digest(__file__), self.digest(step.tool))
        except OSError:
            add(step.tool, identity(step.tool))  # Windows cannot read what the Store installs.
        add(*sorted(f"{os.path.basename(path)} {self.digest(path)}" for path in self.companions()))

        def portable(text):
            text = layout.rewrite(text)
            for path in step.programs:
                text = text.replace(path, os.path.basename(path))
            return text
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

    def companions(self):
        """The libraries that a tool may load: those that the rule names and those beside it.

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
                         if re.search(r"\.(dll|dylib|so)(\.[0-9.]+)?$", name.lower()))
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

    def load(self):
        """Return the results by destination and the text of the tool, or None without an entry."""
        try:
            with text_file(f"{self.entry}/manifest") as file:
                lines = [line.rstrip("\n").split("\t") for line in file]
            results = {}
            for index, (digest, name) in enumerate(lines):
                path = f"{self.entry}/{index}"
                if self.digest(path) != digest:
                    return None
                results[f"{self.step.binary}/{name}"] = path
            with open(f"{self.entry}/text", "rb") as file:
                text = file.read().decode("utf-8", "surrogateescape")
            os.utime(self.entry)
        except OSError:
            return None
        return results, text

    def store(self, results, text):
        # Complete before it has its name, so that no other build sees a part of it.
        partial = f"{self.entry}.{os.getpid()}"
        remove(partial)
        os.makedirs(partial)
        with text_file(f"{partial}/manifest", "w") as file:
            for index, (dest, path) in enumerate(results.items()):
                shutil.copy(path, f"{partial}/{index}")
                file.write(f"{self.digest(path)}\t{below(dest, self.step.binary)}\n")
        with open(f"{partial}/text", "wb") as file:
            file.write(text.encode("utf-8", "surrogateescape"))
        remove(self.entry)
        try:
            os.rename(partial, self.entry)
        except OSError:
            remove(partial)  # Another build has just stored the same.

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
            # An interrupted build leaves one with a number behind. Version 0.15 wrote "complete".
            ours = name[1] or any(os.path.exists(f"{entry.path}/{file}")
                                  for file in ("manifest", "complete"))
            if ours and now - entry.stat().st_mtime > 30 * DAY:
                shutil.rmtree(entry.path, ignore_errors=True)


def generate(step, folder):
    if step.local:
        return run_in_place(step, folder)
    layout = Layout(step)
    if not step.cache:
        return run_apart(step, layout, folder)[0]
    cache = Cache(step, layout)
    found = cache.load()
    report(f"{step.rule}: cache {'hit' if found else 'miss'}\n")
    if found:
        report(found[1])
        return found[0]
    results, text = run_apart(step, layout, folder)
    try:
        os.makedirs(step.cache, exist_ok=True)
        cache.store(results, text)
        cache.tidy()
    except OSError as error:
        report(f"{step.rule}: cannot write to the cache {step.cache}: {error.strerror}\n")
    return results


def main(filename):
    rule = "genrule"
    folder = ""
    try:
        step = Step(filename)
        rule = step.rule
        if step.finished():
            return 0
        folder = f"{step.binary}/_targets/run/{os.getpid():x}"
        remove(folder)
        publish(step, generate(step, folder))
        if step.depfile:
            write_depfile(step)
        step.finish()
    except Failure as error:
        report(f"{rule}: error: {error}\n")
        return 1
    except OSError as error:
        report(f"{rule}: error: {error.filename}: {error.strerror}\n")
        return 1
    finally:
        if folder:
            try:
                remove(folder)
            except OSError:
                pass  # A process that the tool left behind may still be in there.
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)

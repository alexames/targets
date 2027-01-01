"""Copy the runtime files of a target beside it, and remove the ones it no longer lists.

usage: stage_files.py <name>.txt <stamp> <depfile>
       stage_files.py --forget <name>.txt...
       stage_files.py --into <folder> <file>...
       stage_files.py --beside <name>.txt <folder> <file>...

The first line of <name>.txt is the folder of the target. Each of the others is "file" or
"directory", a source and a destination, separated by tabs. "any" stands for the files and
directories that a generator expression names, if there are any, and for the folder to put them in.
The lists of all targets are in <build directory>/_targets/<some folder>. <name>.record beside the
list remembers the source and the size, time and number of both files for every copy, so a run without a
change reads no contents. <depfile> names every source, directory and copy for the build system. If
something else can replace the copies, there is no <stamp>, so that the build runs this every time.

The second form is for lists that the project no longer has. The others only copy files into a
folder, which the last one looks for below that of the target. Programs in one folder can do that with
the same DLL at the same time.

Nothing outside of the build directory is ever removed, and neither is a source.
"""

import errno
import filecmp
import functools
import os
import re
import shutil
import stat
import sys
import time


class Problem(Exception):
    """Something that the project has to change."""


def full(path, limit=200):
    """The form in which Windows takes a path of any length, whatever its settings are."""
    if os.name != "nt" or len(path) < limit or path.startswith("\\\\?\\"):
        return path
    path = os.path.abspath(path)
    return "\\\\?\\UNC" + path[1:] if path.startswith("\\\\") else "\\\\?\\" + path


def unix(path):
    """The path as CMake writes it."""
    path = path.replace(os.sep, "/")
    if path.startswith("//?/"):
        path = "/" + path[7:] if path.startswith("//?/UNC/") else path[4:]
    return path


def read_lines(path):
    # A name on Linux can be any bytes.
    with open(full(path), encoding="utf-8", errors="surrogateescape", newline="") as file:
        return [line.split("\t") for line in file.read().replace("\r\n", "\n").split("\n") if line]


def write_text(path, text):
    """Write a file in one step, so that nobody finds half of it."""
    temporary = full(path + ".tmp")
    with open(temporary, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.write(text)
    os.replace(temporary, full(path))


@functools.lru_cache(maxsize=None)
def read_list(path):
    """Return the folder of the target and its entries."""
    lines = read_lines(path)
    entries = []
    for kind, source, dest in lines[1:]:
        if kind != "any":
            entries.append((kind, source, dest))
            continue
        for name in map(os.path.normpath, filter(None, source.split(";"))):
            kind = "directory" if os.path.isdir(full(name)) else "file"
            entries.append((kind, unix(name), unix(os.path.join(dest, os.path.basename(name)))))
    return lines[0][0], entries


def read_record(path):
    """Map each copy to the identities of its source and of itself."""
    lines = read_lines(path) if os.path.exists(full(path)) else []
    return {line[2]: (line[0], line[1]) for line in lines if len(line) == 3}


def look(path):
    """The status of a file, or None without one."""
    try:
        return os.stat(full(path))
    except OSError:
        return None


def identity(status):
    """Size and time of a file."""
    return status and f"{status.st_size} {status.st_mtime_ns}"


def mark(status):
    """The same with the number of the file. Another one can have the same size and time, such as all that
    come from one archive."""
    return status and f"{identity(status)} {status.st_ino}"


def origin(status, path):
    """The state of a source, with its path."""
    return f"{mark(status)} {unix(path)}"


def number(status):
    """What tells a file from all others, whatever the path that leads to it."""
    return (status.st_dev, status.st_ino) if status and status.st_ino else None


def is_link(path):
    """Whether a folder is a link, or a junction of Windows."""
    return os.path.islink(path) or bool(
        getattr(os.lstat(path), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None))


def walk(source, dest, build):
    """Yield each directory below source as (path, None) and each file as (path, copy)."""
    # The project can be a source, with the build and the copies in it.
    apart = {number(look(folder)) for folder in (build, dest)} - {None}

    def fail(error):
        raise error
    top = full(source, 0)
    for folder, folders, files in os.walk(top, onerror=fail):
        inside = folder[len(top):].strip(os.sep)
        here = unix(os.path.join(source, inside)) if inside else source
        yield here, None
        for name in sorted(folders):
            path = os.path.join(folder, name)
            if number(look(path)) in apart:
                folders.remove(name)
            elif is_link(path):
                raise Problem(f"{unix(path)} is a link to a folder. List the folder that it leads to")
        folders.sort()
        for name in sorted(files):
            yield unix(os.path.join(here, name)), unix(os.path.join(dest, inside, name))


def patiently(action, *arguments, tries=40):
    """Windows refuses to replace or delete a file that somebody else reads at the moment. And
    another target can delete a folder that it has emptied just before this one uses it, or still
    have a file in its place."""
    while True:
        tries -= 1
        try:
            return action(*arguments)
        except (PermissionError, FileNotFoundError, FileExistsError, NotADirectoryError):
            if not tries:
                raise
            time.sleep(0.05)


def replace(source, dest, folder):
    """Copy a file over another in one step, for programs that read it at the same time. FOLDER is
    where an interrupted build may leave something behind."""
    temporary = full(f"{folder or os.path.dirname(dest)}/{os.path.basename(dest)}.{os.getpid()}.tmp")
    source, dest = full(source), full(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        shutil.copyfile(source, temporary)
        # The copy is an input as well. Ninja would run the script again for one that is newer
        # than the start of the script.
        shutil.copystat(source, temporary)
        os.chmod(temporary, stat.S_IMODE(os.stat(source).st_mode) | stat.S_IWUSR)
        if os.path.isfile(dest):
            os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
        try:
            os.replace(temporary, dest)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            shutil.copy2(temporary, dest)  # Its folder is a link to another drive.
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def is_same(one, other):
    """Whether two files have the same contents."""
    return filecmp.cmp(full(one), full(other), shallow=False)


def copy(source, dest, folder=None):
    """Make dest equal to source."""
    if not os.path.isfile(full(dest)) or not is_same(source, dest):
        replace(source, dest, folder)


def delete(path):
    path = full(path)
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        os.remove(path)
    except FileNotFoundError:
        pass  # Another target was faster.


class Stage:
    """The copies of one list."""

    def __init__(self, path):
        self.path = unix(os.path.abspath(path))
        self.build = os.path.dirname(os.path.dirname(os.path.dirname(self.path)))
        self.folder, self.entries = read_list(self.path)
        self.record_path = os.path.splitext(self.path)[0] + ".record"
        self.record = read_record(self.record_path)

    def others(self):
        """The entries of the other lists beside this one."""
        lists = os.path.dirname(self.path)
        for name in sorted(os.listdir(full(lists))):
            path = f"{lists}/{name}"
            if name.endswith(".txt") and path != self.path:
                yield from read_list(path)[1]

    def sources_elsewhere(self, target):
        """Yield the files that other targets copy to this place, or target if they read it."""
        for kind, source, dest in self.others():
            if target == source or kind == "directory" and target.startswith(source + "/"):
                yield target
            if kind == "directory" and target.startswith(dest + "/"):
                source, dest = source + target[len(dest):], target
            if dest == target and os.path.isfile(full(source)):
                yield source

    def find(self):
        """Map each copy to its source, and list everything that the copies are made from."""
        wanted, places, inputs = {}, {}, []
        for kind, source, dest in self.entries:
            if not source.startswith(self.build + "/"):
                # Its time tells that an older file or folder has taken the place of this one.
                inputs.append(os.path.dirname(source))
            for path, target in walk(source, dest, self.build) if kind == "directory" else [(source, dest)]:
                inputs.append(path)
                if target is None:
                    continue
                other = places.setdefault(os.path.normcase(target), path)
                if other == path:
                    wanted[target] = path
                elif not is_same(other, path):
                    raise Problem(f"{unix(other)} and {unix(path)} both go to {target}")
        return wanted, inputs

    def clean(self, wanted, sources):
        """Remove the copies that are not wanted any more, and the folders that this empties."""
        stale = [target for target in self.record if target not in wanted]
        # A folder can take the place of a file.
        folders = {target[:end] for target in wanted if stale
                   for end in range(len(target)) if target[end] == "/"}
        for target in stale:
            status = look(target)
            if (status is None or number(status) in sources
                    # Another target was faster, and has a folder in its place now.
                    or stat.S_ISDIR(status.st_mode)
                    or not target.startswith(self.build + "/")
                    # What something else has written since is not this script's to remove. Another time
                    # says little, because tools that restore a build directory can change all of them.
                    or self.record[target][1].split()[0] != str(status.st_size) and target not in folders
                    or any(self.sources_elsewhere(target))):
                continue
            patiently(delete, target)
            parent = os.path.dirname(target)
            while parent.startswith(self.folder + "/"):
                try:
                    os.rmdir(full(parent))
                except OSError:
                    break
                parent = os.path.dirname(parent)

    def update(self):
        """Bring the copies up to date, and return the paths that they depend on."""
        wanted, inputs = self.find()
        private = os.path.dirname(self.path)
        states = {path: look(path) for path in wanted.values()}
        for path, state in states.items():
            if state is None:
                raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
        self.clean(wanted, {number(state) for state in states.values()} - {None})
        result = {}
        try:
            for target, path in wanted.items():
                source, copied = states[path], look(target)
                if number(copied) and number(copied) == number(source):
                    continue  # It is where it should be, and no copy.
                both = origin(source, path), mark(copied)
                if copied is None or self.record.get(target) != both:
                    if copied is None:
                        self.add(path, target, private)
                    elif not patiently(is_same, path, target):
                        self.check(path, target, copied)
                        patiently(copy, path, target, private)
                    both = origin(look(path), path), mark(look(target))
                result[target] = both
        except BaseException:
            # The next run may have to remove what this one has copied.
            self.remember({**self.record, **result})
            raise
        self.remember(result)
        return list(dict.fromkeys(inputs + list(wanted)))

    def is_shared(self):
        """Whether something else can replace the copies without the build system noticing.

        That is another build with the same folder, or another configuration of this one.
        """
        if not f"{self.folder}/".startswith(self.build + "/"):
            return True
        folder, name = os.path.split(self.path)
        above, own = os.path.split(folder)
        return any(os.path.isfile(full(path)) and read_lines(path)[0][0] == self.folder
                   for path in (f"{above}/{other}/{name}" for other in os.listdir(full(above))
                                if other.startswith("resources-") and other != own))

    def remember(self, copies):
        write_text(self.record_path, "".join(
            f"{source}\t{copied}\t{target}\n" for target, (source, copied) in copies.items()))

    @staticmethod
    def add(path, target, private):
        """Make a copy where nothing is so far."""
        try:
            patiently(copy, path, target, private)
        except (FileExistsError, FileNotFoundError, NotADirectoryError):
            place = target
            while not os.path.lexists(full(place)):
                place = os.path.dirname(place)
            if os.path.isdir(full(place)):
                raise
            raise Problem(f"{unix(path)} goes to {target}, but {place} is a file. Delete it") from None

    def check(self, path, target, copied):
        """Stop if the place of a copy is not for this one."""
        if stat.S_ISDIR(copied.st_mode):
            raise Problem(f"{unix(path)} goes to {target}, but that is a folder. Delete it")
        for other in self.sources_elsewhere(target):
            if other != path and not is_same(other, path):
                raise Problem(f"{unix(other)} and {unix(path)} both go to {target}")


def stamps(path):
    """The stamps of a list. With Make, there is one for each state of the list."""
    folder, name = os.path.split(unix(os.path.splitext(path)[0]))
    pattern = re.compile(re.escape(name) + r"(-[0-9a-f]{8})?\.staged")
    return [f"{folder}/{other}" for other in os.listdir(full(folder)) if pattern.fullmatch(other)]


def forget(paths):
    """Remove the copies of lists that the project no longer has."""
    stages = [Stage(path) for path in paths]
    for stage in stages:
        os.remove(full(stage.path))  # so that it does not count for the others
    for stage in stages:
        try:
            stage.clean({}, set())
        except OSError:
            pass  # Somebody uses the file, and it does no harm.
        name = os.path.splitext(stage.path)[0]
        for path in (*stamps(stage.path), f"{name}.record", f"{name}.d"):
            if os.path.exists(full(path)):
                os.remove(full(path))


def write_depfile(path, output, inputs):
    def escape(name):
        name = unix(name).replace("$", "$$")
        return name.replace("#", "\\#").replace(" ", "\\ ")
    # Up to 3.26, CMake drops a list without a file, and Ninja would start this in every build. The command
    # depends on this script anyway.
    inputs = list(inputs) or [os.path.abspath(__file__)]
    write_text(path, "".join([f"{escape(output)}: ", *(f"\\\n  {escape(name)} " for name in inputs), "\n"]))


def main(*arguments):
    try:
        if arguments[0] == "--beside":
            folder = os.path.normpath(os.path.join(read_list(arguments[1])[0], arguments[2]))
            arguments = ("--into", unix(folder), *arguments[3:])
        if arguments[0] == "--into":
            for path in arguments[2:]:
                patiently(copy, path, f"{arguments[1]}/{os.path.basename(path)}")
        elif arguments[0] == "--forget":
            forget(arguments[1:])
        else:
            path, stamp, depfile = arguments
            stage = Stage(path)
            inputs = stage.update()
            os.makedirs(full(os.path.dirname(depfile)), exist_ok=True)
            write_depfile(depfile, stamp, inputs)
            for other in stamps(stage.path):
                if other != unix(os.path.abspath(stamp)):
                    delete(other)
            if stage.is_shared():
                delete(stamp)  # Without it, this runs in every build.
            else:
                # Last, because the build system compares its time with the copies.
                with open(full(stamp), "w", encoding="utf-8"):
                    pass
    except OSError as error:
        sys.exit(f"Cannot stage {unix(str(error.filename2 or error.filename))}: {error.strerror}")
    except Problem as error:
        sys.exit(f"Cannot stage the files: {error}.")


if __name__ == "__main__":
    main(*sys.argv[1:])

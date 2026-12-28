"""Copy the runtime files of a target beside it, and remove the ones it no longer lists.

usage: stage_files.py <list> <record> <depfile>
       stage_files.py --into <folder> <file>...

Each line of <list> is "file" or "directory", a source and a destination, separated by tabs.
The lists of all targets are in one folder. <record> remembers the size and time of both files
for every copy, so a run without a change reads no contents. <depfile> names every source,
directory and copy for the build system.

The second form only copies files into a folder. Programs in one folder can do that with the same
DLL at the same time.
"""

import filecmp
import os
import shutil
import stat
import sys
import time


def read_list(path):
    with open(path, encoding="utf-8") as file:
        return [line.rstrip("\n").split("\t") for line in file if line.strip()]


def walk(source, dest):
    """Yield each directory below source as (path, None) and each file as (path, copy)."""
    for folder, folders, files in os.walk(source):
        folders.sort()
        yield folder, None
        for name in sorted(files):
            path = os.path.join(folder, name)
            yield path, os.path.join(dest, os.path.relpath(path, source))


def identity(path):
    """Size and time of a file, or None without one."""
    try:
        status = os.stat(path)
    except OSError:
        return None
    return f"{status.st_size} {status.st_mtime_ns}"


def replace(source, dest):
    """Copy a file over another in one step, for programs that read it at the same time."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    temporary = f"{dest}.{os.getpid()}.tmp"
    try:
        shutil.copyfile(source, temporary)
        # The copy is an input as well. Ninja would run the script again for one that is newer
        # than the start of the script.
        shutil.copystat(source, temporary)
        os.chmod(temporary, stat.S_IMODE(os.stat(source).st_mode) | stat.S_IWUSR)
        if os.path.isfile(dest):
            os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
        os.replace(temporary, dest)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def copy(source, dest, tries=40):
    """Make dest equal to source. Windows refuses while another target does the same."""
    while True:
        tries -= 1
        try:
            if not os.path.isfile(dest) or not filecmp.cmp(source, dest, shallow=False):
                replace(source, dest)
            return
        except PermissionError:
            if not tries:
                raise
            time.sleep(0.05)


def read_record(path):
    """Map each copy to the identities of its source and of itself."""
    record = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            for line in file:
                source, dest, name = line.rstrip("\n").split("\t")
                record[name] = source, dest
    return record


def listed_elsewhere(target, list_path):
    """Whether another target in the same output folder still has this file among its data."""
    folder = os.path.dirname(list_path)
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.endswith(".txt") and not os.path.samefile(path, list_path):
            for kind, source, dest in read_list(path):
                if kind == "directory" and target.startswith(dest + "/"):
                    source, dest = source + target[len(dest):], target
                if dest == target and os.path.isfile(source):
                    return True
    return False


def stage(list_path, record):
    """Bring the copies up to date. Return the new record and the paths that it depends on."""
    inputs = []
    result = {}
    for kind, source, dest in read_list(list_path):
        for path, target in walk(source, dest) if kind == "directory" else [(source, dest)]:
            inputs.append(path)
            if target is None:
                continue
            target = target.replace(os.sep, "/")
            both = identity(path), identity(target)
            if both[1] is None or record.get(target) != both:
                copy(path, target)
                both = identity(path), identity(target)
            result[target] = both
    for target, (_, copied) in record.items():
        # A copy that something else has changed since is not this script's to remove.
        if (target not in result and identity(target) == copied
                and not listed_elsewhere(target, list_path)):
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            os.remove(target)
    return result, inputs + list(result)


def write_depfile(path, output, inputs):
    def escape(name):
        name = name.replace(os.sep, "/").replace("$", "$$")
        return name.replace("#", "\\#").replace(" ", "\\ ")
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        file.write(f"{escape(output)}:")
        file.writelines(f" \\\n  {escape(name)}" for name in inputs)
        file.write("\n")


def main(*arguments):
    try:
        if arguments[0] == "--into":
            for path in arguments[2:]:
                copy(path, f"{arguments[1]}/{os.path.basename(path)}")
            return
        list_path, record_path, depfile = arguments
        record, inputs = stage(list_path, read_record(record_path))
    except OSError as error:
        sys.exit(f"Cannot stage {error.filename}: {error.strerror}")
    # Last, because the build system compares its time with the copies.
    write_depfile(depfile, record_path, inputs)
    with open(record_path, "w", encoding="utf-8", newline="\n") as file:
        file.writelines(f"{source}\t{dest}\t{name}\n" for name, (source, dest) in record.items())


if __name__ == "__main__":
    main(*sys.argv[1:])

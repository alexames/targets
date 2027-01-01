"""Check that the files each target declares include only what the target may include.

  check_inputs.py <map>                    check every target, and list dependencies that no
                                           include needs
  check_inputs.py <map> <target> <policy>  check one target, then write the policy that
                                           compile_checked.py applies to its compiles, and
                                           <policy>.d with the files that this depends on

This reads the files and runs no compiler. It looks each name up on the include path as the
compiler does. It sees an include line whatever #if surrounds it, and misses one that needs a
macro from another file.
"""
import functools
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compile_checked import HOMES, Policy, expand, norm, values, violations  # noqa: E402

# Headers of C, C++ and the systems that a toolchain brings. A file of a project with such a name
# gets in the way wherever its folder is on the include path.
STANDARD = frozenset("""
algorithm any array atomic barrier bit bitset charconv chrono codecvt compare complex concepts
condition_variable contracts coroutine debugging deque exception execution expected filesystem
flat_map flat_set format forward_list fstream functional future generator hazard_pointer hive
initializer_list inplace_vector iomanip ios iosfwd iostream istream iterator latch limits linalg list
locale map mdspan memory memory_resource meta mutex new numbers numeric optional ostream print queue
random ranges ratio rcu regex scoped_allocator semaphore set shared_mutex simd source_location span
spanstream sstream stack stacktrace stdexcept stdfloat stop_token streambuf string string_view
strstream syncstream system_error text_encoding thread tuple type_traits typeindex typeinfo
unordered_map unordered_set utility valarray variant vector version
cassert ccomplex cctype cerrno cfenv cfloat cinttypes ciso646 climits clocale cmath csetjmp csignal
cstdalign cstdarg cstdbool cstddef cstdint cstdio cstdlib cstring ctgmath ctime cuchar cwchar cwctype
assert.h complex.h ctype.h errno.h fenv.h float.h inttypes.h iso646.h limits.h locale.h math.h setjmp.h
signal.h stdalign.h stdarg.h stdatomic.h stdbit.h stdbool.h stdckdint.h stddef.h stdint.h stdio.h
stdlib.h stdnoreturn.h string.h tgmath.h threads.h time.h uchar.h wchar.h wctype.h
aio.h alloca.h byteswap.h dirent.h dlfcn.h endian.h err.h execinfo.h fcntl.h features.h fnmatch.h
getopt.h glob.h grp.h iconv.h langinfo.h libgen.h link.h malloc.h memory.h netdb.h nl_types.h poll.h
pthread.h pwd.h sched.h search.h semaphore.h spawn.h strings.h syslog.h termios.h unistd.h utime.h
values.h wait.h wordexp.h
conio.h crtdbg.h crtdefs.h direct.h dos.h eh.h excpt.h intrin.h io.h mbstring.h new.h process.h sal.h
share.h tchar.h vadefs.h windows.h winsock.h winsock2.h
""".split())


def shown(path):
    """Spell a path as the file system and CMake do, which norm() does not on Windows."""
    if os.name == "nt":
        real = os.path.realpath(path)
        if norm(real) == path:
            path = real
    return path.replace(os.sep, "/")


def place(path, line=None):
    """Begin a message as compilers do, so that an editor can jump to the line."""
    if line is None:
        return f"{path}: error"
    return f"{path}({line}): error" if os.name == "nt" else f"{path}:{line}: error"


def displaces(path, name):
    return (f"{shown(path)} takes the place of the standard header <{name}>, because its folder is on "
            "the include path. Rename it, or keep the headers in a folder without it.")


class Inputs(Policy):
    """The map of the whole project, which can also explain a violation."""

    def __init__(self, filename):
        super().__init__(filename, functools.lru_cache(maxsize=None)(norm))
        self.other = {}  # Files declared for other platforms or configurations, owned as in self.owners
        for target, record in self.records.items():
            for scope in ("PRIVATE", "PUBLIC"):
                for path in values(record, "OTHER_" + scope):
                    self.other.setdefault(norm(path), {})[target] = scope
        # A target of targets_check_includes() is an ordinary one, whose headers need no declaration. It
        # offers those that it lists below its public include directories, unless a FILE_SET says which.
        self.ordinary = {name for name, record in self.records.items() if record.get("CHECKED") == "FOLDERS"}
        self.residents = {}  # Folder -> the ordinary libraries that list a file in it
        for name in self.ordinary:
            record = self.records[name]
            if record.get("TYPE") == "EXECUTABLE":
                continue
            inside = tuple(norm(root) + os.sep for root in values(record, "PUBLIC_ROOTS"))
            files = {key: values(record, key) for key in ("PUBLIC_HEADERS", "PRIVATE_FILES")}
            for path in files["PUBLIC_HEADERS"] + files["PRIVATE_FILES"]:
                self.residents.setdefault(os.path.dirname(norm(path)), set()).add(name)
            if files["PUBLIC_HEADERS"]:
                continue
            public = [path for path in files["PRIVATE_FILES"] if norm(path).startswith(inside)
                      and os.path.splitext(path)[1].lower() not in COMPILED]
            record["PUBLIC_HEADERS"] = ";".join(dict.fromkeys(public))
            record["PRIVATE_FILES"] = ";".join(path for path in files["PRIVATE_FILES"] if path not in public)
            for path in public:
                self.owners[norm(path)][name] = "PUBLIC"
        self.shared = {}  # Include directory -> the targets that have it, where an include told no owner
        # Where a project turned the checks off, others take its folders as they are. The library of a
        # schema rule is open, too, except for the folder that only the rule fills.
        self.unchecked = {name for name, record in self.records.items() if record.get("CHECKED") == "FALSE"}
        self.open = {}
        for name, record in self.records.items():
            if record.get("CHECKED"):
                home = record["HEADER_ROOT"]
                roots = values(record, "PUBLIC_ROOTS") + [home]
                if name not in self.unchecked:
                    inside = norm(home) + os.sep
                    roots = [root for root in roots if not (norm(root) + os.sep).startswith(inside)]
                self.open[name] = {"PUBLIC_ROOTS": ";".join(roots)}

    show = staticmethod(shown)
    project = functools.lru_cache(maxsize=None)(Policy.project)

    @functools.cached_property
    def namesakes(self):
        """The declared files by their names without the folders."""
        found = {}
        for path in self.owners:
            found.setdefault(os.path.basename(path).casefold(), []).append(path)
        return found

    @functools.lru_cache(maxsize=None)
    def canonical(self, path):
        """The path that a rule declares for a file, if another one leads there, too.

        A symbolic link gives a file a second path, and a compiler cache hands the shorter one to
        the compiler. macOS has volumes that ignore case, and so do the Windows drives in WSL.
        norm() does not know which one a path is on.
        """
        if path in self.owners or not os.path.isfile(path):
            return path
        for candidate in self.namesakes.get(os.path.basename(path).casefold(), ()):
            if candidate.casefold() != path.casefold():
                if real(candidate) == real(path):
                    return candidate
            elif os.path.isfile(candidate) and os.path.samefile(path, candidate):
                return candidate
        return path

    @functools.lru_cache(maxsize=None)
    def reach(self, target, public):
        """The targets whose headers are on the include path of target, or of its consumers.

        They are in the order in which CMake adds their folders.
        """
        found = {}
        stack = self.links(target, public)[::-1]
        while stack:
            name = stack.pop()
            if name not in found and name != target:
                found[name] = None
                record = self.records.get(name) or self.plain.get(name) or {}
                stack += values(record, "PUBLIC_DEPS")[::-1]
        return found

    @functools.lru_cache(maxsize=None)
    def presumed(self, path):
        """Whose a header is that nobody lists: {target: scope}, and the include directory that tells.

        The closest include directory of an ordinary target decides. Several can have the same one. Then
        the header belongs to the only library among them with files in the folder of the header, or in
        one above it.
        """
        found, longest = {}, 0
        for name in self.ordinary:
            for scope, key in (("PRIVATE", "PRIVATE_ROOTS"), ("PUBLIC", "PUBLIC_ROOTS")):
                length = self.closest(path, (self.records[name],), (key,))
                if length > longest:
                    found, longest = {}, length
                if length and length == longest:
                    found[name] = "PRIVATE" if self.records[name].get("TYPE") == "EXECUTABLE" else scope
        if len(found) > 1:
            folder = os.path.dirname(path)
            while len(folder) > longest:
                near = self.residents.get(folder)
                if near:
                    if len(near) == 1 and near <= set(found):
                        found = {name: found[name] for name in near}
                    break
                folder = os.path.dirname(folder)
        return found, path[:longest]

    def check(self, target, public, path):
        known = path in self.owners or path in self.other
        if not self.ordinary or known or self.provided(target, path):
            return super().check(target, public, path)
        owners, root = self.presumed(path)
        plain = self.closest(path, self.plain.values())
        # The folders of a rule or of a package can be closer.
        if not owners or len(root) <= self.closest(path, self.records.values(), HOMES) or len(root) < plain:
            return super().check(target, public, path)
        # A library without the checks can have the same directory, and its files are not known.
        if len(owners) > 1 or len(root) == plain:
            if target not in owners and set(owners).isdisjoint(self.links(target, public)):
                self.shared.setdefault(root, set()).update(owners)
            return None
        owner, scope = next(iter(owners.items()))
        if owner != target and scope == "PRIVATE" and self.records[owner].get("TYPE") == "EXECUTABLE":
            return None  # A program that has the folder of everything does not own it.
        return self.judge(target, public, path, owners)

    def unowned(self, target, public, path):
        if path in self.other:
            return (f"{self.show(path)} is declared for another platform or configuration. "
                    "Declare it in SOURCES for this one.")
        if self.provided(target, path):
            return None
        plain = self.plain if target in self.unchecked else {**self.plain, **self.open}
        lengths = {name: self.closest(path, (record,)) for name, record in plain.items() if name != target}
        longest = max(lengths.values(), default=0)
        libraries = []
        if longest and longest >= self.closest(path, self.records.values(), HOMES):
            libraries = [name for name, length in lengths.items() if length == longest]
        if any(name in self.reach(target, public) for name in libraries):
            return None
        library = " or ".join(map(self.label, libraries)) if len(libraries) < 4 else (
            f"the library that provides {self.show(path[:longest])}")
        homes = {name: self.closest(path, (record,), HOMES)
                 for name, record in self.records.items() if name == target or name not in self.unchecked}
        home = max(homes.values())
        if target in self.ordinary and not home and not libraries:
            return None
        if libraries and (longest > home or any(name in self.reach(target, False) for name in libraries)):
            return self.missing(target, public, path, library)
        holders = [name for name, length in homes.items() if length and length == home]
        if len(holders) == 1 and self.records[holders[0]].get("CHECKED") == "GENERATED":
            return f"undeclared file {self.show(path)}. {self.label(holders[0])} does not make it any more."
        whose = f" of {self.label(holders[0])}" if len(holders) == 1 and target not in holders else ""
        advice = f"Declare it in SOURCES{whose}"
        if libraries:
            advice += f", or depend on {library}"
        return f"undeclared file {self.show(path)}. {advice}."


class Scan(Inputs):
    """Resolves and judges include lines, which may belong to another platform."""

    def __init__(self, filename):
        super().__init__(filename)
        self.unresolved = set()  # Names that lead to no file on the include path
        self.names = {}  # Name that consumers write -> public headers
        self.included = {}  # Target -> the files that its include lines lead to
        folders = {name: [norm(root) + os.sep for key in ("HEADER_ROOT", "PUBLIC_ROOTS")
                          for root in values(record, key)] for name, record in self.records.items()}
        for path, owners in self.owners.items():
            for owner, scope in owners.items():
                if scope == "PUBLIC":
                    for root in folders[owner]:
                        if path.startswith(root):
                            self.names.setdefault(path[len(root):], set()).add(path)
        self.entries = {}  # Folder -> the declared files and folders in it, which may not exist yet
        for path in (*self.owners, *self.other):
            while True:
                folder, _, name = path.rpartition(os.sep)
                names = self.entries.setdefault(folder, set())
                if name.casefold() in names or not folder:
                    break
                names.add(name.casefold())
                path = folder

    def allowed(self, target, public):
        return self.links(target, public) + values(self.records[target], "OTHER_DEPS")

    def check(self, target, public, path):
        if path not in self.owners and path in self.other:
            return self.judge(target, public, path, self.other[path])
        return super().check(target, public, path)

    @functools.lru_cache(maxsize=None)
    def include_path(self, target):
        """The include directories of a compile of target, in the order that the compiler takes."""
        record = self.records[target]
        roots = values(record, "PRIVATE_ROOTS") or values(record, "PUBLIC_ROOTS")
        system = []
        for name in self.reach(target, False):
            record = self.records.get(name) or self.plain.get(name) or {}
            (system if record.get("IMPORTED") else roots).extend(values(record, "PUBLIC_ROOTS"))
        return list(dict.fromkeys(map(norm, roots + system)))

    @functools.lru_cache(maxsize=None)
    def listing(self, root):
        """What a directory holds, or will hold after the generators have run."""
        try:
            names = {entry.casefold() for entry in os.listdir(root)}
        except OSError:
            names = set()
        return names | self.entries.get(root, set())

    def look_up(self, roots, name):
        """Yield the files that name stands for in some directories."""
        parts = name.split(os.sep)
        for root in [""] if os.path.isabs(name) else roots:
            folder = root
            for part in parts:
                if root and part != os.pardir and part.casefold() not in self.listing(folder):
                    break
                folder = os.path.join(folder, part)
            else:
                path = self.canonical(norm(os.path.join(root, name)))
                if path in self.owners or path in self.other or os.path.isfile(path):
                    yield path

    @functools.lru_cache(maxsize=None)
    def search(self, target, name):
        """The file that name means on the include path of a target, or None."""
        return next(self.look_up(self.include_path(target), name), None)

    def issue(self, target, public, source, quoted, name):
        """Return what is wrong with an include line, or None."""
        name = norm(name)
        beside = quoted and next(self.look_up([norm(os.path.dirname(source))], name), None)
        path = beside or self.search(target, name)
        if not path and target in self.ordinary:
            return None  # An #if without the library that has it, or the compiler says so.
        if not path:
            self.unresolved.add(name)
            return self.advice(target, public, quoted, name)
        self.included.setdefault(target, set()).add(path)
        undeclared = path not in self.owners and path not in self.other
        if undeclared and not path.startswith(self.project(target)) and not (
                os.path.isabs(name) or os.pardir in name.split(os.sep)):
            return None  # An external SDK is the toolchain's business, unless a path leads there.
        problem = self.check(target, public, path)
        if beside or target in self.owners.get(path, {}):
            return problem
        if undeclared and problem:
            if name in STANDARD:
                return displaces(path, name)
            for hit in self.look_up(self.include_path(target), name):
                if hit in self.owners:
                    owner = self.label(min(self.owners[hit]))
                    return f"{problem} It takes the place of {shown(hit)} of {owner}."
        elif not problem and len(self.names.get(name, ())) > 1:
            uncertain = values(self.records[target], "UNCERTAIN_DEPS")
            direct = {dep for dep in self.links(target, False) if dep not in uncertain}
            rivals = {hit: self.label(min(owners)) for hit in self.look_up(self.include_path(target), name)
                      for owners in [direct.intersection(self.offers(hit))] if owners}
            if len(rivals) > 1:
                return "ambiguous include, of " + " or ".join(
                    f"{shown(hit)} of {owner}" for hit, owner in rivals.items())
        return problem

    def offers(self, path):
        """The targets that have a file among their public headers."""
        return [owner for owner, scope in self.owners.get(path, {}).items() if scope == "PUBLIC"]

    def advice(self, target, public, quoted, name):
        """Explain why the compiler will not find a name, if the project has such a file."""
        candidates = self.names.get(name, ())
        elsewhere = values(self.records[target], "OTHER_DEPS")
        if any(owner in elsewhere for path in candidates for owner in self.owners[path]):
            return None  # The code for that platform uses it.
        # A directory without declared headers is not on the include path. <name> may well be a
        # standard header.
        if quoted or os.sep in name:
            roots = [root for owner, keys in ((target, ("HEADER_ROOT", "SOURCE_ROOT")),
                                              *((dep, ("HEADER_ROOT",)) for dep in self.reach(target, False)))
                     for key in keys for root in map(norm, values(self.records.get(owner, {}), key))]
            for path in self.look_up(roots, name):
                if path in self.owners or path in self.other or path.startswith(self.project(target)):
                    return self.check(target, public, path)
        if candidates and not self.standard(name):
            return self.check(target, public, min(candidates))
        return None

    def standard(self, name):
        """Whether the toolchain has a header of this name, as far as can be told without it."""
        folders = values(self.header, "SYSTEM_ROOTS") + os.environ.get("INCLUDE", "").split(os.pathsep)
        return name in STANDARD or any(folder and os.path.isfile(os.path.join(folder, name))
                                       for folder in folders)

    def audit(self, target):
        """List the include lines of a target's files that it may not write."""
        errors = []
        record = self.records[target]
        files = [(key == "PUBLIC_HEADERS" and record.get("TYPE") != "EXECUTABLE", source)
                 for key in ("PUBLIC_HEADERS", "PRIVATE_FILES") for source in values(record, key)]
        seen = {norm(source) for _, source in files}
        for public, source in files:  # This grows in the loop.
            if os.path.splitext(source)[1].lower() not in CODE:
                continue  # A text, an icon or a shader can be listed as well.
            for number, quoted, name in includes_of(source):
                problem = self.issue(target, public, source, quoted, name)
                if problem:
                    errors.append(f"{place(shown(source), number)}: {target} includes {name}: {problem}")
            if target in self.ordinary:
                # Go on with the headers of the target that it does not list.
                for path in sorted(self.included.get(target, set()) - seen):
                    owners = {} if path in self.owners else self.presumed(path)[0]
                    if list(owners) == [target]:
                        files.append((owners[target] == "PUBLIC", path))
                    seen.add(path)
        return errors

    @functools.cached_property
    def offered(self):
        """The public headers of each target."""
        found = {}
        for path, owners in self.owners.items():
            for owner, scope in owners.items():
                if scope == "PUBLIC":
                    found.setdefault(owner, set()).add(path)
        return found

    def unused(self, target):
        """The dependencies that no include line of an audited target needs.

        This leaves out what cannot be told: libraries that offer no headers, those that only some
        configurations link, and those of a target that has no files to include anything.
        """
        record = self.records[target]
        if not values(record, "PUBLIC_HEADERS") + values(record, "PRIVATE_FILES"):
            return []
        included = self.included.get(target, set())
        found = []
        for name in dict.fromkeys(self.links(target, False)):
            if name in values(record, "UNCERTAIN_DEPS"):
                continue
            files = self.offered.get(name, set())
            # A package can offer its headers through another library that it links. An open library has
            # headers that no rule declares.
            folders, waiting, seen = set(), [name], set()
            while waiting:
                other = waiting.pop()
                if other not in seen:
                    seen.add(other)
                    library = self.plain.get(other) or self.open.get(other) or {}
                    folders.update(norm(root) + os.sep for root in values(library, "PUBLIC_ROOTS"))
                    if other in self.plain:
                        waiting += values(library, "PUBLIC_DEPS")
            if (files or name in self.plain and folders) and included.isdisjoint(files) and not any(
                    path.startswith(tuple(folders)) for path in included):
                found.append(self.label(name))
        return found

    def write_policy(self, filename, target):
        """Write the records that the compiles of one target need, with every path normalized."""
        def field(record, key):
            return f"{key}={';'.join(map(norm, values(record, key)))}"

        own = self.records[target]
        reachable = [target, *(name for name in self.reach(target, False) if name in self.records)]
        lines = [f"map={os.path.abspath(self.map)}"]
        for name in reachable:
            record = self.records[name]
            lines += [f"target={name}", f"PUBLIC_DEPS={record['PUBLIC_DEPS']}",
                      *(f"{key}={record.get(key, '')}" for key in ("TYPE", "CHECKED"))]
            keys = ["PUBLIC_HEADERS", "EXPORT_HEADER", "HEADER_ROOT", "SOURCE_ROOT", "PUBLIC_ROOTS",
                    "PROJECT_SOURCE_DIR", "PROJECT_BINARY_DIR"]
            if name == target:
                lines.append(f"PRIVATE_DEPS={record['PRIVATE_DEPS']}")
                keys += ["PRIVATE_FILES", "PRIVATE_ROOTS", "AUTOGEN_DIR"]
            lines += [field(record, key) for key in keys]
            if name == target:
                # With a cache, the compiler prints paths without the symbolic links in them.
                resolved = [f"{norm(os.path.realpath(root))}{os.sep}|{root}" for root in self.project(target)]
                lines.append("REAL_DIRS=" + ";".join(pair for pair in resolved if len(set(pair.split("|"))) > 1))
        # The folders of plain libraries stand for the files in them. Such a folder may also hold
        # those of unrelated rules.
        plain = [record for name, record in {**self.plain, **self.open}.items()
                 if name in self.reach(target, False)]
        lines += ["plain=", "PUBLIC_ROOTS=" + ";".join(dict.fromkeys(
            norm(root) for record in plain for root in values(record, "PUBLIC_ROOTS")))]
        shared = tuple(norm(root) + os.sep for record in self.plain.values()
                       for root in values(record, "PUBLIC_ROOTS"))
        nested = {norm(root) for name, record in self.records.items() if name not in reachable
                  for key in HOMES for root in values(record, key)
                  if (norm(root) + os.sep).startswith(shared)} if shared else ()
        lines += ["target=", f"HEADER_ROOT={';'.join(sorted(nested))}"]
        write(filename, "\n".join(lines) + "\n")
        # What the reachable targets declare decides, too.
        folder = os.path.dirname(os.path.abspath(self.map))
        inputs = [os.path.join(folder, "records", f"{name}.txt") for name in reachable]
        inputs += [os.path.join(folder, "plain.txt"), *values(own, "PUBLIC_HEADERS"),
                   *values(own, "PRIVATE_FILES")]
        if not all(map(self.standard, self.unresolved)):
            inputs.append(self.map)  # Any target may offer such a header one day.
        write_depfile(f"{filename}.d", filename, filter(os.path.isfile, inputs))


@functools.lru_cache(maxsize=None)
def real(path):
    return norm(os.path.realpath(path))


def write(filename, text):
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    with open(filename + ".tmp", "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.write(text)
    os.replace(filename + ".tmp", filename)


def write_depfile(filename, output, inputs):
    def escape(name):
        return name.replace(os.sep, "/").replace("$", "$$").replace("#", "\\#").replace(" ", "\\ ")
    write(filename, "".join([f"{escape(output)}:", *(f" \\\n  {escape(name)}" for name in inputs), "\n"]))


# The files that only a compile reads, not an include
COMPILED = frozenset(f".{name}" for name in """
    c cc cp cpp cxx c++ cu hip m mm rc s sx c++m ccm cppm cxxm ixx mpp mxx""".split())

# The files that can have include lines. A header may do without an extension.
CODE = frozenset(["", *(f".{name}" for name in """
    c cc cp cpp cxx c++ cu cuh hip m mm rc s sx c++m ccm cppm cxxm ixx mpp mxx
    h hh hm hp hpp hxx h++ def icc inc inl ipp tcc tpp txx""".split())])

DIRECTIVE = re.compile(r'^\s*#\s*(?:include|import|include_next)\s*([<"])([^">]+)[">]')
DEFINE = re.compile(r'^\s*#\s*define\s+(\w+)\s+([<"])([^">]+)[">]')
MACRO = re.compile(r'^\s*#\s*include\s+(\w+)\s*$')
CONTINUED = re.compile(r'^(?:[^\n]*\\\n)+[^\n]*', re.M)
TOKENS = re.compile(
    r'//[^\n]*|/\*.*?\*/'
    r'|R"([^()\\\s]{0,16})\(.*?\)\1"'
    r'|"(?:\\.|[^"\\\n])*"'
    r"|(?:(?<![0-9A-Fa-f])|(?<=u8))'(?:\\.|[^'\\\n])+'", re.S)


def without_comments(text):
    """The code without comments and raw strings, and with each directive on one line."""
    def join(match):
        lines = match.group()
        return lines.replace("\\\n", "") + "\n" * lines.count("\\\n")

    def clean(match):
        token = match.group()
        return token if token[0] in "\"'" else " " + "\n" * token.count("\n")

    return TOKENS.sub(clean, CONTINUED.sub(join, text))


def includes(text):
    """Yield (line, quoted, name) for each include line outside of comments and raw strings."""
    definitions = {}
    for line, directive in enumerate(without_comments(text).split("\n"), 1):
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


def includes_of(path):
    """Yield the include lines of a file, or none if it does not exist."""
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig", errors="replace") as file:
            yield from includes(file.read())


def explain(filename, target, edges, command):
    """Judge the includes of a compile with the whole project in view, and say what is wrong."""
    inputs = Inputs(filename)
    arguments = expand(command)
    after = arguments[arguments.index("-c") + 1:] if "-c" in arguments else []
    source = next((norm(os.path.abspath(name)) for name in after if name != "--"), "")
    problems = []
    for includer, path, owner, problem in violations(inputs, target, edges, command):
        name = os.path.basename(path)
        where = shown(includer or source) if includer or source else target
        if includer is None:
            if name in STANDARD:
                problems.append(f"{place(where)}: {displaces(path, name)}")
            continue
        line = None
        for number, _, spelled in includes_of(includer or source):
            if (os.sep + path).endswith(os.sep + norm(spelled).replace(os.pardir + os.sep, "")):
                line, name = number, spelled
                break
        problems.append(f"{place(where, line)}: {owner} includes {name}: {problem}")
    return problems


def main(filename, target=None, policy=None):
    scan = Scan(filename)
    problems = [issue for name in ([target] if target else scan.records) for issue in scan.audit(name)]
    if problems:
        return "Targets include violations:\n" + "\n".join(problems)
    unused = [] if target else [f"  {scan.label(name)}: {', '.join(found)}"
                                for name in scan.records for found in [scan.unused(name)] if found]
    if not target:
        for root, names in sorted(scan.shared.items()):
            names = sorted(map(scan.label, names))
            more = f" and {len(names) - 5} more" if len(names) > 5 else ""
            print(f"{shown(root)} is an include directory of {', '.join(names[:5])}{more}. The check cannot tell "
                  "whose some of the headers in it are. List them in a FILE_SET of their target.")
    if unused:
        print("No include needs these DEPENDENCIES. Remove them, unless something else does:")
        print("\n".join(unused))
    if policy:
        scan.write_policy(policy, target)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

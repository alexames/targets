#!/usr/bin/env python3
"""
CMake Dependency Regenerator

Scans CMakeLists.txt files, analyzes #include statements in source files,
and regenerates dependencies based on which targets provide which headers.

It adds what is missing, moves dependencies between PUBLIC and PRIVATE, and
takes out labels whose library is certainly gone, as far as git can tell. A
dependency that no include needs is only reported, because there are other
reasons for one; --prune removes it. Where several targets offer a header, only
some platforms need it, or only CMake can tell what a target has, this tool says
so and leaves the decision to the author.

Usage:
    python cmake_regenerate.py --source-dir Source --vcpkg-installed build/vcpkg_installed/x64-windows

It shows what it would change, and changes the files only with --write.
"""

import argparse
import contextlib
import functools
import io
import os
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple, Union

from check_inputs import STANDARD, includes, without_comments
from cmake_file_sync import (
    GitError,
    find_cmake_lists,
    find_missing_submodules,
    find_repository,
    locate_in_git,
    real_path,
    run_git_command,
    why_not_checked_out,
)
from cmake_parser import (
    ALL_RULE_KEYWORDS,
    LITERAL_KEYWORD,
    PLATFORM_SENTINELS,
    VISIBILITY_KEYWORDS,
    CMakeParseError,
    CMakeScript,
    Condition,
    CppBinary,
    CppTest,
    CppLibrary,
    CppTarget,
    FlatbuffersCppTarget,
    Project,
    Token,
    add_project_settings,
    escape_unprintable_output,
    evaluate,
    names_unknown_keyword,
    parse,
    parse_target,
    GeneratedFiles,
    names_rule,
    parse_genrule,
    parse_targets,
    project_of,
    read_as_spelled,
    read_cmake_file,
    resolve_entry,
    resolve_list_directory,
    strip_quotes,
    terms_of,
    write_cmake_file,
)
from vcpkg_scanner import (
    plain_name,
    scan_include_directory,
    scan_vcpkg_packages,
    scan_vcpkg_installed,
    target_for_header,
)

Target = Union[CppTarget, FlatbuffersCppTarget]


# =============================================================================
# Include Parsing
# =============================================================================

# An include that names a macro, and the import of a module. Only a compiler knows what these mean.
C_OPAQUE_RE = re.compile(r'^\s*#\s*include\s+[A-Za-z_]|^\s*(?:export\s+)?import\b\s*[\w:<"]')
FBS_INCLUDE_RE = re.compile(r'^\s*include\s*"([^"]+)"\s*;')


class Include(NamedTuple):
    """A name that a file includes."""
    file: str
    name: str
    quoted: bool = True  # Whether the compiler looks beside the file first


def read_c_includes(file_path: Path) -> Tuple[List[Include], bool]:
    """Read the names that a C/C++ file includes, and whether these are all.

    Raises:
        OSError: when the file cannot be read.
    """
    with open(file_path, 'r', encoding='utf-8-sig', errors='ignore') as f:
        text = f.read()
    found = list(includes(text))
    known = {line for line, _, _ in found}
    complete = not any(line not in known and C_OPAQUE_RE.match(code)
                       for line, code in enumerate(without_comments(text).split('\n'), 1))
    names = dict.fromkeys(Include(str(file_path), name, quoted) for _, quoted, name in found)
    return list(names), complete


def parse_fbs_includes(file_path: Path) -> List[str]:
    """Parse include "..." statements from a Flatbuffers schema file.

    One per line, indented or not, with a byte order mark before the first
    allowed for. An include inside a block comment is taken for one.
    """
    names = []
    try:
        with open(file_path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            for line in f:
                match = FBS_INCLUDE_RE.match(line)
                if match:
                    names.append(match.group(1))
    except (IOError, OSError) as e:
        print(f"Warning: Could not read {file_path}: {e}", file=sys.stderr)
    return names


# =============================================================================
# Target Registry
# =============================================================================

# Headers in these folders come with the system.
SYSTEM_FOLDERS = frozenset(('arpa', 'linux', 'mach', 'net', 'netinet', 'sys'))

# Those that add a directory, and those that add all directories below one
ADDING_COMMANDS = frozenset(("add_subdirectory", "import_subdirectory"))
IMPORTING_COMMANDS = frozenset(("import_all", "targets_import_all"))
# With only these commands, this tool knows every target that a CMakeLists.txt declares, because
# the name is in the call. That does not hold for include() and for functions of the project.
KNOWN_COMMANDS = frozenset("""
add_compile_definitions add_compile_options add_custom_command add_custom_target add_definitions
add_dependencies add_executable add_library add_link_options add_subdirectory add_test
cmake_minimum_required cmake_parse_arguments cmake_path cmake_policy configure_file
cpp_binary cpp_library cpp_target cpp_test else elseif embed_binary enable_language enable_testing
endforeach endfunction endif endmacro endwhile execute_process file find_file find_library
find_package find_path find_program flatbuffer_cpp_library foreach function genrule
get_directory_property get_filename_component get_property get_target_property grpc_cpp_library if
import_all import_dependencies import_subdirectory include_directories include_guard install
link_directories link_libraries list
macro mark_as_advanced math message option project protobuf_cpp_library return separate_arguments
set set_directory_properties set_property set_source_files_properties set_target_properties
set_tests_properties source_group string target_compile_definitions target_compile_features
target_compile_options target_include_directories target_link_directories target_link_libraries
target_link_options target_precompile_headers target_sources targets_codegen targets_configure
targets_deploy_skills targets_distribution targets_import_all targets_package targets_package_files
targets_resources targets_test unset while""".split())
# Those among them that declare targets which this tool does not register
DECLARING_COMMANDS = frozenset(("add_custom_target", "add_executable", "add_library", "embed_binary",
                                "grpc_cpp_library", "protobuf_cpp_library"))
# Those that leave variables alone
READING_COMMANDS = ADDING_COMMANDS | IMPORTING_COMMANDS | {
    "if", "elseif", "else", "endif", "while", "endwhile", "endforeach", "endfunction", "endmacro", "message"}
# Those that a condition, a loop or a call has to run
OPENING_COMMANDS = frozenset(("if", "foreach", "while", "function", "macro", "block"))
# How many combinations of conditions this tool tries before it only says that there are some
MOST_STATES = 500
# How many words a word with variables stands for at most, before this tool leaves it as it is
MOST_WORDS = 1000


class Addition(NamedTuple):
    """A call that adds a directory, or those below one."""
    folder: Path  # That of the file with the call
    condition: Condition  # When it runs, as CMakeScript.conditions tells it


class Assignment(NamedTuple):
    """The values that a command gives a variable."""
    scope: Path  # The folder below which they count
    folder: Path  # That of the file with the command
    position: Optional[int]  # The index of its `(` in there, or None in a function, which can run later
    values: List[str]
    only: bool  # Whether the variable has no other values right after it


@dataclass
class TargetRegistry:
    """
    Registry of all targets, with the files that they list and the headers that they offer.
    """
    # Root source directory, which the paths of the targets are relative to
    source_root: Path = field(default_factory=lambda: Path("."))
    # The name that the labels start with if the name of the project is not known
    namespace: str = ""
    targets: List[Target] = field(default_factory=list)
    # Map from a label to its targets. Two calls can have the same one, for two platforms.
    by_label: Dict[str, List[Target]] = field(default_factory=dict)
    # Expressions for the labels that only CMake knows, with their targets
    unclear_labels: List[Tuple[re.Pattern, Target]] = field(default_factory=list)
    # Map from a plain name to the targets of the project that have it
    by_name: Dict[str, List[Target]] = field(default_factory=dict)
    # Map from a header, as others include it, to the targets that offer it
    by_header: Dict[str, List[Target]] = field(default_factory=dict)
    # Map from the full path of a file to the targets that list it, and whether they offer it
    by_path: Dict[str, List[Tuple[Target, bool]]] = field(default_factory=dict)
    # Map from the name of a rule to the files that it makes
    rules: Dict[str, GeneratedFiles] = field(default_factory=dict)
    # Map from the full path of a directory to the calls that add it
    additions: Dict[str, List[Addition]] = field(default_factory=dict)
    # The calls that add what is below a directory. Those with a project add only what belongs to it.
    imports: List[Tuple[Path, Optional[Project], Addition]] = field(default_factory=list)
    # Map from a variable to what set() and the like give it
    variables: Dict[str, List[Assignment]] = field(default_factory=dict)
    # Names of variables that other commands can give a value
    written: Set[str] = field(default_factory=set)
    # Map from the name of a target to the calls of target_link_libraries() for it
    links: Dict[str, List[List[str]]] = field(default_factory=dict)
    # Map from a word to the calls of functions of the project that have it, each with its name
    others: Dict[str, List[Tuple[str, List[str]]]] = field(default_factory=dict)
    # Names of targets that other commands can give more headers
    changed: Set[str] = field(default_factory=set)
    # Map from the name of a target to the commands that can give it more files
    extended: Dict[str, List[str]] = field(default_factory=dict)
    # Names that other calls declare, or may declare, as targets
    other_names: Set[str] = field(default_factory=set)
    # Expressions for the names of targets in functions that a variable is a part of
    name_patterns: Set[str] = field(default_factory=set)
    # The CMakeLists.txt files in which no call can declare a target without this tool noticing
    understood: Set[str] = field(default_factory=set)
    # The full paths of the files that were read
    files: Set[str] = field(default_factory=set)
    # Files that could not be read, whose targets are therefore not known
    skipped: List[Path] = field(default_factory=list)
    # The dependencies that this run has added, under the id() of the target
    added: Dict[int, Set[str]] = field(default_factory=dict)
    # What the other files of the repository declare, once elsewhere() has read them
    rest: Optional["TargetRegistry"] = None

    def register_target(self, target: Target) -> None:
        """Register a target with its files and headers."""
        self.targets.append(target)
        for label in self._labels(target):
            self.by_label.setdefault(label, []).append(target)
            if "$" in label:
                self.unclear_labels.append((re.compile(name_pattern(label)), target))
        if not target.third_party:
            self.by_name.setdefault(target.target, []).append(target)
        for header in dict.fromkeys(self.get_headers(target)):
            self.by_header.setdefault(header, []).append(target)
        if isinstance(target, CppTarget) and not target.third_party:
            here = self.directory(target)
            for entries, folder, offered in (
                    (target.sources, target.source_directory_in(here), False),
                    (target.headers, target.header_directory_in(here), True)):
                for path in filter(None, (resolve_entry(entry, folder, here) for entry in entries)):
                    self.by_path.setdefault(full_path(path), []).append((target, offered))
        elif isinstance(target, FlatbuffersCppTarget):
            here = self.directory(target)
            for path in filter(None, (resolve_entry(entry, here, here) for entry in target.schemas)):
                self.by_path.setdefault(full_path(path), []).append((target, True))

    def directory(self, target: Target) -> Path:
        """The directory of the CMakeLists.txt that declares a target."""
        return self.source_root / (target.cmake_lists_path or "")

    def label(self, target: Target) -> str:
        """The name by which other files call a target. It has a $ where only CMake knows a part."""
        return self._labels(target)[0]

    def _labels(self, target: Target) -> List[str]:
        """The labels of a target, as the rules make them, with the usual one first."""
        if target.third_party:
            return [target.target]
        here = self.directory(target)
        project = target.project
        name = (project.name if project else None) or self.namespace
        root = self.source_root
        if project is not None and project.source_root is not None:
            root = project.source_root
        roots = [root]
        if isinstance(target, FlatbuffersCppTarget):
            roots.append(self.schema_root(target))
        elif target.namespace_root:
            roots = [resolve_list_directory(here, target.namespace_root)]
        labels = []
        for folder in roots:
            below = ["$"] if folder is None else folders_below(here, folder)
            labels.append('::'.join(filter(None, [name, *below, target.target])))
        return list(dict.fromkeys(labels))

    def schema_root(self, target: FlatbuffersCppTarget) -> Optional[Path]:
        """The directory that the headers of schemas mirror, or None when only CMake knows it."""
        here = self.directory(target)
        if target.schema_root:
            return resolve_list_directory(here, target.schema_root)
        root = self.source_root
        if target.project is not None and target.project.source_root is not None:
            root = target.project.source_root
        return root if is_inside(here, root) else here

    def get_headers(self, target: Target) -> List[str]:
        """All headers that a target offers, by the names that others include."""
        if isinstance(target, FlatbuffersCppTarget):
            # Flatbuffer targets provide both .fbs files and generated _generated.h files
            root = self.schema_root(target)
            schemas, made = self.split_generated(target.schemas)
            here = self.directory(target)
            paths = [resolve_entry(schema, here, here) for schema in schemas]
            # The build directory has the same folders as the source directory.
            paths += [here / path for path in made if path.endswith(".fbs")]
            names = []
            for path in filter(None, paths):
                if root is not None and is_inside(path, root):
                    names.append(os.path.relpath(full_path(path, False), full_path(root, False))
                                 .replace('\\', '/'))
            prefix = target.include_prefix.strip('/') + '/' if target.include_prefix else ''
            return names + [f"{prefix}{name.rpartition('.')[0] or name}_generated.h" for name in names]
        headers = list(target.headers)
        if target.export_header:
            headers.append(f"{target.target.lower()}_export.h")
        return headers

    def rule(self, entry: str) -> Optional[GeneratedFiles]:
        """The rule that an entry of a file list names, if it names one."""
        return self.rules.get(entry.split("::")[-1]) if names_rule(entry) else None

    def split_generated(self, entries: List[str]) -> Tuple[List[str], List[str]]:
        """Split a file list into its files, and the files that the rules in it make."""
        files = [entry for entry in entries if not self.rule(entry)]
        made = [path for entry in entries if self.rule(entry) for path in self.rule(entry).outputs]
        return files, made

    def register_generated_headers(self) -> None:
        """Map what rules make to the targets that offer it, once every rule is known."""
        for target in self.targets:
            if isinstance(target, CppTarget) and not target.third_party:
                for header in self.split_generated(target.headers)[1]:
                    self.by_header.setdefault(header, []).append(target)

    def meaning(self, dependency: str) -> List[Target]:
        """The registered targets that a dependency can mean."""
        if "::" not in dependency:
            return self.by_name.get(dependency) or self.by_label.get(dependency, [])
        found = self.by_label.get(dependency)
        if found is None and "$" not in dependency:
            found = [target for label, target in self.unclear_labels if label.fullmatch(dependency)]
        return found or []

    def canonical(self, dependency: str) -> str:
        """The label of the target that a dependency means, or the dependency itself."""
        labels = {self.label(target) for target in self.meaning(dependency)}
        return labels.pop() if len(labels) == 1 and "$" not in min(labels) else dependency

    def means(self, dependency: str, target: Target) -> bool:
        """Whether a dependency means a target, or another target of the same package."""
        if any(found is target for found in self.meaning(dependency)):
            return True
        if not target.third_party or not target.package:
            return False
        if dependency == target.target or dependency in target.package_targets:
            return True
        parts = [plain_name(part) for part in dependency.split('::')]
        package = plain_name(target.package)
        return bool(package) and len(parts) > 1 and package in parts + [''.join(parts)]

    def own_paths(self, target: Target, include: Include) -> List[Path]:
        """Where a compiler looks for a header before it looks at the libraries of a target."""
        here = self.directory(target)
        folders = [Path(include.file).parent] if include.quoted else []
        folders.append(here)
        if isinstance(target, CppTarget):
            folders += [target.source_directory_in(here), target.header_directory_in(here)]
            folders += [resolve_list_directory(here, folder) for folder in target.includes]
        return [folder / include.name for folder in folders if folder is not None]

    def find_offers(self, target: Target, include: Include) -> List[Target]:
        """Find the targets that offer a header, as a compiler would look for it.

        Returns:
            Those targets. Only the target itself if it lists the file, or offers a header of that
            name.
        """
        for number, path in enumerate(self.own_paths(target, include)):
            listed = self.by_path.get(full_path(path), [])
            if any(lister is target for lister, _ in listed):
                return [target]
            if include.quoted and number == 0 and os.path.isfile(path):
                return [lister for lister, offered in listed if offered]
        offers = self.by_header.get(include.name.replace('\\', '/'), [])
        if any(offer is target for offer in offers):
            return [target]
        declared = [offer for offer in offers if any(self.means(dependency, offer)
                                                     for dependency in target.get_all_dependencies())]
        if not declared and self._lists(target, include.name):
            return [target]
        if not include.quoted and include.name in STANDARD:
            # The system has this header, too. A library only hides that from those that use it.
            return [offer for offer in offers if offer.third_party or offer in declared]
        return offers

    def _lists(self, target: Target, header: str) -> bool:
        """Whether a target lists a header that a folder under its INCLUDES can give this name.

        A variable can also stand for that folder, or for the header.
        """
        if not isinstance(target, CppTarget):
            return False
        here = self.directory(target)
        end = '/' + header.replace('\\', '/')
        for entries, folder in ((target.sources, target.source_directory_in(here)),
                                (target.headers, target.header_directory_in(here))):
            for entry in entries:
                path = resolve_entry(entry, folder, here) if target.includes else None
                words = self.words_of(entry, here, position_of(target))[0] if '$' in entry else []
                if any(f'/{word}'.endswith(end) for word in [path and full_path(path, False), *words]):
                    return True
        return False

    def hidden_places(self, target: Target, header: str) -> List[str]:
        """What can give a target a header of its own without this tool seeing it.

        That only matters for a name such as config.h. One with a folder tells whose header it is.
        """
        if not isinstance(target, CppTarget) or '/' in header:
            return []
        here = self.directory(target)

        def hides(entry: str) -> bool:
            if '$' in entry:
                return not self.words_of(entry, here, position_of(target))[1]
            rule = self.rule(entry)
            return names_rule(entry) and not (rule and rule.complete)

        return [*filter(hides, target.headers + target.sources),
                *(folder for folder in target.includes if resolve_list_directory(here, folder) is None)]

    def _hands_on(self, library: Target) -> List[Tuple[str, Optional[int]]]:
        """What a library hands on to its users, as its call and target_link_libraries() name it.

        Each comes with what words_of() needs for its variables.
        """
        if isinstance(library, FlatbuffersCppTarget):
            names = library.dependencies
        else:
            names = library.public_dependencies
        result: List[Tuple[str, Optional[int]]] = [(name, position_of(library)) for name in names]
        for call in self.links.get(library.target, []):
            public = True
            for word in call:
                if word in LINK_GROUPS:
                    public = LINK_GROUPS[word]
                elif public:
                    result.append((word, None))
        return result

    def handed_on(self, target: Target, offers: List[Target]) -> Tuple[Set[str], Set[str]]:
        """The dependencies of a target that hand on a package that offers a header.

        Returns:
            Those that do so, and those that may do so. A package can bring others with it.
        """
        packages = [offer for offer in offers if offer.third_party]

        def look(dependency: str, seen: Set[int]) -> Tuple[bool, bool]:
            does = may = False
            for library in self.meaning(dependency):
                if library.third_party or id(library) in seen:
                    continue
                seen.add(id(library))
                here = self.directory(library)
                for entry, position in self._hands_on(library):
                    texts, known = self.words_of(entry, here, position)
                    may = may or not known
                    for name in set(re.findall(r'[\w.+-]+(?:::[\w.+-]+)*', ' '.join(texts))):
                        if any(self.means(name, offer) for offer in packages):
                            does = True
                        elif any(not other.third_party for other in self.meaning(name)):
                            more = look(name, seen)
                            does, may = does or more[0], may or more[1]
                        elif '::' in name and name != 'Threads::Threads':
                            may = True
            return does, may

        found: Tuple[Set[str], Set[str]] = (set(), set())
        for dependency in target.get_all_dependencies() if packages else []:
            for names, holds in zip(found, look(dependency, set())):
                if holds:
                    names.add(self.canonical(dependency))
        return found

    def why_missing(self, library: Target, target: Target) -> str:
        """When a library is not there although its user is, or an empty string if that cannot be."""
        if library.third_party:
            return ''
        # As the file of the user runs, so do those around it that call project().
        tops = {full_path(project.directory) for project in projects_around(self.directory(target))}

        @functools.lru_cache(maxsize=None)
        def calls_for(folder: Path, by_label: bool) -> List[Addition]:
            """The calls that can add a directory, or none if it is there without one.

            A label imports any directory of the project. So if the only calls for it are those that
            import all of them, their conditions do not matter to who has the label.
            """
            owner = project_of(folder.parent)
            found, every = list(self.additions.get(full_path(folder), [])), []
            for root, of, call in self.imports:
                if folder != root and is_inside(folder, root) and of in (None, owner):
                    (every if of and absolute(of.source_root) == root else found).append(call)
            return found + every if found or not by_label or owner != target.project else []

        def is_there(calls: List[Addition], by_label: bool, known: Dict[str, bool]) -> Union[bool, str]:
            """Whether one of some calls runs, or a term that this depends on."""
            result: Union[bool, str] = False
            seen: Set[str] = set()
            for call in calls:
                holds = evaluate(call.condition, known)
                folder = full_path(call.folder)
                if holds is not True:
                    result = result or holds
                elif folder not in seen:
                    seen.add(folder)
                    more = [] if folder in tops else calls_for(call.folder, by_label)
                    if not more:
                        return True
                    calls += more
            return result

        # Look for values of the terms with the user, but without the library. Few terms come first.
        given = {f'TARGET {name}': False for name in (library.target, self.label(library))}
        if isinstance(target, CppTest):
            given['BUILD_TESTING'] = True
        states = [given]
        for known in states:
            offered = is_there([Addition(absolute(self.directory(call)), call.condition)
                                for call in self.by_label.get(self.label(library)) or [library]], True, known)
            used = is_there([Addition(absolute(self.directory(target)), target.condition)], False, known)
            if offered is True or used is False:
                continue
            if not offered and used is True:
                terms = [term if value else f'NOT {term}' for term, value in known.items() if term not in given]
                return f"it is missing if({' AND '.join(terms)})" if terms else ''
            if len(states) > MOST_STATES:
                return 'a condition can leave it out'
            states += [{**known, str(offered or used): value} for value in (False, True)]
        return ''

    def offers_more(self, target: Target, seen: Optional[Set[int]] = None) -> bool:
        """Whether a target can offer headers that this tool does not see."""
        seen = set() if seen is None else seen
        if id(target) in seen or target.third_party:
            return False
        seen.add(id(target))
        if target.unknown_keywords or target.target in self.changed:
            return True
        if isinstance(target, FlatbuffersCppTarget):
            entries = target.schemas
            public = target.dependencies
            if self.schema_root(target) is None:
                return True
        else:
            entries = target.headers
            public = target.public_dependencies
            if target.includes or "HEADER_DIR" in target.unknown_directories(self.directory(target)):
                return True
        if any("$" in entry or names_rule(entry) and not (self.rule(entry) and self.rule(entry).complete)
               for entry in entries):
            return True
        # A library can hand on the headers of a package.
        return any(not self.meaning(dependency) or any(self.offers_more(other, seen)
                                                       for other in self.meaning(dependency))
                   for dependency in public)

    def may_offer(self, dependency: str, unknown: Set[Include]) -> bool:
        """Whether one of the includes that no target offers can still need a dependency."""
        for target in self.meaning(dependency):
            # An include directory can shorten the name, and the folder of the headers can be a part
            # of it.
            names = ['/' + header.lower() for header in self.get_headers(target)]
            folder = None
            if isinstance(target, CppTarget) and not target.third_party:
                here = self.directory(target)
                folder = target.header_directory_in(here)
                names += [full_path(path).lower() for path in
                          filter(None, (resolve_entry(entry, folder, here) for entry in target.headers))]
            for include in unknown:
                listed = self.by_path.get(full_path(Path(include.file).parent / include.name), [])
                if any(lister is target for lister, _ in listed):
                    return True
                end = '/' + include.name.replace('\\', '/').lower()
                if any(name.endswith(end) for name in names):
                    return True
                if folder is not None and os.path.isfile(folder / include.name):
                    return True  # It is among the headers of the target, which does not list it.
            if unknown and self.offers_more(target):
                return True
        return False

    def places_of(self, label: str) -> List[Path]:
        """The CMakeLists.txt files that a label of the project can come from.

        A library outside of the source root, such as one in the top directory, has no folder in its
        label, so nothing tells where it is.
        """
        name, *folders = label.split('::')
        roots = {project.source_root for project in {other.project for other in self.targets
                                                     if not other.third_party} if project
                 and project.name == name}
        if name == self.namespace:
            roots.add(self.source_root)
        if len(folders) < 2 or None in roots:
            return []
        return sorted(root.joinpath(*folders[:-1], 'CMakeLists.txt') for root in roots)

    def elsewhere(self) -> "TargetRegistry":
        """What those CMake files of the repository, and of the submodules that it has checked out,
        declare that this run does not read otherwise.

        If git cannot list them, the result has a path under `skipped`.
        """
        if self.rest is None:
            self.rest = TargetRegistry(source_root=self.source_root, namespace=self.namespace)
            repository = find_repository(self.source_root)
            listed = ''
            for kinds in (('--cached', '--others', '--exclude-standard'), ('--cached', '--recurse-submodules')):
                if kinds[-1] == '--recurse-submodules' and not os.path.isfile(repository / '.gitmodules'):
                    continue
                files = repository and ask_git(repository, 'ls-files', '-z', *kinds, '--', '*.cmake',
                                               '*CMakeLists.txt')
                if not files:
                    self.rest.skipped.append(self.source_root)
                    return self.rest
                listed += files
            # What this run has read can have been reached through a link.
            files = {full_path(Path(real_path(file))) for file in self.files}
            repository = Path(real_path(repository))
            for path in sorted(repository / name for name in set(listed.split('\0')) - {''}):
                if path.is_file() and full_path(path) not in files:
                    with contextlib.redirect_stderr(io.StringIO()):
                        parse_cmake_directory(path, self.source_root, self.rest)
        return self.rest

    def is_undeclared(self, dependency: str) -> bool:
        """Whether nothing declares a label of the project, as far as this tool can tell.

        Its folder has no CMakeLists.txt then, or one that this tool understands and that declares no
        such target, and neither does any other file of the repository.
        """
        target = dependency.split('::')[-1]
        if (not re.fullmatch(r'[\w.+-]+(?:::[\w.+-]+){2,}', dependency) or self.skipped
                or self._can_declare(dependency) or target in self.other_names
                or any("$" in self.label(other) for other in self.by_name.get(target, []))
                or any(re.fullmatch(pattern, target) for pattern in self.name_patterns)):
            return False
        places = self.places_of(dependency)
        return bool(places) and all(
            not os.path.isfile(file) or full_path(file) in self.understood for file in places
        ) and not self.elsewhere()._can_declare(dependency)

    def _can_declare(self, label: str) -> bool:
        """Whether a rule, or another command that has the label, can declare it."""
        if self.meaning(label):
            return True
        # A name such as ${space}::${name}, as functions of any project have it, tells nothing.
        names = [name for name in self.other_names
                 if '::' in name and re.search(r'\w', re.sub(r'\$\{[^{}]*\}', '', name))]
        return any(re.fullmatch(name_pattern(name).replace('.+', '[^:]+'), label) for name in names)

    def why_unsure(self, label: str, found: "Analysis") -> Optional[str]:
        """Why a label that nothing declares may not mean a library that is gone.

        Args:
            label: The label.
            found: What the files of the target with this dependency told.

        Returns:
            The reason, or an empty string if it is only that no commit is known to have had it. None if
            one had it, so that the library certainly is gone.
        """
        name = label.split('::')[-1]
        rest = self.elsewhere()
        former: List[Target] = []
        for file in self.places_of(label):
            repository, path = locate_in_git(str(file))
            if repository is None:
                return ''
            reason = not os.path.isfile(file) and why_not_checked_out(path, repository)
            if reason:
                return reason
            for module in find_missing_submodules(repository):
                return f"the submodule {module} is not checked out"
            former += self._find_former(file, name)
        if not former or rest.skipped or name in rest.by_name or name in rest.other_names:
            return ''
        # Another build, or a folder that git ignores, can have the library now.
        for include in sorted(found.unknown):
            if any(self._can_have_offered(target, include) for target in former):
                return f"{os.path.basename(include.file)} still includes {include.name}"
        if found.unread:
            return f"this tool cannot tell what {found.unread[0]} includes"
        return None

    def _find_former(self, file: Path, name: str) -> List[Target]:
        """The calls that have declared a target in a CMakeLists.txt, as far as the last commits show."""
        repository, path = locate_in_git(str(file))
        found: List[Target] = []
        if repository is None:
            return found
        path = path[len(repository.as_posix().rstrip('/')) + 1:]
        # The last commits that have changed how often the file has the name
        for commit in ask_git(repository, '-c', 'log.showSignature=false', 'log', '-3', '--format=%H',
                              '--full-history', f'-S{name}', '--', f':(top,literal){path}').split():
            with contextlib.suppress(CMakeParseError):
                text = ask_git(repository, 'show', f'{commit}:{path}')
                found += [target for target in parse_targets(text, os.path.abspath(file.parent), [])
                          if target.target == name]
        for target in found:
            target.project = project_of(file.parent)
        return found

    def _can_have_offered(self, former: Target, include: Include) -> bool:
        """Whether a former library can have had a header."""
        name = '/' + include.name.replace('\\', '/').lower()
        entries = former.schemas if isinstance(former, FlatbuffersCppTarget) else former.headers
        if isinstance(former, CppTarget) and former.includes:
            name = name[name.rindex('/'):]  # Any folder can have come before it.
        return any('$' in entry or names_rule(entry) for entry in entries) or any(
            f'/{header}'.lower().endswith(name) for header in self.get_headers(former))

    def rename_target(self, old_name: str, new_name: str) -> bool:
        """Give the target of a package the name that the author knows."""
        found = [target for target in self.by_label.get(old_name, []) if target.third_party]
        for target in found:
            self.by_label[old_name].remove(target)
            target.target = new_name
            target.package_targets = [new_name]
            self.by_label.setdefault(new_name, []).append(target)
        return bool(found)

    def words_of(self, entry: str, here: Path, before: Optional[int] = None,
                 seen: Optional[Set[int]] = None) -> Tuple[List[str], bool]:
        """The words behind the variables of an entry, and whether these are all known.

        Args:
            entry: The entry.
            here: The folder of the CMakeLists.txt that has it.
            before: The index of the `(` of its call, if it counts what a variable has there. Without
                this, all values count.
            seen: The id() of each assignment that this has looked at.
        """
        seen = set() if seen is None else seen
        words = [entry]
        known = not re.search(r'\$(?:ENV|CACHE)\{', entry)
        for name in re.findall(r'\$\{([^${}]+)\}', entry):
            if name.startswith(('CMAKE_', 'PROJECT_')):
                continue
            found = self._assignments_to(name, here, before)
            known = known and any(item.values for item in found) and name not in self.written
            for item in found:
                if id(item) in seen:
                    continue
                seen.add(id(item))
                for value in item.values:
                    more, sure = self.words_of(value, item.folder, item.position, seen)
                    words += more
                    known = known and sure
        return words, known

    def _assignments_to(self, name: str, here: Path, before: Optional[int]) -> List[Assignment]:
        """What can have given a variable the values that it has at a place of a CMakeLists.txt."""
        found = [item for item in self.variables.get(name, []) if is_inside(here, item.scope)]
        if before is None:
            return found
        always: List[Assignment] = []
        above: List[Assignment] = []
        same: List[Assignment] = []
        for item in found:
            if item.position is None or not is_inside(here, item.folder):
                always.append(item)  # From a function, or from a folder below
            elif full_path(item.folder) != full_path(here):
                above.append(item)
            elif item.position < before:
                same = [item] if item.only else same + [item]
        return always + same + ([] if same and same[0].only else above)

    def reaches(self, start: Target, goal: Target) -> bool:
        """Whether a target depends on another one, directly or not."""
        seen: Set[int] = set()
        stack = [start]
        while stack:
            target = stack.pop()
            if target is goal:
                return True
            if id(target) not in seen:
                seen.add(id(target))
                for name in {*target.get_all_dependencies(), *self.added.get(id(target), ())}:
                    stack += self.meaning(name)
        return False


def position_of(target: Target) -> Optional[int]:
    """Where the call of a target is among the tokens of its file, as words_of() needs it."""
    return target.statement.paren_open.index if target.statement else None


def expand(word: str, values: Dict[str, List[str]]) -> List[str]:
    """The words that one stands for, given the values of some variables."""
    before, _, rest = word.partition('${')
    name, end, rest = rest.partition('}')
    if not end:
        return [word]
    found, more = values.get(name, [f'${{{name}}}']), expand(rest, values)
    if len(found) * len(more) > MOST_WORDS:
        return [word]  # A text that has several lists, and no name of a directory.
    return [before + value + other for value in found for other in more]


def directories_of(word: str, values: Dict[str, List[str]], condition: Condition) -> List[str]:
    """The directories that a word names in a call with a condition. If this does not hold while a variable is
    empty, as if(EXTRA) with Plugins/${EXTRA}, the user gives that part, so the word does not mean Plugins."""
    def is_empty(text: str) -> bool:
        return [''] in (values.get(text), expand(strip_quotes(text), values))

    empty = {name for name in re.findall(r'\$\{(\w+)\}', word) if values.get(name) == ['']}
    known = {}
    for term in terms_of(condition):
        if empty.isdisjoint(re.findall(r'\w+', term)):
            continue
        left, operator, right, *_ = [*re.split(' (STREQUAL|IN_LIST|MATCHES) ', term), '', '']
        if operator == 'MATCHES' and is_empty(left):
            with contextlib.suppress(re.error):
                known[term] = re.search(strip_quotes(right), '') is not None
        elif operator == 'STREQUAL' and is_empty(right):
            known[term] = is_empty(left)
        elif is_empty(left):
            known[term] = False
    return [] if known and evaluate(condition, known) is False else list(filter(None, expand(word, values)))


def projects_around(folder: Path) -> List[Project]:
    """The projects that a directory is in. The closest one comes first."""
    found: List[Project] = []
    project = project_of(folder)
    while project is not None and project not in found:  # Above the root of a drive, there is the root again.
        found.append(project)
        project = project_of(project.directory.parent)
    return found


def entries_of(words: List[str]) -> List[str]:
    """The entries of a list that has some words, as set() makes it."""
    return [entry for word in words for entry in word.split(';') if entry]


def ask_git(repository: Path, *arguments: str) -> str:
    """What git prints about a repository, or an empty string if it fails."""
    try:
        result = run_git_command(list(arguments), cwd=repository)
    except GitError:
        return ''
    return result.stdout if result.returncode == 0 else ''


def name_pattern(name: str) -> str:
    """An expression for the names that one with variables in it can stand for."""
    return '.+'.join(re.escape(part) for part in re.split(r'\$(?:\{[^{}]*\})?', name))


def full_path(path: Path, normcase: bool = True) -> str:
    """A path to compare with others, or to compute with if the case shall stay."""
    path = os.path.abspath(path)
    return (os.path.normcase(path) if normcase else path).replace('\\', '/')


def absolute(path: Path) -> Path:
    """A path without `..` and links left as they are."""
    return Path(os.path.abspath(path))


def is_inside(path: Path, folder: Path) -> bool:
    """Whether a path is a folder or something in it."""
    return (full_path(path) + '/').startswith(full_path(folder).rstrip('/') + '/')


def folders_below(path: Path, root: Path) -> List[str]:
    """The names of the folders that lead from one to another, or none if it is elsewhere."""
    if not is_inside(path, root) or not os.path.isdir(root):
        return []
    below = full_path(path, False)[len(full_path(root, False).rstrip('/')) + 1:]
    return below.split('/') if below else []


# =============================================================================
# Dependency Analysis
# =============================================================================

@dataclass
class Analysis:
    """What the files of a target tell about its dependencies."""
    # Labels of registered targets, or dependencies as the target declares them
    public: Set[str] = field(default_factory=set)
    private: Set[str] = field(default_factory=set)
    # Declared dependencies that are needed, but which group they belong to cannot be told
    kept: Set[str] = field(default_factory=set)
    # Every include that no target offers
    unknown: Set[Include] = field(default_factory=set)
    # (package, its most likely target, include) for those that need a package without telling
    # which target of it
    unnamed: Set[Tuple[str, str, Include]] = field(default_factory=set)
    # What the author has to decide, as (include, reason)
    open: Set[Tuple[Include, str]] = field(default_factory=set)
    # What can include more than this tool sees
    unread: List[str] = field(default_factory=list)
    # Declared dependencies whose library is gone, those that nothing seems to declare, and those that
    # no include needs
    gone: List[str] = field(default_factory=list)
    undeclared: List[str] = field(default_factory=list)
    unneeded: List[str] = field(default_factory=list)


# Files that a list can hold and that include nothing
OTHER_EXTENSIONS = {'.rc', '.ico', '.def', '.manifest', '.natvis', '.txt', '.md', '.json'}


def list_includes(
    entries: List[str],
    directory: Optional[Path],
    here: Path,
    unread: List[str]
) -> List[Include]:
    """Read the includes of one of a target's file lists.

    Args:
        entries: The entries of the list, as the target declares them.
        directory: What they resolve against, from CppTarget.header_directory
            or source_directory.
        here: Directory of the CMakeLists.txt.
        unread: Gets the entries that this tool cannot read, and files that
            can include more than it sees.

    Returns:
        One per name that each file includes, with the file spelled as
        resolved.
    """
    found: List[Include] = []
    for entry in entries:
        path = resolve_entry(entry, directory, here)
        try:
            names, complete = read_c_includes(path) if path is not None else ([], False)
        except OSError:
            names, complete = [], False
        found.extend(names)
        if not complete and os.path.splitext(entry)[1].lower() not in OTHER_EXTENSIONS:
            unread.append(entry)
    return found


def analyze_target_dependencies(
    target: Target,
    registry: TargetRegistry,
    verbose: bool = False
) -> Analysis:
    """Analyze a target's source files to determine dependencies."""
    result = Analysis()
    if target.third_party:
        return result

    here = registry.directory(target)
    result.unread += target.unknown_keywords
    result.unread += [f"{command}()" for command in registry.extended.get(target.target, [])]

    # What public files include needs a public dependency, and what others do a private one.
    public: List[Include] = []
    private: List[Include] = []
    # Map from a file that is only for some platforms to their names
    limited: Dict[str, Set[str]] = {}
    if isinstance(target, FlatbuffersCppTarget):
        schemas, made = registry.split_generated(target.schemas)
        for schema in schemas:
            path = resolve_entry(schema, here, here)
            if path is None or not os.path.isfile(path):
                result.unread.append(schema)
            else:
                public += [Include(str(path), name) for name in parse_fbs_includes(path)]
    else:
        source_dir, header_dir = target.source_directory_in(here), target.header_directory_in(here)
        headers, made_headers = registry.split_generated(target.headers)
        sources, made = registry.split_generated(target.sources)
        made += made_headers
        public = list_includes(headers, header_dir, here, result.unread)
        private = list_includes(sources, source_dir, here, result.unread)
        for entries, folder in ((headers, header_dir), (sources, source_dir)):
            limited.update((str(resolve_entry(entry, folder, here)), target.platforms[entry])
                           for entry in entries if '' not in target.platforms.get(entry, {''}))
        for group, entry in target.precompiled:
            found = public if group == 'public' else private
            name = entry.strip('<>"')
            folders = [folder for folder in (header_dir if group == 'public' else source_dir, here)
                       if (path := resolve_entry(name, folder, here)) is not None and os.path.isfile(path)]
            if folders and entry[:1] not in '<"':
                found += list_includes([name], folders[0], here, result.unread)
            elif read_as_spelled(name):
                found.append(Include(str(here / "CMakeLists.txt"), name, False))
            else:
                result.unread.append(entry)
    # Nothing tells what the files that rules make include.
    result.unread += made

    every = [(include, group) for names, group in ((public, result.public), (private, result.private))
             for include in names if include.name not in made]
    # What all platforms need comes first.
    for include, group in sorted(every, key=lambda item: item[0].file in limited):
        offers = registry.find_offers(target, include)
        if offers:
            _add_provider(target, offers, include, group, registry, result, limited.get(include.file))
            continue
        if include.name in STANDARD or include.name.split('/')[0] in SYSTEM_FOLDERS:
            continue
        result.unknown.add(include)
        if any(map(os.path.isfile, registry.own_paths(target, include))):
            result.unread.append(include.name)
    result.private -= result.public

    if verbose and (result.public or result.private):
        print(f"  {target.target}:")
        if result.public:
            print(f"    Public: {', '.join(sorted(result.public))}")
        if result.private:
            print(f"    Private: {', '.join(sorted(result.private))}")

    return result


def _add_provider(
    target: Target,
    offers: List[Target],
    include: Include,
    group: Set[str],
    registry: TargetRegistry,
    result: Analysis,
    platforms: Optional[Set[str]] = None
) -> None:
    """Note that an include needs one of the targets that offer the header.

    What the target already declares is taken to be right, such as the second of two libraries with
    the same header. This tool only adds a dependency if there is no doubt about it, so not if the
    file that needs it is only for some platforms, or if a condition can leave out the library.
    """
    if any(offer is target for offer in offers):
        return
    declared = {registry.canonical(dependency) for dependency in target.get_all_dependencies()
                if any(registry.means(dependency, offer) for offer in offers)}
    doubtful: Set[str] = set()
    if not declared:
        declared, doubtful = registry.handed_on(target, offers)
    if declared:
        (group if len(declared) == 1 else result.kept).update(declared)
        return

    # A program cannot be linked, and the project's own libraries come before those of packages.
    libraries = [offer for offer in offers if not isinstance(offer, (CppBinary, CppTest))]
    if not libraries:
        program = min(registry.label(offer) for offer in offers)
        result.open.add((include, f"{program} offers it, which is a program. Move it into a library."))
        return
    libraries = [offer for offer in libraries if not offer.third_party] or libraries
    provider = libraries[0]
    labels = sorted({registry.label(library) for library in libraries})
    if len(labels) == 1 and provider.third_party and provider.package:
        labels = [target_for_header(include.name, provider.package_targets, provider.package)]
    if isinstance(target, CppTest) and labels[0] in ("GTest::gtest", "GTest::gtest_main"):
        return  # The rule itself adds it.

    # The call can name it in a way that hides it from the parse, and so can another command.
    names = {name for library in libraries for name in (
        registry.label(library), library.target, *getattr(library, "package_targets", ()))}
    words = [(strip_quotes(token.value), position_of(target)) for token in _dependency_tokens(target)]
    words += [(word, None) for call in registry.links.get(target.target, []) for word in call]
    unclear = []

    def names_it(text: str) -> bool:
        return any(re.search(rf"(?<![\w+])(?<!::){re.escape(name)}(?![\w+]|::)", text) for name in names)

    here = registry.directory(target)
    for word, position in words:
        texts, known = registry.words_of(word, here, position)
        if any(map(names_it, texts)):
            return
        if not known and ("$<" in word or any(re.fullmatch(name_pattern(word), name) for name in names)):
            unclear.append(word)
    calls = [command for command, others in registry.others.get(target.target, [])
             if any(names_it(text) for word in others for text in registry.words_of(word, here)[0])]
    twins = [other for other in registry.by_label.get(registry.label(target), []) if other is not target
             and any(registry.means(dependency, library) for dependency in other.get_all_dependencies()
                     for library in libraries)]

    label = labels[0]
    hidden = registry.hidden_places(target, include.name)
    missing = registry.why_missing(provider, target)
    if label is None:
        result.unnamed.add((provider.package, provider.target, include))
    elif len(labels) > 1:
        result.open.add((include, f"add one of {', '.join(labels)}"))
    elif "$" in label:
        place = (registry.directory(provider) / "CMakeLists.txt").as_posix()
        result.open.add((include, f"add the target that {place} declares as {provider.target}"))
    elif unclear:
        result.open.add((include, f"add {label}, unless {' or '.join(dict.fromkeys(unclear))} names it"))
    elif calls:
        result.open.add((include, f"add {label}, unless {' or '.join(dict.fromkeys(calls))}() does"))
    elif doubtful and provider.third_party:
        result.open.add((include, f"add {label}, unless {' or '.join(sorted(doubtful))} hands it on"))
    elif hidden:
        result.open.add((include, f"add {label}, unless {' or '.join(dict.fromkeys(hidden))} has such a "
                                  f"file"))
    elif registry.reaches(provider, target):
        result.open.add((include, f"{label} offers it, but depends on this target itself"))
    elif twins:
        result.open.add((include, f"add {label}, if this call needs it as another one for "
                                  f"{registry.label(target)} does"))
    elif platforms and label not in result.public | result.private:
        result.open.add((include, f"add {label} for {' and '.join(sorted(platforms))}"))
    elif missing:
        result.open.add((include, f"add {label}. Mind that {missing}"))
    else:
        group.add(label)


def regenerate_target(
    target: Target,
    registry: TargetRegistry,
    verbose: bool = False,
    prune: bool = False
) -> Tuple[Target, Analysis]:
    """
    Regenerate a target with updated dependencies.

    A target whose HEADER_DIR or SOURCE_DIR cannot be read as CMake does --
    one holding a variable only a configure could expand, an escape or a `;`
    -- is returned as it is, with a warning: its files cannot be read, and
    dependencies computed without them would be wrong. So is one without any
    file, because its dependencies have another reason. If only some of its
    files cannot be read, it gets the dependencies that the others need and
    loses none.

    Args:
        target: The target.
        registry: Knows all targets.
        verbose: Print what the files need.
        prune: Remove the dependencies that no include needs.

    Returns:
        Tuple of the new target and what its files told
    """
    if isinstance(target, CppTarget):
        unresolved = target.unknown_directories(registry.directory(target))
        if unresolved:
            print(f"Warning: {target.target}: {' and '.join(unresolved.values())}, so its "
                  f"dependencies are left as declared", file=sys.stderr)
            return target, Analysis()
        if not (target.sources or target.headers or target.precompiled or target.unknown_keywords):
            return target, Analysis()

    found = analyze_target_dependencies(target, registry, verbose)
    needed = found.public | found.private | found.kept
    declared = target.get_all_dependencies()
    for label in filter(registry.is_undeclared, declared):
        reason = registry.why_unsure(label, found)
        if reason is None:
            found.gone.append(label)
        else:
            found.undeclared.append(f"{label} ({reason})" if reason else label)
    removed = list(found.gone)
    unneeded = [d for d in declared
                if registry.meaning(d) and registry.canonical(d) not in needed
                and not registry.may_offer(d, found.unknown)]
    if not found.unread:
        found.unneeded = unneeded
        if prune:
            removed += unneeded
    elif prune and unneeded:
        some = ', '.join(sorted(set(found.unread))[:3])
        print(f"Warning: {target.target}: No include needs {', '.join(unneeded)}, but this tool "
              f"cannot tell what {some} includes, so nothing is removed", file=sys.stderr)

    def regenerated(declared: List[str], added: Set[str], elsewhere: Set[str]) -> List[str]:
        """The declared dependencies in their order, and then the new ones."""
        kept = dict.fromkeys(registry.canonical(d) for d in declared if d not in removed)
        kept = [d for d in kept if d not in elsewhere]
        return kept + sorted(added.difference(kept))

    registry.added[id(target)] = needed
    if isinstance(target, FlatbuffersCppTarget):
        return replace(target, dependencies=regenerated(
            target.dependencies, found.public | found.private, set())), found

    # A dependency that only sources seem to need stays public unless every header was read.
    public = found.public
    if found.unread:
        public = public | {registry.canonical(d) for d in target.public_dependencies
                           if registry.canonical(d) in found.private}
    return replace(
        target,
        public_dependencies=regenerated(target.public_dependencies, public,
                                        found.private - public),
        private_dependencies=regenerated(target.private_dependencies, found.private - public,
                                         public)), found


# =============================================================================
# CMakeLists.txt Writing
# =============================================================================

def _find_dependencies_range(
    tokens: List[Token],
    start_index: int,
    end_index: int
) -> Optional[Tuple[int, int]]:
    """
    Find the token index range of a target statement's DEPENDENCIES block.

    The block ends at the next token that opens another block: a keyword of
    the Targets rules (cmake_parser.ALL_RULE_KEYWORDS), or one the parser
    does not know (cmake_parser.names_unknown_keyword), whose values are not
    the dependencies'. A visibility word or platform sentinel stays inside
    it, and the token after a LITERAL is the value it escapes. The block
    opens only at an unquoted DEPENDENCIES and closes at a quoted keyword
    too, as cmake_parser.parse_arguments reads the call.

    Args:
        tokens: The script's tokens, comments included.
        start_index: Index of the statement's `(`.
        end_index: Index of the `)` matching it.

    Returns:
        (dep_start, dep_end): the index of the first DEPENDENCIES token and
        of the first token after its block, which is `end_index` when the
        block runs to the `)`. A comment inside the range -- among the
        dependencies, or above the next keyword -- is replaced with it. None
        when the statement has no DEPENDENCIES.
    """
    dep_start = None
    literal_next = False
    for i in range(start_index + 1, end_index):
        tok = tokens[i]
        if tok.value.startswith('#'):
            continue
        value = strip_quotes(tok.value)
        if dep_start is None:
            if tok.value == 'DEPENDENCIES':
                dep_start = i
        elif literal_next:
            literal_next = False
        elif value == LITERAL_KEYWORD:
            literal_next = True
        elif (value in ALL_RULE_KEYWORDS
              or names_unknown_keyword(value, 'DEPENDENCIES')):
            return (dep_start, i)

    if dep_start is not None:
        return (dep_start, end_index)

    return None


# Words of target_link_libraries() that say something about the library after them
LINK_KEYWORDS = ("debug", "optimized", "general")
# Those that say whether the libraries after them count for the users of a library, too
LINK_GROUPS = {"PUBLIC": True, "INTERFACE": True, "LINK_PUBLIC": True, "LINK_INTERFACE_LIBRARIES": True,
               "PRIVATE": False, "LINK_PRIVATE": False}


def _unrewritable_reason(
    tokens: List[Token],
    start_index: int,
    end_index: int,
    dep_range: Optional[Tuple[int, int]]
) -> Optional[str]:
    """Say why a statement's DEPENDENCIES cannot be rewritten as one block.

    A rewrite replaces one range with a block generated from the parsed
    target. The parse unions every DEPENDENCIES block, so a second one would
    keep entries the generated block repeats. A range ending at a keyword
    this tool does not know -- or at a dependency spelled like one, such as
    `X11`, which reads the same -- leaves the values after it to follow the
    generated block's last visibility group.

    Args:
        tokens: The script's tokens, comments included.
        start_index: Index of the statement's `(`.
        end_index: Index of the `)` matching it.
        dep_range: What _find_dependencies_range returned for them.

    Returns:
        A clause for a warning, or None when the rewrite is safe.
    """
    if dep_range is not None:
        block = tokens[dep_range[0]:dep_range[1]]
        last = [token for token in block if not token.value.startswith('#')][-1]
        for token in block:
            value = strip_quotes(token.value)
            if token.value.startswith('#'):
                if token.line <= last.line:
                    return "its DEPENDENCIES hold a comment"
            elif value in PLATFORM_SENTINELS or value in (LITERAL_KEYWORD, *LINK_KEYWORDS):
                return f"its DEPENDENCIES hold {value}"
            elif value.count('<') != value.count('>'):
                return "its DEPENDENCIES hold a generator expression with blanks"
    blocks = sum(1 for token in tokens[start_index + 1:end_index]
                 if token.value == 'DEPENDENCIES')
    if blocks > 1:
        return f"it names DEPENDENCIES {blocks} times"
    if dep_range is not None and dep_range[1] < end_index:
        ending = strip_quotes(tokens[dep_range[1]].value)
        if ending not in ALL_RULE_KEYWORDS:
            return (f"its DEPENDENCIES end at {ending}, which reads as a "
                    f"keyword this tool does not know")
    return None


def _written_dependency(
    target: Union[CppTarget, FlatbuffersCppTarget],
    dep: str,
    registry: TargetRegistry,
) -> str:
    """Spell one of a target's dependencies for its DEPENDENCIES block.

    Args:
        target: The target the block belongs to. Its `statement`, when set,
            is the call the dependencies were read from.
        dep: The label of the dependency, or the dependency as the target
            lists it, quotes stripped.
        registry: Knows what the dependencies of the call mean.

    Returns:
        The dependency as the call writes it, quotes included: stripping them
        can change what CMake reads, since `"${LIBS}"` and
        `"$<$<CONFIG:Debug>:a;b>"` are one argument each and their bare
        spellings may be several. For one that the call does not have, the
        bare name in the file that declares it, and otherwise the label.
    """
    for token in _dependency_tokens(target):
        if registry.canonical(strip_quotes(token.value)) == dep:
            return token.value
    for found in registry.by_label.get(dep, []):
        if found.cmake_lists_path == target.cmake_lists_path:
            return found.target
    return dep


def _dependency_tokens(target: Union[CppTarget, FlatbuffersCppTarget]) -> List[Token]:
    """The tokens below DEPENDENCIES in the call of a target."""
    if target.statement is None:
        return []
    found = []
    inside = False
    for token in target.statement.arguments:
        value = strip_quotes(token.value)
        if value in ALL_RULE_KEYWORDS:
            inside = value == 'DEPENDENCIES'
        elif inside:
            found.append(token)
    return found


def _is_up_to_date(
    target: Union[CppTarget, FlatbuffersCppTarget],
    new_target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
) -> bool:
    """Whether the call of a target needs no change to get the dependencies of the new one."""
    def names(dependencies: List[str]) -> Set[str]:
        return {registry.canonical(dependency) for dependency in dependencies}

    if isinstance(target, FlatbuffersCppTarget):
        return names(target.dependencies) == names(new_target.dependencies)
    if isinstance(target, CppLibrary):
        return (names(target.public_dependencies) == names(new_target.public_dependencies)
                and names(target.private_dependencies) == names(new_target.private_dependencies))
    # Up to 0.15, executables took PRIVATE. Now it is an error, which a rewrite fixes.
    words = {strip_quotes(token.value) for token in _dependency_tokens(target)}
    return (not words & VISIBILITY_KEYWORDS
            and names(target.get_all_dependencies()) == names(new_target.get_all_dependencies()))


def _describe_change(
    target: Union[CppTarget, FlatbuffersCppTarget],
    new_target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
) -> str:
    """What the author has to change in a call that this tool leaves as it is."""
    def names(dependencies: List[str]) -> Set[str]:
        return {registry.canonical(dependency) for dependency in dependencies}

    old, new = names(target.get_all_dependencies()), names(new_target.get_all_dependencies())
    changes = [("Add", new - old), ("Remove", old - new)]
    if isinstance(target, CppLibrary):
        public, private = names(new_target.public_dependencies), names(new_target.private_dependencies)
        changes += [("Make PUBLIC:", public & names(target.private_dependencies)),
                    ("Make PRIVATE:", private & names(target.public_dependencies))]
    elif not isinstance(target, FlatbuffersCppTarget):
        words = {strip_quotes(token.value) for token in _dependency_tokens(target)}
        changes.append(("Delete the word", words & VISIBILITY_KEYWORDS))
    return "".join(
        f" {verb} {', '.join(sorted(_written_dependency(target, name, registry) for name in some))}."
        for verb, some in changes if some)


def _generate_deps_text(
    target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
    indent: Optional[str] = "    ",
) -> str:
    """Generate the DEPENDENCIES block of a target, or nothing without any.

    Args:
        target: The target with its new dependencies.
        registry: Knows how to write them.
        indent: What the lines start with, or None for a block on one line.
    """
    def written(dependencies: List[str]) -> List[str]:
        return [_written_dependency(target, dep, registry) for dep in dependencies]

    if isinstance(target, FlatbuffersCppTarget):
        groups = [("", written(target.dependencies))]
    elif isinstance(target, (CppBinary, CppTest)):
        # Nothing links an executable, so its rules take a plain list.
        groups = [("", written(target.get_all_dependencies()))]
    else:
        groups = [("PUBLIC", written(target.public_dependencies)),
                  ("PRIVATE", written(target.private_dependencies))]
    groups = [(word, names) for word, names in groups if names]
    if not groups:
        return ""
    if indent is None:
        return " ".join(["DEPENDENCIES"] + [part for word, names in groups
                                            for part in ([word] if word else []) + names])
    lines = [f"{indent}DEPENDENCIES"]
    for word, names in groups:
        inner = indent + "    "
        if word:
            lines.append(inner + word)
            inner += "    "
        lines += [inner + name for name in names]
    return "\n".join(lines)


def _token_char_offset(text: str, token: Token) -> int:
    """Calculate the character offset in the text for a given token."""
    line = 0
    pos = 0
    while line < token.line and pos < len(text):
        if text[pos] == '\n':
            line += 1
        pos += 1
    return pos + token.column


def _line_indent(text: str, offset: int) -> Optional[str]:
    """What the line at an offset starts with, or None when that is more than white space."""
    before = text[text.rfind('\n', 0, offset) + 1:offset]
    return None if before.strip() else before


def _dependencies_edit(
    text: str,
    tokens: List[Token],
    start_index: int,
    end_index: int,
    dep_range: Optional[Tuple[int, int]],
    new_target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
) -> Tuple[int, int, str]:
    """The edit of a call that gives it the dependencies of the new target.

    A block on lines of its own gets one name per line. One in the middle of a line stays there.

    Args:
        text: The file.
        tokens: Its tokens, comments included.
        start_index: Index of the call's `(`.
        end_index: Index of the `)` matching it.
        dep_range: What _find_dependencies_range returned for them.
        new_target: The target with its new dependencies.
        registry: Knows how to write them.

    Returns:
        Where the text to replace starts and ends, and what to write there.
    """
    def end_of(index: int) -> int:
        """Where the last token before a token ends, without the comments between them."""
        index -= 1
        while tokens[index].value.startswith('#'):
            index -= 1
        return _token_char_offset(text, tokens[index]) + len(tokens[index].value)

    if dep_range is not None:
        start = _token_char_offset(text, tokens[dep_range[0]])
        end = end_of(dep_range[1])
        indent = _line_indent(text, start)
        block = _generate_deps_text(new_target, registry, indent)
        if block:
            return start - len(indent or ''), end, block
        # Take the line, or the space in front, with it.
        rest = text[end:].split('\n', 1)
        if indent is not None and not rest[0].strip() and len(rest) > 1:
            return start - len(indent), end + len(rest[0]) + 1, ''
        # What follows must not become a part of a comment on the line above.
        if indent is not None and tokens[dep_range[0] - 1].value.startswith('#'):
            return start - len(indent), end, ''
        return start - (len(text[:start]) - len(text[:start].rstrip())), end, ''

    close = _token_char_offset(text, tokens[end_index])
    first = _token_char_offset(text, tokens[start_index + 1])
    indent = _line_indent(text, first)
    block = _generate_deps_text(new_target, registry, indent)
    if _line_indent(text, close) is not None and indent is not None:
        line = text.rfind('\n', 0, close) + 1
        return line, line, block + '\n'
    end = end_of(end_index)
    return end, end, (' ' if indent is None else '\n') + block


def write_cmake_lists(
    cmake_path: Path,
    tokens: List[Token],
    changes: List[Tuple[Union[CppTarget, FlatbuffersCppTarget],
                        Union[CppTarget, FlatbuffersCppTarget]]],
    registry: TargetRegistry,
    dry_run: bool = False
) -> None:
    """
    Write an updated CMakeLists.txt file, only modifying DEPENDENCIES blocks.

    All tokens outside of DEPENDENCIES blocks are preserved exactly as-is,
    including INCLUDES, COMMAND_ARGUMENTS, WORKING_DIRECTORY, CMake variables, etc.
    A call _unrewritable_reason names is left unchanged, with a warning on
    stderr.

    Args:
        cmake_path: The file.
        tokens: Its tokens, comments included.
        changes: The targets of its calls, each with what regenerate_target
            made of it.
        registry: Knows how to write a dependency.
        dry_run: Show the changes instead of writing them.
    """
    original_text = read_cmake_file(cmake_path)
    newline = '\r\n' if original_text.count('\r\n') * 2 > original_text.count('\n') else '\n'
    replacements = []

    for target, new_target in changes:
        if _is_up_to_date(target, new_target, registry):
            continue
        start, end = target.statement.paren_open.index, target.statement.paren_close.index
        dep_range = _find_dependencies_range(tokens, start, end)
        reason = _unrewritable_reason(tokens, start, end, dep_range)
        if reason is not None:
            print(f"Warning: {target.target}: {reason}, so its dependencies are left as declared."
                  f"{_describe_change(target, new_target, registry)}", file=sys.stderr)
            continue
        replacements.append(_dependencies_edit(
            original_text, tokens, start, end, dep_range, new_target, registry))

    result = original_text
    for start, end, replacement in sorted(replacements, reverse=True):
        result = result[:start] + replacement.replace('\n', newline) + result[end:]

    if result != original_text:
        if dry_run:
            import difflib
            print("\n".join(difflib.unified_diff(
                original_text.splitlines(), result.splitlines(),
                fromfile=str(cmake_path), tofile=str(cmake_path), lineterm='')))
        else:
            write_cmake_file(cmake_path, result)


# =============================================================================
# Directory Scanning
# =============================================================================

def parse_cmake_directory(
    cmake_path: Path,
    source_root: Path,
    registry: TargetRegistry
) -> Tuple[List[Token], List[Union[CppTarget, FlatbuffersCppTarget]]]:
    """
    Parse a CMakeLists.txt file and register its targets.

    Returns:
        Tuple of (tokens, targets)
    """
    try:
        script = parse(read_cmake_file(cmake_path))
    except (OSError, CMakeParseError) as e:
        print(f"Warning: Could not read {cmake_path}: {e}", file=sys.stderr)
        registry.skipped.append(cmake_path)
        return [], []

    # Calculate relative path from source root
    cmake_dir = cmake_path.parent
    try:
        relative_path = str(cmake_dir.relative_to(source_root)).replace('\\', '/')
    except ValueError:
        relative_path = str(cmake_dir).replace('\\', '/')

    targets = []
    for statement in script.calls():
        try:
            target = parse_target(relative_path, statement)
            if target is not None:
                targets.append(target)
            elif statement.command in ('genrule', 'targets_codegen'):
                rule = parse_genrule(statement)
                registry.rules[rule.target] = rule
        except CMakeParseError as e:
            print(f"Warning: {cmake_path}: {e}", file=sys.stderr)
            registry.skipped.append(cmake_path)
    add_project_settings(targets, cmake_dir)
    conditions = script.conditions()
    for target in targets:
        target.condition = conditions[id(target.statement)]
        registry.register_target(target)
    _note_directories(script, cmake_dir, registry)
    _note_commands(script, cmake_dir, registry)
    registry.files.add(full_path(cmake_path))
    if all(statement.command in KNOWN_COMMANDS for statement in script.statements):
        registry.understood.add(full_path(cmake_path))

    return script.tokens, targets


def read_directories_above(source_dir: Path, registry: TargetRegistry) -> None:
    """Note which directories the CMakeLists.txt files above the scanned one add, up to project()."""
    folder = Path(os.path.abspath(source_dir))
    project = project_of(folder)
    while project is not None and folder != project.directory:
        folder = folder.parent
        with contextlib.suppress(OSError, CMakeParseError):
            _note_directories(parse(read_cmake_file(folder / 'CMakeLists.txt')), folder, registry)


def _note_directories(script: CMakeScript, here: Path, registry: TargetRegistry) -> None:
    """Note which directories a file adds, and when."""
    here = absolute(here)
    conditions = script.conditions()
    projects = projects_around(here)
    project = projects[0] if projects else None
    root = project.source_root if project else None
    # What variables stand for, as far as the file tells it without a condition
    values = dict.fromkeys(('CMAKE_CURRENT_SOURCE_DIR', 'CMAKE_CURRENT_LIST_DIR'), [here.as_posix()])
    for each in projects:
        place = [absolute(each.directory).as_posix()]
        values.setdefault('PROJECT_SOURCE_DIR', place)
        values.setdefault(f'{each.name}_SOURCE_DIR', place)
    if len(projects) == 1:  # Of several, this tool cannot tell whether the outermost one is part of the build.
        values['CMAKE_SOURCE_DIR'] = values['PROJECT_SOURCE_DIR']
    blocks = 0  # The if() blocks that are open
    for statement in script.calls():
        command = statement.command
        blocks += (command == 'if') - (command == 'endif')
        call = Addition(here, conditions[id(statement)])
        written = [strip_quotes(token.value) for token in statement.arguments]
        words = [expand(word, values) for word in written]
        first, rest = words[0] if words else [], [word for each in words[1:] for word in each]
        folders = directories_of(written[0], values, call.condition) if written else []
        # A label of the project gives a directory below the source root.
        starts = [here] if command != 'import_subdirectory' or root is None else [root, here]
        if command in ADDING_COMMANDS:
            for folder in filter(None, (resolve_list_directory(start, name) for start in starts for name in folders)):
                if full_path(folder) != full_path(here):  # A part of the name can be empty.
                    registry.additions.setdefault(full_path(folder), []).append(call)
        elif command in IMPORTING_COMMANDS and root is not None:
            for folder in filter(None, (resolve_list_directory(root, name)
                                        for name in (folders if command == 'import_all' else ['.']))):
                registry.imports.append((absolute(folder), project, call))
        elif command == 'find_targets':
            place = dict(zip(written, written[1:])).get('DIRECTORY', '.')
            for folder in filter(None, (resolve_list_directory(here, name)
                                        for name in directories_of(place, values, call.condition))):
                registry.imports.append((absolute(folder), None, call))
        elif not first:
            continue
        elif command == 'foreach' and rest[:1] == ['IN']:
            kind, items = '', []
            for word in rest[1:]:
                if word in ('ITEMS', 'LISTS', 'ZIP_LISTS'):
                    kind = word
                else:
                    items += [word] if kind == 'ITEMS' else values.get(word, [f'${{{word}}}'])
            values[first[0]] = entries_of(items)
        elif command == 'foreach':
            values[first[0]] = entries_of(rest)
        elif command == 'set' and rest[-1:] == ['PARENT_SCOPE']:
            continue  # It keeps its value here.
        elif command == 'set' and not blocks:
            values[first[0]] = entries_of(rest[:rest.index('CACHE')] if 'CACHE' in rest else rest) or ['']
        elif command == 'list' and first == ['APPEND'] and rest and not blocks:
            values[rest[0]] = entries_of(values.get(rest[0], [f'${{{rest[0]}}}']) + rest[1:]) or ['']
        elif command in ('set', 'list'):
            for name in (*first, *rest[:1]):
                values.pop(name, None)


def _note_commands(script: CMakeScript, here: Path, registry: TargetRegistry) -> None:
    """Note what the commands of a file say about variables, and about targets beside the rules."""
    calls = {id(statement) for statement in script.calls()}
    depth = 0
    for statement in script.statements:
        words = [strip_quotes(token.value) for token in statement.arguments]
        command = statement.command
        depth += (command in OPENING_COMMANDS) - (command[:3] == 'end' and command[3:] in OPENING_COMMANDS)

        def assign(name: str, values: List[str], scope: Path = here, only: bool = False) -> None:
            position = statement.paren_open.index if id(statement) in calls else None
            registry.variables.setdefault(name, []).append(
                Assignment(scope, here, position, values, only and not depth))

        if command in ('set', 'foreach') and words and 'CACHE' not in words:
            values = words[1:]
            if command == 'foreach' and values[:2] == ['IN', 'LISTS']:
                values = [f"${{{name}}}" for name in values[2:]]
            if values[-1:] == ['PARENT_SCOPE']:
                assign(words[0], values[:-1], here.parent)
            else:
                assign(words[0], values, only=command == 'set')
        elif command == 'list' and words[:1] in (['APPEND'], ['PREPEND'], ['INSERT']) and len(words) > 1:
            assign(words[1], words[2:])
        elif command not in READING_COMMANDS:
            registry.written.update(words)

        # Any word of a function of the project can be the name of a target.
        if command not in KNOWN_COMMANDS or command in DECLARING_COMMANDS:
            registry.other_names.update(words)
        if command not in KNOWN_COMMANDS:
            registry.changed.update(words)
            for word in dict.fromkeys(words):
                registry.others.setdefault(word, []).append((command, words))
                registry.extended.setdefault(word, []).append(command)
        elif command in ('target_include_directories', 'target_link_libraries', 'target_sources'):
            registry.changed.update(words[:1])
            if command == 'target_link_libraries' and words:
                registry.links.setdefault(words[0], []).append(words[1:])
            elif command == 'target_sources' and words:
                registry.extended.setdefault(words[0], []).append(command)
        elif command in ('set_property', 'set_target_properties'):
            if any(word.startswith('INTERFACE_') for word in words):
                registry.changed.update(words)

        # A rule in a function declares its target wherever that is called.
        if id(statement) not in calls:
            for word, name in zip(words, words[1:]):
                if word == 'TARGET' and '$' not in name:
                    registry.other_names.add(name)
                elif word == 'TARGET' and name_pattern(name) != '.+':
                    registry.name_patterns.add(name_pattern(name))


# =============================================================================
# Main Entry Point
# =============================================================================

def report(title: str, lines: List[str]) -> None:
    """Print a list with a title, if there is anything in it."""
    if lines:
        print()
        print(title)
        for line in lines:
            print(f"  {line}")


def report_findings(found: List[Tuple[Target, Analysis]], registry: TargetRegistry,
                    prune: bool) -> None:
    """Print what the author has to know or to decide."""
    def per_target(field: str) -> List[str]:
        return [f"{registry.label(target)}: {', '.join(getattr(analysis, field))}"
                for target, analysis in found if getattr(analysis, field)]

    report("Nothing declares these dependencies any more:", per_target("gone"))
    report("This tool finds nothing that declares these dependencies. Take out those that are gone:",
           per_target("undeclared"))
    report("No include needs these dependencies" + (
        ":" if prune else ". --prune takes all of them out, also those that have another reason:"),
           per_target("unneeded"))
    report("These includes need a decision:",
           [f"{include.file}: '{include.name}': {reason}"
            for include, reason in sorted(set().union(*(analysis.open for _, analysis in found)))])
    report("These includes need a package, but the name of its target is not certain. Add the "
           "target yourself, or give its name with --target-override:",
           [f"{include.file}: '{include.name}' of the package {package} ({guess}=...)"
            for package, guess, include in sorted(set().union(*(analysis.unnamed
                                                                for _, analysis in found)))])
    report("No target offers these headers. List them in one, or name their folder and its target with "
           "--include-dir <folder>=<target>:",
           [f"{file}: '{name}'" for file, name in
            sorted({(include.file, include.name) for _, analysis in found
                    for include in analysis.unknown})])


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Regenerate CMake dependencies based on #include analysis',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Show what is missing in the directory Source
    python cmake_regenerate.py

    # With vcpkg_installed directory (most common for CMake projects)
    python cmake_regenerate.py --vcpkg-installed build/vcpkg_installed/x64-windows

    # With vcpkg packages directory (alternative layout)
    python cmake_regenerate.py --vcpkg-dir build/_deps/vcpkg-src/packages

    # With additional include directories
    python cmake_regenerate.py --include-dir /path/to/includes=mylib::mylib

    # Change the files
    python cmake_regenerate.py --write
        """
    )

    parser.add_argument(
        '--source-dir', '-s',
        type=Path,
        default=Path('Source'),
        help='Root directory containing CMakeLists.txt files (default: Source)'
    )

    parser.add_argument(
        '--vcpkg-dir', '-v',
        type=Path,
        help='Path to vcpkg packages directory (e.g. build/_deps/vcpkg-src/packages)'
    )

    parser.add_argument(
        '--vcpkg-installed',
        type=Path,
        help='Path to vcpkg_installed/<triplet> directory (e.g. build/vcpkg_installed/x64-windows)'
    )

    parser.add_argument(
        '--include-dir', '-I',
        action='append',
        default=[],
        metavar='PATH=TARGET',
        help='Additional include directory to scan, with target name (e.g. /path/to/include=mylib::mylib)'
    )

    parser.add_argument(
        '--namespace', '-n',
        default='',
        help='The name of the project, if its CMakeLists.txt does not give it as plain text'
    )

    parser.add_argument(
        '--dry-run', '-d',
        action='store_true',
        help='Show what would be changed without writing files (default)'
    )

    parser.add_argument(
        '--prune', '-p',
        action='store_true',
        help='Also take out the dependencies that no include needs'
    )

    parser.add_argument(
        '--verbose', '-V',
        action='store_true',
        help='Show detailed output'
    )

    parser.add_argument(
        '--target-override',
        action='append',
        default=[],
        metavar='DETECTED=ACTUAL',
        help='Override a detected target name (e.g. mathkata::mathkata=mathkata)'
    )

    parser.add_argument('--write', action='store_true',
                        help='Apply changes after reviewing the preview')
    args = parser.parse_args()
    if args.write and args.dry_run:
        parser.error('--write conflicts with --dry-run')
    args.dry_run = not args.write
    for include_spec in args.include_dir:
        if not re.fullmatch('.+=.+', include_spec):
            parser.error(f"--include-dir {include_spec} lacks the target that offers these headers. Write "
                         f"{include_spec}=<target>")
    escape_unprintable_output()

    # Create registry
    registry = TargetRegistry(source_root=args.source_dir, namespace=args.namespace)

    print(f"CMake Dependency Regenerator")
    print(f"============================")
    print(f"Source directory: {args.source_dir}")
    print()

    # Scan vcpkg packages if provided
    if args.vcpkg_dir:
        print(f"Scanning vcpkg packages in {args.vcpkg_dir}...")
        scan_vcpkg_packages(args.vcpkg_dir, registry)
        print()

    # Scan vcpkg_installed directory if provided
    if args.vcpkg_installed:
        print(f"Scanning vcpkg_installed in {args.vcpkg_installed}...")
        scan_vcpkg_installed(args.vcpkg_installed, registry)
        print()

    # Apply target name overrides
    for override in args.target_override:
        if '=' not in override:
            print(f"Warning: Invalid target override '{override}', expected DETECTED=ACTUAL", file=sys.stderr)
            continue
        detected, actual = override.split('=', 1)
        if registry.rename_target(detected, actual):
            if args.verbose:
                print(f"  Renamed target '{detected}' -> '{actual}'")
        else:
            if args.verbose:
                print(f"  Warning: Target '{detected}' not found for override")

    # Scan additional include directories
    for include_spec in args.include_dir:
        path, _, target_name = include_spec.rpartition('=')
        include_path = Path(path)
        print(f"Scanning include directory {include_path} as '{target_name}'...")
        scan_include_directory(include_path, target_name, registry)

    # Find and parse all CMakeLists.txt files
    print(f"Scanning for CMakeLists.txt files in {args.source_dir}...")
    cmake_files = find_cmake_lists(args.source_dir)
    print(f"Found {len(cmake_files)} CMakeLists.txt files")
    print()

    # Parse all CMakeLists.txt files
    print("Parsing targets...")
    cmake_data: Dict[Path, Tuple[List[Token], List]] = {}
    for cmake_path in cmake_files:
        tokens, targets = parse_cmake_directory(cmake_path, args.source_dir, registry)
        if tokens:
            cmake_data[cmake_path] = (tokens, targets)
    registry.register_generated_headers()
    read_directories_above(args.source_dir, registry)

    projects = {target.project.name if target.project else None
                for target in registry.targets if not target.third_party}
    if None in projects and not args.namespace:
        print("Error: The CMakeLists.txt files do not give the name of the project as plain text. "
              "Name it with --namespace.", file=sys.stderr)
        return 1
    if args.namespace and projects and not projects & {None, args.namespace}:
        print(f"Warning: The labels begin with the name of the project, which is "
              f"{' or '.join(sorted(projects))} and not {args.namespace}", file=sys.stderr)

    print(f"Parsed {len(registry.targets)} targets")
    print(f"Registered {len(registry.by_header)} header mappings")
    print()

    # Regenerate dependencies
    print("Analyzing dependencies...")
    found: List[Tuple[Target, Analysis]] = []
    changes: Dict[Path, List[Tuple[Target, Target]]] = {}
    for cmake_path, (_, targets) in cmake_data.items():
        changes[cmake_path] = []
        for target in targets:
            new_target, analysis = regenerate_target(target, registry, args.verbose, args.prune)
            changes[cmake_path].append((target, new_target))
            found.append((target, analysis))
    report_findings(found, registry, args.prune)

    # Write updated CMakeLists.txt files
    print()
    failed = False
    for cmake_path, (tokens, _) in cmake_data.items():
        try:
            write_cmake_lists(cmake_path, tokens, changes[cmake_path], registry, dry_run=args.dry_run)
        except OSError as e:
            print(f"Error: Could not write {cmake_path}: {e}", file=sys.stderr)
            failed = True

    print()
    print("Done!")
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

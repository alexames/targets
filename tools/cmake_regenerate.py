#!/usr/bin/env python3
"""
CMake Dependency Regenerator

Scans CMakeLists.txt files, analyzes #include statements in source files,
and regenerates dependencies based on which targets provide which headers.

It removes a dependency only if it could read all files of the target, and it
leaves calls in a function or macro alone.

Usage:
    python cmake_regenerate.py --namespace MyProject --source-dir Source --vcpkg-installed build/vcpkg_installed/x64-windows

It shows what it would change, and changes the files only with --write.
"""

import argparse
import os
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

from cmake_file_sync import find_cmake_lists
from cmake_parser import (
    ALL_RULE_KEYWORDS,
    LITERAL_KEYWORD,
    PLATFORM_SENTINELS,
    VISIBILITY_KEYWORDS,
    CMakeParseError,
    CppBinary,
    CppTest,
    CppLibrary,
    CppTarget,
    FlatbuffersCppTarget,
    Statement,
    Token,
    add_project_settings,
    escape_unprintable_output,
    names_unknown_keyword,
    parse,
    parse_target,
    GeneratedFiles,
    names_rule,
    parse_genrule,
    read_cmake_file,
    resolve_entry,
    strip_quotes,
    write_cmake_file,
)
from vcpkg_scanner import (
    scan_include_directory,
    scan_vcpkg_packages,
    scan_vcpkg_installed,
)


# =============================================================================
# Include Parsing
# =============================================================================

C_INCLUDE_RE = re.compile(r'^\s*#\s*(?:include|import)\s*"([^"]+)"')
C_INCLUDE_ANGLE_RE = re.compile(r'^\s*#\s*(?:include|import)\s*<([^>]+)>')
# An include that names a macro, and the import of a module. Only a compiler knows what these mean.
C_OPAQUE_RE = re.compile(r'^\s*#\s*include\s+[A-Za-z_]|^\s*(?:export\s+)?import\b\s*[\w:<"]')
FBS_INCLUDE_RE = re.compile(r'^\s*include\s*"([^"]+)"\s*;')


def parse_c_includes(file_path: Path) -> List[str]:
    """Parse #include "..." and #include <...> statements from a C/C++ file."""
    try:
        return read_c_includes(file_path)[0]
    except OSError as e:
        print(f"Warning: Could not read {file_path}: {e}", file=sys.stderr)
        return []


def read_c_includes(file_path: Path) -> Tuple[List[str], bool]:
    """Read the names that a C/C++ file includes, and whether these are all.

    Raises:
        OSError: when the file cannot be read.
    """
    includes = []
    complete = True
    with open(file_path, 'r', encoding='utf-8-sig', errors='ignore') as f:
        for line in f:
            match = C_INCLUDE_RE.match(line) or C_INCLUDE_ANGLE_RE.match(line)
            if match:
                includes.append(match.group(1))
            elif C_OPAQUE_RE.match(line):
                complete = False
    return includes, complete


def parse_fbs_includes(file_path: Path) -> List[str]:
    """Parse include "..." statements from a Flatbuffers schema file.

    One per line, indented or not, with a byte order mark before the first
    allowed for. An include inside a block comment is taken for one.
    """
    includes = []
    try:
        with open(file_path, 'r', encoding='utf-8-sig', errors='ignore') as f:
            for line in f:
                match = FBS_INCLUDE_RE.match(line)
                if match:
                    includes.append(match.group(1))
    except (IOError, OSError) as e:
        print(f"Warning: Could not read {file_path}: {e}", file=sys.stderr)
    return includes


# =============================================================================
# Target Registry
# =============================================================================

@dataclass
class TargetRegistry:
    """
    Registry that maps header files to their providing targets.
    """
    # Map from header path to target that provides it
    header_to_target: Dict[str, 'CppTarget'] = field(default_factory=dict)
    # Map from the full path of a file to the target that lists it, and whether it offers the file
    path_to_target: Dict[str, Tuple['CppTarget', bool]] = field(default_factory=dict)
    # Map from target name to target
    targets: Dict[str, 'CppTarget'] = field(default_factory=dict)
    # Map from the name of a rule to the files that it makes
    rules: Dict[str, GeneratedFiles] = field(default_factory=dict)
    # Names that other calls declare, or may declare, as targets
    other_names: Set[str] = field(default_factory=set)
    # Expressions for the names of targets that a variable is a part of
    name_patterns: Set[str] = field(default_factory=set)
    # Files that could not be read, whose targets are therefore not known
    skipped: List[Path] = field(default_factory=list)
    # Root source directory
    source_root: Path = field(default_factory=lambda: Path("."))
    namespace: str = ""

    def register_target(self, target: Union[CppTarget, FlatbuffersCppTarget]) -> None:
        """Register a target and map its headers."""
        self.targets[target.target] = target

        for header in self._get_target_headers(target):
            if header not in self.header_to_target:
                self.header_to_target[header] = target
            elif self.header_to_target[header].target != target.target:
                existing = self.header_to_target[header]
                print(f"Warning: Header '{header}' already registered by '{existing.target}', "
                      f"ignoring registration from '{target.target}'", file=sys.stderr)

        if isinstance(target, CppTarget) and not target.third_party:
            for path in self.list_files(target, target.sources, target.source_directory):
                self.path_to_target.setdefault(path, (target, False))
            for path in self.list_files(target, target.headers, target.header_directory):
                self.path_to_target[path] = (target, True)

    def list_files(self, target: CppTarget, entries: List[str], directory_of) -> List[str]:
        """The full paths of those entries of a file list that this tool can resolve."""
        here = self.source_root / (target.cmake_lists_path or "")
        paths = [resolve_entry(entry, directory_of(self.source_root), here) for entry in entries]
        return [full_path(path) for path in paths if path is not None]

    def _get_target_headers(self, target: Union[CppTarget, FlatbuffersCppTarget]) -> List[str]:
        """Get all headers provided by a target."""
        if isinstance(target, FlatbuffersCppTarget):
            # Flatbuffer targets provide both .fbs files and generated _generated.h files
            headers = []
            schemas, made = self.split_generated(target.schemas)
            schemas += [path for path in made if path.endswith(".fbs")]
            for schema in schemas:
                if target.cmake_lists_path:
                    prefix = target.cmake_lists_path + "/"
                else:
                    prefix = ""
                headers.append(f"{prefix}{schema}")
                # Generated header has _generated.h suffix
                base = schema.rsplit('.', 1)[0] if '.' in schema else schema
                headers.append(f"{prefix}{base}_generated.h")
            return headers
        else:
            return target.headers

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
        for target in self.targets.values():
            if isinstance(target, CppTarget) and not target.third_party:
                for header in self.split_generated(target.headers)[1]:
                    self.header_to_target.setdefault(header, target)

    def find_target_for_header(self, header: str) -> Optional[Union[CppTarget, FlatbuffersCppTarget]]:
        """Find which target provides a given header."""
        return self.header_to_target.get(header)

    def belongs(self, dependency: str, package_target: CppTarget) -> bool:
        """Whether a dependency is one of the targets of a package.

        Args:
            dependency: A dependency as a target declares it.
            package_target: The registered target of the package.
        """
        if dependency == package_target.target or dependency in package_target.package_targets:
            return True
        parts = [plain_name(part) for part in dependency.split('::')]
        package = plain_name(package_target.package)
        return bool(package) and len(parts) > 1 and package in parts + [''.join(parts)]

    def may_reach(self, dependency: str, includes: Set[Tuple[str, str]]) -> bool:
        """Whether includes that no target offers by these names may still need a dependency.

        Args:
            dependency: The dependency of a target.
            includes: Files of that target, each with the name of a header that it includes.
        """
        target = self.targets.get(self.resolve(dependency))
        if target is None:
            return False
        # An include directory can shorten the name, and the folder of the headers can be a part of it.
        names = ['/' + header.lower() for header in self._get_target_headers(target)]
        folder = None
        if isinstance(target, CppTarget) and not target.third_party:
            folder = target.header_directory(self.source_root)
            names += [path.lower() for path
                      in self.list_files(target, target.headers, target.header_directory)]
        for file, include in includes:
            lister, _ = self.path_to_target.get(full_path(Path(file).parent / include), (None, False))
            if lister is target:
                return True
            end = '/' + include.replace('\\', '/').lower()
            if any(name.endswith(end) for name in names):
                return True
            if folder is not None and (folder / include).is_file():
                return True  # It is among the headers of the target, which does not list it.
        return False

    def resolve(self, dependency: str) -> str:
        """The name of the registered target that a dependency means, or the dependency itself."""
        name = dependency.split('::')[-1]
        target = self.targets.get(name)
        if target is not None and self.get_dependency_name(target) == dependency:
            return name
        return dependency

    def judges(self, dependency: str) -> bool:
        """Whether includes can show that a dependency is needed or not.

        They can for registered targets, and for a label of the project that nothing declares.
        They cannot for libraries of the system, packages that were not scanned, and targets of
        rules that this tool does not know.
        """
        if '$' in dependency:
            return False
        if self.resolve(dependency) in self.targets:
            return True
        name = dependency.split('::')[-1]
        return (bool(self.namespace) and dependency.startswith(self.namespace + '::')
                and not self.skipped and name not in self.other_names
                and not any(re.fullmatch(pattern, name) for pattern in self.name_patterns))

    def rename_target(self, old_name: str, new_name: str) -> bool:
        """Rename a registered target, updating all header mappings."""
        if old_name not in self.targets:
            return False
        target = self.targets.pop(old_name)
        target.target = new_name
        # The author knows the name, which the scan of a package can only guess.
        target.guessed = False
        self.targets[new_name] = target
        # Update header_to_target mappings (they reference the same object, so
        # the .target field is already updated)
        return True

    def get_dependency_name(self, target: Union[CppTarget, FlatbuffersCppTarget], namespace: Optional[str] = None) -> str:
        """Get the fully qualified dependency name for a target."""
        if target.third_party:
            return target.target

        if not target.cmake_lists_path:
            return target.target

        path_components = target.cmake_lists_path.split('/')
        components = [namespace or self.namespace] + path_components + [target.target]
        components = [part for part in components if part and part != "."]
        return '::'.join(components)


def plain_name(name: str) -> str:
    """The part of a name that packages and their targets have in common."""
    name = re.sub(r'[^a-z0-9]', '', name.lower())
    return name[3:] if name.startswith('lib') and len(name) > 3 else name


def full_path(path: Path) -> str:
    """A path to compare with others."""
    return os.path.normcase(os.path.abspath(path)).replace('\\', '/')


# =============================================================================
# Dependency Analysis
# =============================================================================

@dataclass
class Analysis:
    """What the files of a target tell about its dependencies."""
    # Names of registered targets, or dependencies as the target declares them
    public: Set[str] = field(default_factory=set)
    private: Set[str] = field(default_factory=set)
    # Declared dependencies that are needed, but which group they belong to cannot be told
    kept: Set[str] = field(default_factory=set)
    # (file, include) for every include that no target offers
    unknown: Set[Tuple[str, str]] = field(default_factory=set)
    # (package, file, include) for those that need a package whose target is a guess
    unnamed: Set[Tuple[str, str, str]] = field(default_factory=set)
    # What can include more than this tool sees
    unread: List[str] = field(default_factory=list)

def unresolved_directories(
    target: Union[CppTarget, FlatbuffersCppTarget],
    source_root: Path
) -> List[str]:
    """Name the file-list directories of a target that cannot be resolved.

    Args:
        target: The parsed target.
        source_root: Directory its cmake_lists_path is relative to.

    Returns:
        "HEADER_DIR", "SOURCE_DIR", both or neither, for each that
        CppTarget.header_directory or source_directory returns None for.
        Always empty for a FlatBuffers target, which has neither.
    """
    if not isinstance(target, CppTarget):
        return []
    return [keyword for keyword, directory in (
        ("HEADER_DIR", target.header_directory(source_root)),
        ("SOURCE_DIR", target.source_directory(source_root)),
    ) if directory is None]


# Files that a list can hold and that include nothing
OTHER_EXTENSIONS = {'.rc', '.ico', '.def', '.manifest', '.natvis', '.txt', '.md', '.json'}


def list_includes(
    entries: List[str],
    directory: Optional[Path],
    here: Path,
    unread: List[str]
) -> List[Tuple[str, str]]:
    """Read the includes of one of a target's file lists.

    Args:
        entries: The entries of the list, as the target declares them.
        directory: What they resolve against, from CppTarget.header_directory
            or source_directory.
        here: Directory of the CMakeLists.txt.
        unread: Gets the entries that this tool cannot read, and files that
            can include more than it sees.

    Returns:
        (file, include) pairs, one per include each file holds, with the
        file spelled as resolved.
    """
    includes: List[Tuple[str, str]] = []
    for entry in entries:
        path = resolve_entry(entry, directory, here)
        try:
            found, complete = read_c_includes(path) if path is not None else ([], False)
        except OSError:
            found, complete = [], False
        includes.extend((str(path), inc) for inc in found)
        if not complete and os.path.splitext(entry)[1].lower() not in OTHER_EXTENSIONS:
            unread.append(entry)
    return includes


def analyze_target_dependencies(
    target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
    verbose: bool = False
) -> Analysis:
    """Analyze a target's source files to determine dependencies."""
    result = Analysis()
    if target.third_party:
        return result

    source_root = registry.source_root
    here = source_root / (target.cmake_lists_path or "")

    # What public files include needs a public dependency, and what others do a private one.
    header_includes: List[Tuple[str, str]] = []
    source_includes: List[Tuple[str, str]] = []
    if isinstance(target, FlatbuffersCppTarget):
        schemas, made = registry.split_generated(target.schemas)
        for schema in schemas:
            path = resolve_entry(schema, here, here)
            if path is None or not path.is_file():
                result.unread.append(schema)
            else:
                header_includes += [(str(path), inc) for inc in parse_fbs_includes(path)]
    else:
        headers, made_headers = registry.split_generated(target.headers)
        sources, made = registry.split_generated(target.sources)
        made += made_headers
        header_includes = list_includes(headers, target.header_directory(source_root), here,
                                        result.unread)
        source_includes = list_includes(sources, target.source_directory(source_root), here,
                                        result.unread)
        for group, entry in target.precompiled:
            includes = header_includes if group == 'public' else source_includes
            name = entry.strip('<>"')
            path = resolve_entry(name, here, here)
            if path is not None and path.is_file():
                includes += list_includes([name], here, here, result.unread)
            if path is None:
                result.unread.append(entry)
            else:
                includes.append((str(here / "CMakeLists.txt"), name))
    # Nothing tells what the files that rules make include.
    result.unread += made

    target_sources = target.sources if isinstance(target, CppTarget) else []
    for includes, group in ((header_includes, result.public), (source_includes, result.private)):
        for src_file, inc in includes:
            # A header that lies where the name leads from the file comes before others of that name.
            beside = Path(src_file).parent / inc
            lister, offered = registry.path_to_target.get(full_path(beside), (None, False))
            provider = lister if offered else registry.find_target_for_header(inc)
            if inc in made or target.target in [other.target for other in (lister, provider) if other]:
                continue
            if provider is not None:
                _add_provider(target, provider, (src_file, inc), group, registry, result)
            elif inc not in target_sources:
                result.unknown.add((src_file, inc))
                if lister is None and beside.is_file():
                    result.unread.append(inc)
    result.private -= result.public

    if verbose and (result.public or result.private):
        print(f"  {target.target}:")
        if result.public:
            print(f"    Public: {', '.join(sorted(result.public))}")
        if result.private:
            print(f"    Private: {', '.join(sorted(result.private))}")

    return result


def _add_provider(
    target: Union[CppTarget, FlatbuffersCppTarget],
    provider: Union[CppTarget, FlatbuffersCppTarget],
    include: Tuple[str, str],
    group: Set[str],
    registry: TargetRegistry,
    result: Analysis
) -> None:
    """Note that an include needs the target that offers the header.

    A package can have several targets, and the scan does not know which of them has a header, or
    not even their names. Those that the target already declares are taken to be right.
    """
    if provider.third_party and provider.package:
        declared = [dependency for dependency in target.get_all_dependencies()
                    if registry.belongs(dependency, provider)]
        if len(declared) == 1:
            group.add(registry.resolve(declared[0]))
            return
        if declared:
            result.kept.update(registry.resolve(dependency) for dependency in declared)
            return
        if provider.guessed:
            result.unnamed.add((provider.package, *include))
            return
    group.add(provider.target)


def regenerate_target(
    target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
    verbose: bool = False
) -> Tuple[Union[CppTarget, FlatbuffersCppTarget], Analysis]:
    """
    Regenerate a target with updated dependencies.

    A target whose HEADER_DIR or SOURCE_DIR cannot be read as CMake does --
    one holding a variable only a configure could expand, an escape or a `;`
    -- is returned as it is, with a warning: its files cannot be read, and
    dependencies computed without them would be wrong. If only some of its
    files cannot be read, it gets the dependencies that the others need and
    loses none.

    Returns:
        Tuple of the new target and what its files told
    """
    unresolved = unresolved_directories(target, registry.source_root)
    if unresolved:
        print(f"Warning: {target.target}: {' and '.join(unresolved)} cannot "
              f"be resolved without CMake, so its dependencies are "
              f"left as declared", file=sys.stderr)
        return target, Analysis()

    found = analyze_target_dependencies(target, registry, verbose)
    needed = found.public | found.private | found.kept
    unneeded = [d for d in target.get_all_dependencies()
                if registry.judges(d) and registry.resolve(d) not in needed
                and not registry.may_reach(d, found.unknown)]
    if unneeded and found.unread:
        some = ', '.join(sorted(set(found.unread))[:3])
        print(f"Warning: {target.target}: No include needs {', '.join(unneeded)}, but this tool "
              f"cannot tell what {some} includes, so nothing is removed", file=sys.stderr)
        unneeded = []

    def regenerated(declared: List[str], added: Set[str], elsewhere: Set[str]) -> List[str]:
        """The declared dependencies in their order, and then the new ones."""
        kept = [registry.resolve(d) if registry.judges(d) else d
                for d in declared if d not in unneeded]
        kept = [d for d in dict.fromkeys(kept) if d not in elsewhere]
        return kept + sorted(added.difference(kept))

    if isinstance(target, FlatbuffersCppTarget):
        return replace(target, dependencies=regenerated(
            target.dependencies, found.public | found.private, set())), found

    # A dependency that only sources seem to need stays public unless every header was read.
    public = found.public
    if found.unread:
        public = public | {registry.resolve(d) for d in target.public_dependencies
                           if registry.resolve(d) in found.private}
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
            if value in PLATFORM_SENTINELS or value == LITERAL_KEYWORD:
                return f"its DEPENDENCIES hold {value}"
            if value.startswith('#') and token.line <= last.line:
                return "its DEPENDENCIES hold a comment"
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
        dep: The dependency, quotes stripped, as the target lists it, or the
            name of a registered target.
        registry: Resolves a target to the name a dependency is written as.

    Returns:
        The dependency as the call writes it, quotes included: stripping them
        can change what CMake reads, since `"${LIBS}"` and
        `"$<$<CONFIG:Debug>:a;b>"` are one argument each and their bare
        spellings may be several. For one that the call does not have, the
        bare name in the file that declares it, and otherwise the label.
    """
    for token in _dependency_tokens(target):
        if registry.resolve(strip_quotes(token.value)) == dep:
            return token.value
    found = registry.targets.get(dep)
    if found is None or found.cmake_lists_path == target.cmake_lists_path:
        return dep
    return registry.get_dependency_name(found)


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
        return {registry.resolve(dependency) for dependency in dependencies}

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
        return {registry.resolve(dependency) for dependency in dependencies}

    old, new = names(target.get_all_dependencies()), names(new_target.get_all_dependencies())
    changes = [("Add", new - old), ("Remove", old - new)]
    if isinstance(target, CppLibrary):
        public, private = names(new_target.public_dependencies), names(new_target.private_dependencies)
        changes += [("Make PUBLIC:", public & names(target.private_dependencies)),
                    ("Make PRIVATE:", private & names(target.public_dependencies))]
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
    calls = script.calls()
    for statement in calls:
        try:
            target = parse_target(relative_path, statement)
            if target is not None:
                targets.append(target)
                continue
            if statement.command in ('genrule', 'targets_codegen'):
                rule = parse_genrule(statement)
                registry.rules[rule.target] = rule
                continue
        except CMakeParseError as e:
            print(f"Warning: {cmake_path}: {e}", file=sys.stderr)
            registry.skipped.append(cmake_path)
        # Any word can be the name of a target, such as one that a function of the project declares.
        registry.other_names.update(strip_quotes(token.value) for token in statement.arguments)
    add_project_settings(targets, cmake_dir)
    for target in targets:
        registry.register_target(target)
    _note_name_patterns(script.statements, registry)

    return script.tokens, targets


def _note_name_patterns(statements: List[Statement], registry: TargetRegistry) -> None:
    """Note the names after TARGET that a variable is a part of, as in a function or a loop."""
    for statement in statements:
        words = [strip_quotes(token.value) for token in statement.arguments]
        for word, name in zip(words, words[1:]):
            if word == 'TARGET' and '$' in name:
                pattern = '.+'.join(re.escape(part) for part in re.split(r'\$\{[^{}]*\}', name))
                if pattern != '.+':
                    registry.name_patterns.add(pattern)


# =============================================================================
# Main Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Regenerate CMake dependencies based on #include analysis',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Basic usage - scan Source directory
    python cmake_regenerate.py --namespace MyProject --source-dir Source

    # With vcpkg_installed directory (most common for CMake projects)
    python cmake_regenerate.py --namespace MyProject --source-dir Source --vcpkg-installed build/vcpkg_installed/x64-windows

    # With vcpkg packages directory (alternative layout)
    python cmake_regenerate.py --namespace MyProject --source-dir Source --vcpkg-dir build/_deps/vcpkg-src/packages

    # With additional include directories
    python cmake_regenerate.py --namespace MyProject --source-dir Source --include-dir /path/to/includes=mylib::mylib

    # Change the files
    python cmake_regenerate.py --namespace MyProject --source-dir Source --write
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
        required=True,
        help='Namespace prefix for internal targets'
    )

    parser.add_argument(
        '--dry-run', '-d',
        action='store_true',
        help='Show what would be changed without writing files (default)'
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
        if '=' in include_spec:
            path_str, target_name = include_spec.split('=', 1)
            include_path = Path(path_str)
        else:
            include_path = Path(include_spec)
            target_name = include_path.name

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

    print(f"Parsed {len(registry.targets)} targets")
    print(f"Registered {len(registry.header_to_target)} header mappings")
    print()

    # Regenerate dependencies
    print("Analyzing dependencies...")
    all_unknown: Set[Tuple[str, str]] = set()
    all_unnamed: Set[Tuple[str, str, str]] = set()
    changes: Dict[Path, List] = {}

    for cmake_path, (_, targets) in cmake_data.items():
        changes[cmake_path] = []
        for target in targets:
            new_target, found = regenerate_target(target, registry, args.verbose)
            changes[cmake_path].append((target, new_target))
            all_unknown.update(found.unknown)
            all_unnamed.update(found.unnamed)

    # Report packages whose targets are not certain
    if all_unnamed:
        print()
        print("These includes need a package, but the name of its target is not certain. Add the "
              "target yourself, or give its name with --target-override:")
        for package, src, inc in sorted(all_unnamed):
            guess = next(target.target for target in registry.targets.values()
                         if isinstance(target, CppTarget) and target.package == package)
            print(f"  {src}: '{inc}' of the package {package} ({guess}=...)")

    # Report unknown includes
    if all_unknown:
        print()
        print(f"Warning: Found {len(all_unknown)} unknown includes:")
        for src, inc in sorted(all_unknown):
            print(f"  {src}: includes unknown header '{inc}'")
        if not args.dry_run:
            print()
            print("Continuing anyway. Add the missing headers to a target or include directory.")

    # Write updated CMakeLists.txt files
    print()
    for cmake_path, (tokens, _) in cmake_data.items():
        write_cmake_lists(cmake_path, tokens, changes[cmake_path], registry, dry_run=args.dry_run)

    print()
    print("Done!")


if __name__ == '__main__':
    main()

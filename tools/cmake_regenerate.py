#!/usr/bin/env python3
"""
CMake Dependency Regenerator

Scans CMakeLists.txt files, analyzes #include statements in source files,
and regenerates dependencies based on which targets provide which headers.

Usage:
    python cmake_regenerate.py --namespace MyProject --source-dir Source --vcpkg-installed build/vcpkg_installed/x64-windows

It shows what it would change, and changes the files only with --write.
"""

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

from cmake_parser import (
    ALL_RULE_KEYWORDS,
    LITERAL_KEYWORD,
    PLATFORM_SENTINELS,
    VISIBILITY_KEYWORDS,
    CppBinary,
    CppTest,
    CppLibrary,
    CppTarget,
    FlatbuffersCppTarget,
    Token,
    names_unknown_keyword,
    parse,
    parse_cpp_target,
    GeneratedFiles,
    names_rule,
    parse_flatbuffer_cpp_library,
    parse_genrule,
    project_header_dir,
    strip_quotes,
)
from vcpkg_scanner import (
    scan_include_directory,
    scan_vcpkg_packages,
    scan_vcpkg_installed,
)


# =============================================================================
# Include Parsing
# =============================================================================

C_INCLUDE_RE = re.compile(r'^#include\s*"([^"]+)"')
C_INCLUDE_ANGLE_RE = re.compile(r'^#include\s*<([^>]+)>')
FBS_INCLUDE_RE = re.compile(r'^\s*include\s*"([^"]+)"\s*;')


def parse_c_includes(file_path: Path) -> List[str]:
    """Parse #include "..." and #include <...> statements from a C/C++ file."""
    includes = []
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                match = C_INCLUDE_RE.match(line)
                if match:
                    includes.append(match.group(1))
                else:
                    match = C_INCLUDE_ANGLE_RE.match(line)
                    if match:
                        includes.append(match.group(1))
    except (IOError, OSError) as e:
        print(f"Warning: Could not read {file_path}: {e}", file=sys.stderr)
    return includes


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
    # Map from target name to target
    targets: Dict[str, 'CppTarget'] = field(default_factory=dict)
    # Map from the name of a rule to the files that it makes
    rules: Dict[str, GeneratedFiles] = field(default_factory=dict)
    # Names that other calls declare, or may declare, as targets
    other_names: Set[str] = field(default_factory=set)
    # Root source directory
    source_root: Path = field(default_factory=lambda: Path("."))
    namespace: str = ""

    def register_target(self, target: Union[CppTarget, FlatbuffersCppTarget]) -> None:
        """Register a target and map its headers."""
        self.targets[target.target] = target

        for header in self._get_target_headers(target):
            if header in self.header_to_target:
                existing = self.header_to_target[header]
                print(f"Warning: Header '{header}' already registered by '{existing.target}', "
                      f"ignoring registration from '{target.target}'", file=sys.stderr)
            else:
                self.header_to_target[header] = target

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
        return (bool(self.namespace) and dependency.startswith(self.namespace + '::')
                and dependency.split('::')[-1] not in self.other_names)

    def rename_target(self, old_name: str, new_name: str) -> bool:
        """Rename a registered target, updating all header mappings."""
        if old_name not in self.targets:
            return False
        target = self.targets.pop(old_name)
        target.target = new_name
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


# =============================================================================
# Dependency Analysis
# =============================================================================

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


def list_includes(directory: Optional[Path],
                  names: List[str]) -> List[Tuple[str, str]]:
    """Read the includes of one of a target's file lists.

    Args:
        directory: What the list's names resolve against, from
            CppTarget.header_directory or source_directory, or None when the
            list's HEADER_DIR or SOURCE_DIR cannot be read as CMake does: it
            holds a variable only a configure could expand, an escape or a
            `;`. Nothing is read for None.
        names: The list's entries, as the target declares them.

    Returns:
        (file, include) pairs, one per include each file holds, with the
        file spelled as resolved.
    """
    if directory is None:
        return []
    includes: List[Tuple[str, str]] = []
    for name in names:
        path = directory / name
        includes.extend((str(path), inc) for inc in parse_c_includes(path))
    return includes


def analyze_target_dependencies(
    target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
    verbose: bool = False
) -> Tuple[Set[str], Set[str], Set[Tuple[str, str]]]:
    """
    Analyze a target's source files to determine dependencies.

    Returns:
        Tuple of (public_dependencies, private_dependencies, unknown_includes)
        where unknown_includes is a set of (source_file, include_path) tuples
    """
    public_deps: Set[str] = set()
    private_deps: Set[str] = set()
    unknown_includes: Set[Tuple[str, str]] = set()

    if target.third_party:
        return public_deps, private_deps, unknown_includes

    source_root = registry.source_root

    # Analyze headers (determine public dependencies)
    header_includes: List[Tuple[str, str]] = []
    if isinstance(target, FlatbuffersCppTarget):
        for schema in registry.split_generated(target.schemas)[0]:
            if target.cmake_lists_path:
                schema_path = source_root / target.cmake_lists_path / schema
            else:
                schema_path = source_root / schema
            for inc in parse_fbs_includes(schema_path):
                header_includes.append((str(schema_path), inc))
    else:
        headers, generated = registry.split_generated(target.headers)
        header_includes = list_includes(target.header_directory(source_root), headers)

    # Analyze sources (determine private dependencies)
    source_includes: List[Tuple[str, str]] = []
    if isinstance(target, CppTarget):
        sources, made = registry.split_generated(target.sources)
        generated = set(generated + made)
        source_includes = list_includes(target.source_directory(source_root), sources)
        header_includes = [entry for entry in header_includes if entry[1] not in generated]
        source_includes = [entry for entry in source_includes if entry[1] not in generated]

    # Resolve header includes to public dependencies
    target_sources = target.sources if isinstance(target, CppTarget) else []

    for src_file, inc in header_includes:
        dep_target = registry.find_target_for_header(inc)
        if dep_target and dep_target.target != target.target:
            public_deps.add(dep_target.target)
        elif not dep_target and inc not in target_sources:
            unknown_includes.add((src_file, inc))

    # Resolve source includes to private dependencies
    for src_file, inc in source_includes:
        dep_target = registry.find_target_for_header(inc)
        if dep_target:
            if dep_target.target != target.target and dep_target.target not in public_deps:
                private_deps.add(dep_target.target)
        elif inc not in target_sources and inc not in [h for _, h in header_includes]:
            unknown_includes.add((src_file, inc))

    if verbose and (public_deps or private_deps):
        print(f"  {target.target}:")
        if public_deps:
            print(f"    Public: {', '.join(sorted(public_deps))}")
        if private_deps:
            print(f"    Private: {', '.join(sorted(private_deps))}")

    return public_deps, private_deps, unknown_includes


def regenerate_target(
    target: Union[CppTarget, FlatbuffersCppTarget],
    registry: TargetRegistry,
    verbose: bool = False
) -> Tuple[Union[CppTarget, FlatbuffersCppTarget], Set[Tuple[str, str]]]:
    """
    Regenerate a target with updated dependencies.

    A target whose HEADER_DIR or SOURCE_DIR cannot be read as CMake does --
    one holding a variable only a configure could expand, an escape or a `;`
    -- is returned as it is, with a warning: its files cannot be read, and
    dependencies computed without them would be wrong.

    Returns:
        Tuple of (new_target, unknown_includes)
    """
    unresolved = unresolved_directories(target, registry.source_root)
    if unresolved:
        print(f"Warning: {target.target}: {' and '.join(unresolved)} cannot "
              f"be resolved without CMake, so its dependencies are "
              f"left as declared", file=sys.stderr)
        return target, set()

    public_deps, private_deps, unknown = analyze_target_dependencies(target, registry, verbose)

    if isinstance(target, FlatbuffersCppTarget):
        kept = [d for d in target.dependencies if not registry.judges(d)]
        all_deps = sorted(public_deps | private_deps) + kept

        new_target = FlatbuffersCppTarget(
            cmake_lists_path=target.cmake_lists_path,
            target=target.target,
            schemas=target.schemas,
            dependencies=all_deps,
            statement=target.statement
        )
    else:
        cls = type(target)
        public_kept = [d for d in target.public_dependencies if not registry.judges(d)]
        private_kept = [d for d in target.private_dependencies if not registry.judges(d)]

        new_target = cls(
            cmake_lists_path=target.cmake_lists_path,
            target=target.target,
            sources=target.sources,
            headers=target.headers,
            public_dependencies=sorted(public_deps) + public_kept,
            private_dependencies=sorted(private_deps) + private_kept,
            working_directory=target.working_directory,
            statement=target.statement
        )

    return new_target, unknown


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
        for token in tokens[dep_range[0]:dep_range[1]]:
            value = strip_quotes(token.value)
            if value in PLATFORM_SENTINELS or value == LITERAL_KEYWORD:
                return f"its DEPENDENCIES hold {value}"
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
        return sorted(_written_dependency(target, dep, registry) for dep in dependencies)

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
    new_targets: Dict[str, Union[CppTarget, FlatbuffersCppTarget]],
    registry: TargetRegistry,
    dry_run: bool = False
) -> None:
    """
    Write an updated CMakeLists.txt file, only modifying DEPENDENCIES blocks.

    All tokens outside of DEPENDENCIES blocks are preserved exactly as-is,
    including INCLUDES, COMMAND_ARGUMENTS, WORKING_DIRECTORY, CMake variables, etc.
    A call _unrewritable_reason names is left unchanged, with a warning on
    stderr.
    """
    try:
        original_text = cmake_path.read_bytes().decode('utf-8')
    except (IOError, OSError):
        return

    replacements = []

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.value in ('cpp_library', 'cpp_binary', 'cpp_test', 'flatbuffer_cpp_library'):
            target_name = None
            paren_open_idx = None
            paren_close_idx = None

            j = i + 1
            while j < len(tokens):
                if tokens[j].value == '(':
                    paren_open_idx = j
                    break
                if not tokens[j].value.startswith('#'):
                    break
                j += 1

            if paren_open_idx is None:
                i += 1
                continue

            depth = 1
            k = paren_open_idx + 1
            while k < len(tokens) and depth > 0:
                if tokens[k].value == '(':
                    depth += 1
                elif tokens[k].value == ')':
                    depth -= 1
                    if depth == 0:
                        paren_close_idx = k
                elif tokens[k].value == 'TARGET':
                    m = k + 1
                    while m < len(tokens) and tokens[m].value.startswith('#'):
                        m += 1
                    if m < len(tokens):
                        target_name = tokens[m].value
                k += 1

            if target_name is None or paren_close_idx is None:
                i += 1
                continue

            if target_name not in new_targets or _is_up_to_date(
                    registry.targets[target_name], new_targets[target_name], registry):
                i = paren_close_idx + 1
                continue

            new_target = new_targets[target_name]
            dep_range = _find_dependencies_range(tokens, paren_open_idx, paren_close_idx)
            reason = _unrewritable_reason(tokens, paren_open_idx,
                                          paren_close_idx, dep_range)
            if reason is not None:
                print(f"Warning: {target_name}: {reason}, so its "
                      f"dependencies are left as declared", file=sys.stderr)
                i = paren_close_idx + 1
                continue
            replacements.append(_dependencies_edit(
                original_text, tokens, paren_open_idx, paren_close_idx, dep_range, new_target,
                registry))
            i = paren_close_idx + 1
        else:
            i += 1

    result = original_text
    for start, end, replacement in sorted(replacements, reverse=True):
        result = result[:start] + replacement + result[end:]

    if result != original_text:
        if dry_run:
            import difflib
            print("".join(difflib.unified_diff(
                original_text.splitlines(True), result.splitlines(True),
                fromfile=str(cmake_path), tofile=str(cmake_path))))
        else:
            if '\r\n' in original_text:
                result = result.replace('\r\n', '\n').replace('\n', '\r\n')
            cmake_path.write_bytes(result.encode('utf-8'))


# =============================================================================
# Directory Scanning
# =============================================================================

def find_cmake_lists(source_dir: Path) -> List[Path]:
    """Find all CMakeLists.txt files in a directory tree."""
    cmake_files = []
    for root, _, files in os.walk(source_dir):
        if 'CMakeLists.txt' in files:
            cmake_files.append(Path(root) / 'CMakeLists.txt')
    return cmake_files


CPP_RULES = {'cpp_library': CppLibrary, 'cpp_binary': CppBinary, 'cpp_test': CppTest}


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
        contents = cmake_path.read_bytes().decode('utf-8')
    except (IOError, OSError) as e:
        print(f"Warning: Could not read {cmake_path}: {e}", file=sys.stderr)
        return [], []

    # Calculate relative path from source root
    cmake_dir = cmake_path.parent
    try:
        relative_path = str(cmake_dir.relative_to(source_root)).replace('\\', '/')
    except ValueError:
        relative_path = str(cmake_dir).replace('\\', '/')

    script = parse(contents)
    targets = []

    for statement in script.statements:
        if statement.name.value in CPP_RULES:
            target = parse_cpp_target(CPP_RULES[statement.name.value], relative_path, statement)
            target.header_dir = target.header_dir or project_header_dir(cmake_dir)
            targets.append(target)
            registry.register_target(target)
        elif statement.name.value == 'flatbuffer_cpp_library':
            target = parse_flatbuffer_cpp_library(relative_path, statement)
            targets.append(target)
            registry.register_target(target)
        elif statement.name.value in ('genrule', 'targets_codegen'):
            rule = parse_genrule(statement)
            registry.rules[rule.target] = rule
        else:
            # The name of a target is after TARGET in most rules, and otherwise comes first.
            words = [strip_quotes(token.value) for token in statement.arguments]
            registry.other_names.update(
                words[:1] + [after for word, after in zip(words, words[1:]) if word == 'TARGET'])

    return script.tokens, targets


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
    new_targets: Dict[str, Union[CppTarget, FlatbuffersCppTarget]] = {}

    for target_name, target in registry.targets.items():
        if target.third_party:
            new_targets[target_name] = target
        else:
            new_target, unknown = regenerate_target(target, registry, args.verbose)
            new_targets[target_name] = new_target
            all_unknown.update(unknown)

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
        write_cmake_lists(cmake_path, tokens, new_targets, registry, dry_run=args.dry_run)

    print()
    print("Done!")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
CMake File Synchronizer

Validates and updates CMakeLists.txt files:
- Detects files listed in CMakeLists.txt that no longer exist on disk
- Applies file renames detected by git (when using 'git mv')

This tool is intentionally conservative:
- It does NOT auto-add new files (multiple targets may share directories)
- It only removes references to files that don't exist
- It leaves alone what only CMake can resolve, and calls in a function or macro
- It preserves the exact casing and formatting of existing entries

Usage:
    python cmake_file_sync.py --source-dir Source
    python cmake_file_sync.py --source-dir Source --write
    python cmake_file_sync.py --source-dir Source --renames-only --write
    python cmake_file_sync.py --help

It shows what it would change, and changes the files only with --write.

Modes:
    Default: Check for missing files and follow git renames
    --renames-only: Only follow git renames, skip missing file detection
"""

import argparse
import logging
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

from cmake_parser import (
    CppBinary,
    CppTest,
    CppLibrary,
    CppTarget,
    FlatbuffersCppTarget,
    CMakeParseError,
    Token,
    add_project_settings,
    escape_unprintable_output,
    find_value_tokens,
    names_rule,
    parse_genrule,
    parse,
    parse_targets,
    read_as_spelled,
    read_cmake_file,
    strip_quotes,
    write_cmake_file,
)

# =============================================================================
# Logging Configuration
# =============================================================================

logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    """
    Configure logging based on verbosity settings.

    Args:
        verbose: Enable debug-level logging
        quiet: Suppress info-level logging, only show warnings/errors
    """
    if quiet:
        level = logging.WARNING
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.INFO

    logging.basicConfig(
        level=level,
        format="%(levelname)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)]
    )


# =============================================================================
# Git Integration
# =============================================================================

@dataclass
class GitStatus:
    """Represents the git status of a repository."""
    renames: Dict[str, str] = field(default_factory=dict)  # old_path -> new_path
    staged_files: Set[str] = field(default_factory=set)
    modified_files: Set[str] = field(default_factory=set)

    @property
    def has_renames(self) -> bool:
        return len(self.renames) > 0


class GitError(Exception):
    """Raised when a git operation fails."""
    pass


def run_git_command(args: List[str], cwd: Optional[Path] = None,
                    text_input: Optional[str] = None) -> subprocess.CompletedProcess:
    """
    Run a git command and return the result.

    Args:
        args: Git command arguments (without 'git' prefix)
        cwd: Working directory for the command
        text_input: What the command reads

    Returns:
        CompletedProcess with stdout/stderr captured

    Raises:
        GitError: If git command fails
    """
    try:
        result = subprocess.run(
            ['git'] + args,
            capture_output=True,
            input=text_input,
            # Git gives names as UTF-8, whatever the console uses.
            encoding='utf-8',
            errors='surrogateescape',
            cwd=cwd,
            check=False
        )
        return result
    except FileNotFoundError:
        raise GitError("git executable not found in PATH")
    except Exception as e:
        raise GitError(f"Failed to run git command: {e}")


def get_git_status(repo_path: Optional[Path] = None) -> GitStatus:
    """
    Parse git status to detect file renames and other changes.

    Args:
        repo_path: Path to git repository (defaults to current directory)

    Returns:
        GitStatus object with parsed information
    """
    status = GitStatus()

    # With -z, git neither quotes nor escapes a name.
    result = run_git_command(
        ['-c', 'status.renames=true', 'status', '--porcelain=v1', '-z'], cwd=repo_path)

    if result.returncode != 0:
        logger.warning(f"git status failed: {result.stderr}")
        return status

    fields = iter(result.stdout.split('\0'))
    for entry in fields:
        if len(entry) < 4:
            continue

        index_status = entry[0]
        worktree_status = entry[1]
        filename = entry[3:]

        # The old name of a renamed or copied file follows as a field of its own.
        if index_status in 'RC' or worktree_status in 'RC':
            old_path = next(fields, '')
            if 'R' in (index_status, worktree_status):
                status.renames[old_path] = filename
                logger.debug(f"Detected rename: {old_path} -> {filename}")

        # Track other file states
        if index_status in ('A', 'M', 'D', 'R', 'C'):
            status.staged_files.add(filename)

        if worktree_status == 'M':
            status.modified_files.add(filename)

    return status


def find_ignored_directories(parent: Path, names: List[str]) -> Set[str]:
    """
    Find the directories that git ignores.

    Args:
        parent: A directory
        names: Names of directories in it

    Returns:
        Those of the names that git ignores, and .git. No others when the
        directory is in no repository.
    """
    ignored = {name for name in names if name == '.git'}
    if names:
        try:
            result = run_git_command(['check-ignore', '-z', '--stdin'], cwd=parent,
                                     text_input='\0'.join(names))
            ignored.update(result.stdout.split('\0'))
        except GitError as e:
            logger.debug(f"Could not ask git about {parent}: {e}")
    return ignored.intersection(names)


def get_file_at_revision(
    file_path: str,
    revision: str = 'HEAD',
    repo_path: Optional[Path] = None
) -> Optional[str]:
    """
    Get the contents of a file at a specific git revision.

    Args:
        file_path: Path to the file (relative to repo root)
        revision: Git revision (default: HEAD)
        repo_path: Path to git repository

    Returns:
        File contents, or None if file doesn't exist at revision
    """
    result = run_git_command(['show', f'{revision}:{file_path}'], cwd=repo_path)

    if result.returncode != 0:
        logger.debug(f"Could not get {file_path} at {revision}: {result.stderr.strip()}")
        return None

    return result.stdout


# =============================================================================
# CMakeLists.txt Discovery
# =============================================================================

def find_cmake_lists(source_dir: Path) -> List[Path]:
    """
    Recursively find all CMakeLists.txt files in a directory.

    Skips directories that git ignores, and build directories, which can hold
    the sources of other projects.

    Args:
        source_dir: Directory to search

    Returns:
        List of paths to CMakeLists.txt files
    """
    cmake_files: List[Path] = []

    if not source_dir.exists():
        logger.warning(f"Source directory does not exist: {source_dir}")
        return cmake_files

    for root, dirs, files in os.walk(source_dir):
        root_path = Path(root)

        if 'CMakeCache.txt' in files and root_path != source_dir:
            dirs.clear()
            continue

        # Filter out ignored directories (modifying dirs in-place)
        ignored = find_ignored_directories(root_path, dirs)
        dirs[:] = [d for d in dirs if d not in ignored]

        if 'CMakeLists.txt' in files:
            cmake_path = root_path / 'CMakeLists.txt'
            cmake_files.append(cmake_path)
            logger.debug(f"Found: {cmake_path}")

    return sorted(cmake_files)


# =============================================================================
# File Path Utilities
# =============================================================================

@dataclass
class FileMapping:
    """Represents a mapping of files in a target before and after changes."""
    target_name: str
    cmake_path: Path
    source_dir: Optional[str]
    header_dir: Optional[str]
    old_sources: List[str] = field(default_factory=list)
    old_headers: List[str] = field(default_factory=list)
    new_sources: List[str] = field(default_factory=list)
    new_headers: List[str] = field(default_factory=list)

    @property
    def sources_changed(self) -> bool:
        return set(self.old_sources) != set(self.new_sources)

    @property
    def headers_changed(self) -> bool:
        return set(self.old_headers) != set(self.new_headers)

    @property
    def has_changes(self) -> bool:
        return self.sources_changed or self.headers_changed


def resolve_file_path(filename: str, directory: Path) -> Path:
    """
    Resolve a file path from CMakeLists.txt to a path on disk.

    Args:
        filename: An entry as the parsed target holds it, its quoting already
            removed. It is not unquoted again: a quoted argument's value may
            itself be spelled like a bracket argument.
        directory: Directory the entry resolves against: the CMakeLists.txt's
            own, or what CppTarget.header_directory_in or source_directory_in
            returns for the list the entry is in

    Returns:
        `filename` under `directory`
    """
    return directory / filename


def normalize_path(path: str) -> str:
    """Normalize a path for comparison (lowercase, forward slashes)."""
    return str(path).replace('\\', '/').lower()


def find_rename(
    file_path: str,
    renames: Dict[str, str],
    directory: Path
) -> Optional[Tuple[str, str]]:
    """
    Find the git rename of the file that an entry names.

    Args:
        file_path, renames, directory: What apply_rename takes.

    Returns:
        The old and new path of the rename, with forward slashes, or None.
    """
    path = '/' + _real_path(file_path, directory).lower()
    for old_path, new_path in renames.items():
        old_path = old_path.replace('\\', '/')
        if path.endswith('/' + old_path.lower()):
            return old_path, new_path.replace('\\', '/')
    return None


def _real_path(file_path: str, directory: Path) -> str:
    """The full path of an entry, without links in that of its directory, as git gives paths."""
    path = os.path.join(os.path.realpath(directory), file_path)
    return os.path.abspath(path).replace('\\', '/')


def apply_rename(
    file_path: str,
    renames: Dict[str, str],
    directory: Path
) -> str:
    """
    Apply a git rename to a file path if applicable.

    Args:
        file_path: An entry as the parsed target holds it, as
            resolve_file_path takes it
        renames: Dictionary of old_path -> new_path renames, absolute or
            relative to a directory above `directory`
        directory: Directory the entry resolves against, as resolve_file_path
            takes it

    Returns:
        Updated file path. Unchanged if no rename applies, and if the file
        has left `directory`, because it may belong to another target now.
    """
    rename = find_rename(file_path, renames, directory)
    if rename is None:
        return file_path
    old_path, new_path = rename
    if posixpath.dirname(old_path) == posixpath.dirname(new_path):
        # Keep the folder as it is spelled.
        renamed = file_path[:len(file_path) - len(posixpath.basename(old_path))]
        renamed += posixpath.basename(new_path)
    else:
        folder = _real_path('.', directory)
        path = _real_path(file_path, directory)
        moved = path[:len(path) - len(old_path)] + new_path
        if not moved.lower().startswith(folder.lower() + '/'):
            return file_path
        renamed = moved[len(folder) + 1:]
    logger.debug(f"Applying rename: {file_path} -> {renamed}")
    return renamed


@dataclass(eq=False)
class MovedEntry:
    """An entry of a file list whose name git reports as that of a renamed file."""
    target: Union[CppTarget, FlatbuffersCppTarget]
    keywords: Tuple[str, ...]  # Where the entry is, as find_value_tokens takes it
    visibility: Optional[str]
    entry: str
    renamed: str
    old: Path
    new: Path

    def is_gone(self) -> bool:
        """Whether nothing but the renamed file has the old name."""
        return not self.old.exists() or (self.new.exists() and self.old.samefile(self.new))


def find_outdated(moved: List[MovedEntry]) -> List[MovedEntry]:
    """
    Find the entries that still mean the file that git has renamed.

    Another file can have the old name by now, and then the entry means that
    one. If it got the name by a rename too, and an entry still has to follow
    that, the list is from before both of them.
    """
    outdated = [item for item in moved if item.is_gone()]
    while True:
        taken = {normalize_path(str(item.new)) for item in outdated}
        more = [item for item in moved
                if item not in outdated and normalize_path(str(item.old)) in taken]
        if not more:
            return outdated
        outdated += more


# =============================================================================
# Filesystem Validation
# =============================================================================

# File extensions for source and header files
SOURCE_EXTENSIONS = {'.cpp', '.cc', '.cxx', '.c'}
HEADER_EXTENSIONS = {'.hpp', '.h', '.hxx', '.hh'}
SCHEMA_EXTENSIONS = {'.fbs'}


def file_exists_case_insensitive(file_path: Path) -> bool:
    """
    Check if a file exists, using case-insensitive matching on Windows.

    Args:
        file_path: Path to check

    Returns:
        True if the file exists (case-insensitive on Windows)
    """
    if file_path.exists():
        return True

    # On Windows, try case-insensitive lookup
    if not file_path.parent.exists():
        return False

    target_name = file_path.name.lower()
    try:
        for item in file_path.parent.iterdir():
            if item.name.lower() == target_name:
                return True
    except (PermissionError, OSError):
        pass

    return False


def check_file_exists(directory: Path, file_path: str) -> bool:
    """
    Check if a file referenced in CMakeLists.txt exists on disk.

    Args:
        directory: Directory the entry resolves against, as resolve_file_path
            takes it
        file_path: An entry as the parsed target holds it, as
            resolve_file_path takes it

    Returns:
        True if the file exists
    """
    return file_exists_case_insensitive(
        resolve_file_path(file_path, directory))


@dataclass
class TargetChanges:
    """Changes detected for a single target."""
    target_name: str
    missing_sources: List[str] = field(default_factory=list)  # Listed but don't exist
    missing_headers: List[str] = field(default_factory=list)  # Listed but don't exist
    missing_schemas: List[str] = field(default_factory=list)  # Listed but don't exist

    @property
    def has_changes(self) -> bool:
        return bool(
            self.missing_sources or
            self.missing_headers or
            self.missing_schemas
        )

    def summary(self) -> str:
        """Return a human-readable summary of changes."""
        parts = []
        if self.missing_sources:
            parts.append(f"{len(self.missing_sources)} missing sources")
        if self.missing_headers:
            parts.append(f"{len(self.missing_headers)} missing headers")
        if self.missing_schemas:
            parts.append(f"{len(self.missing_schemas)} missing schemas")
        return ", ".join(parts) if parts else "no changes"


def compute_target_changes(
    cmake_dir: Path,
    target: Union[CppTarget, FlatbuffersCppTarget],
    assume_present: Optional[Set[str]] = None
) -> TargetChanges:
    """
    Check which files listed in CMakeLists.txt don't exist on disk.

    This is conservative - it only detects missing files, not new files.
    Auto-discovering new files is error-prone because:
    - Multiple targets may exist in the same directory
    - Not all files in a directory should be in a target
    - File casing issues on Windows cause false positives

    Args:
        cmake_dir: Directory containing CMakeLists.txt
        target: The parsed target
        assume_present: Entries, or full paths of files, to treat as existing
            whatever the filesystem says. Git's index is what named these, and
            it is authoritative about what a file is now called; a `git mv`
            whose destination has not landed on disk yet must not read as a
            file to delete.

    Returns:
        TargetChanges with lists of missing files
    """
    changes = TargetChanges(target_name=target.target)
    exempt = {normalize_path(path) for path in assume_present or ()}

    def judged(entry: str, directory: Path) -> bool:
        """Whether this tool is in a position to call `entry` missing.

        Nothing is expanded, unescaped or split here. An entry that is not
        read_as_spelled is not judged: one holding a `$` names something only
        CMake can resolve, one holding a backslash names a file other than its
        spelling (`My\\ File.cpp` is `My File.cpp`), and one holding a `;`
        names a list of files (`A.cpp;B.cpp`). A tool that cannot read an
        entry as CMake does must never conclude the file behind it is gone --
        deleting the entry would drop a whole platform's source list. Neither
        is one that can be the name of a rule, whose files the build makes.
        """
        if normalize_path(entry) in exempt or names_rule(entry):
            return False
        return read_as_spelled(entry) and not (
            exempt and normalize_path(_real_path(entry, directory)) in exempt)

    if isinstance(target, FlatbuffersCppTarget):
        # Check schemas
        for schema in target.schemas:
            if judged(schema, cmake_dir) and not check_file_exists(cmake_dir, schema):
                changes.missing_schemas.append(schema)

    elif isinstance(target, (CppBinary, CppLibrary, CppTest)):
        for keyword, directory, entries, missing in (
                ('SOURCE_DIR', target.source_directory_in(cmake_dir),
                 target.sources, changes.missing_sources),
                ('HEADER_DIR', target.header_directory_in(cmake_dir),
                 target.headers, changes.missing_headers)):
            # A directory only CMake can resolve leaves every entry of its
            # list unjudged, for the reason `judged` gives.
            if directory is None:
                if entries:
                    logger.warning(
                        f"  {target.target}: {keyword} cannot be resolved "
                        f"without CMake, so its files are not checked")
                continue
            for entry in entries:
                if not judged(entry, directory) or check_file_exists(directory, entry):
                    continue
                if (keyword == 'HEADER_DIR' and not target.header_dir
                        and check_file_exists(cmake_dir, entry)):
                    # The project may set HEADER_DIR where this tool does not see it.
                    logger.warning(f"  {target.target}: {entry} is not in {directory}, but beside "
                                   f"the CMakeLists.txt, so it is left in place")
                else:
                    missing.append(entry)

    return changes


# =============================================================================
# CMakeLists.txt Update Logic
# =============================================================================

@dataclass
class SyncResult:
    """Result of synchronizing a CMakeLists.txt file."""
    cmake_path: Path
    targets_updated: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    original_content: str = ""
    updated_content: str = ""

    @property
    def has_changes(self) -> bool:
        return self.original_content != self.updated_content

    @property
    def success(self) -> bool:
        return len(self.errors) == 0


def locate_token(content: str, line_starts: List[int],
                 token: Token) -> Optional[Tuple[int, int]]:
    """Where a token is in the text, or None with a warning when it is not where it says."""
    if 0 <= token.line < len(line_starts):
        line_start = line_starts[token.line]
        start = line_start + token.column
        end = start + len(token.value)
        if ('\n' not in content[line_start:start]
                and content[start:end] == token.value):
            return start, end
    logger.warning(
        f"Skipping {token.value} at line {token.line + 1}: "
        f"the text there no longer matches"
    )
    return None


def find_line_starts(content: str) -> List[int]:
    """The offset of each line."""
    return [0] + [index + 1 for index, character in enumerate(content)
                  if character == '\n']


def replace_tokens_in_content(content: str, edits: List[Tuple[Token, str]]) -> str:
    """Write another value in place of each token, quoted like it or as the value needs.

    Args:
        content: The text the tokens were parsed from.
        edits: Tokens with the values that they get, without quotes.

    Returns:
        The text with those values, and otherwise as it was.
    """
    line_starts = find_line_starts(content)
    spans: Dict[Tuple[int, int], str] = {}
    for token, value in edits:
        span = locate_token(content, line_starts, token)
        if span is not None:
            if strip_quotes(token.value) != token.value:
                value = token.value.replace(strip_quotes(token.value), value)
            elif re.search(r'[\s()#";$\\]', value):
                value = f'"{value}"'
            spans[span] = value
    for (start, end), value in sorted(spans.items(), reverse=True):
        content = content[:start] + value + content[end:]
    return content


def remove_tokens_from_content(content: str, tokens: List[Token]) -> str:
    """Delete `tokens` from `content`, leaving every other byte as it was.

    Regenerating a file list cannot reproduce what the parser flattens away --
    the PUBLIC/PRIVATE groups, the platform buckets, the comments, the `${VAR}`
    entries and any keyword this parser does not know -- and a list rebuilt
    without them is a different build. Removal therefore works on the exact
    spans the tokenizer reported, so an entry disappears and nothing else moves.

    Args:
        content: The text the tokens were parsed from.
        tokens: Tokens to delete, in any order, each possibly spanning
            lines. A token is removed only where the line and column it
            reports still hold its exact value, so tokens parsed from
            different text are skipped rather than spliced blindly.

    Returns:
        The text with those tokens removed, and with any line they emptied
        dropped along with them. `content` unchanged when `tokens` is empty.
    """
    if not tokens:
        return content

    line_starts = find_line_starts(content)
    spans: Set[Tuple[int, int]] = set()
    for token in tokens:
        span = locate_token(content, line_starts, token)
        if span is not None:
            spans.add(span)

    kept: List[str] = []
    # Where each removal lands in the returned text, to find the lines it
    # emptied.
    joins: List[int] = []
    cursor = 0
    length = 0
    for start, end in sorted(spans):
        if start < cursor:
            continue
        kept.append(content[cursor:start])
        length += start - cursor
        joins.append(length)
        cursor = end
    kept.append(content[cursor:])

    lines = ''.join(kept).split('\n')
    emptied: Set[int] = set()
    offset = 0
    joined = iter(joins)
    join = next(joined, None)
    for number, line in enumerate(lines):
        line_end = offset + len(line)
        while join is not None and join <= line_end:
            emptied.add(number)
            join = next(joined, None)
        offset = line_end + 1

    return '\n'.join(
        line for number, line in enumerate(lines)
        if number not in emptied or line.strip() != ''
    )


def read_targets(cmake_dir: Path, content: str) -> List[Union[CppTarget, FlatbuffersCppTarget]]:
    """Parse the targets of a CMakeLists.txt, with the HEADER_DIR that their project sets."""
    targets = parse_targets(content, str(cmake_dir))
    add_project_settings(targets, cmake_dir)
    return targets


def sync_cmake_with_filesystem(
    cmake_path: Path,
    content: Optional[str] = None,
    assume_present: Optional[Set[str]] = None,
    renames: Optional[Dict[str, str]] = None
) -> SyncResult:
    """
    Validate a CMakeLists.txt file against the filesystem.

    Detects files that are listed in CMakeLists.txt but don't exist on disk.
    This is conservative - it doesn't auto-add new files because:
    - Multiple targets may exist in the same directory
    - Not all files should be in every target
    - File casing issues on Windows cause false positives

    Args:
        cmake_path: Path to CMakeLists.txt
        content: Optional pre-loaded content, so a caller that has already
            rewritten the file in memory checks the names it just wrote rather
            than the ones on disk.
        assume_present: Files never reported missing, whatever the
            filesystem says. Forwarded to compute_target_changes.
        renames: The renames that git reports, to tell where a missing file
            went.

    Returns:
        SyncResult with original and updated content
    """
    result = SyncResult(cmake_path=cmake_path)

    if content is not None:
        result.original_content = content
    else:
        try:
            result.original_content = read_cmake_file(cmake_path)
        except IOError as e:
            result.errors.append(f"Failed to read file: {e}")
            return result

    try:
        targets = read_targets(cmake_path.parent, result.original_content)
        # The build makes these, so they are in no source directory.
        made = {output for statement in parse(result.original_content).statements
                if statement.command in ("genrule", "targets_codegen")
                for output in parse_genrule(statement).outputs}
    except CMakeParseError as e:
        result.errors.append(f"Failed to parse CMake: {e}")
        return result

    if not targets:
        logger.debug(f"No targets found in {cmake_path}")
        result.updated_content = result.original_content
        return result

    assume_present = made | (assume_present or set())
    cmake_dir = cmake_path.parent
    # Token positions all refer to original_content, so every removal is
    # collected before any is applied: splicing one target's entries would move
    # the lines the next target's tokens name.
    doomed: List[Token] = []

    for target in targets:
        changes = compute_target_changes(cmake_dir, target, assume_present)

        if not changes.has_changes:
            logger.debug(f"  {target.target}: all files exist")
            continue

        logger.info(f"  {target.target}: {changes.summary()}")

        # Log details of missing files
        for kind, files in (('source', changes.missing_sources),
                            ('header', changes.missing_headers),
                            ('schema', changes.missing_schemas)):
            for f in files:
                directory = cmake_dir
                if isinstance(target, CppTarget):
                    directory = (target.header_directory_in(cmake_dir) if kind == 'header'
                                 else target.source_directory_in(cmake_dir))
                rename = find_rename(f, renames or {}, directory)
                moved = f", now {rename[1]}" if rename else ""
                logger.info(f"    - {kind} (missing): {f}{moved}")

        if target.statement is None:
            result.errors.append(
                f"{target.target}: parsed without a statement, so its entries "
                f"cannot be located"
            )
            continue

        if isinstance(target, (CppBinary, CppLibrary, CppTest)):
            # The halves are searched separately because they resolve against
            # different directories: the same spelling under PUBLIC names a
            # file in header_dir and under PRIVATE one in source_dir. Searched
            # together, a missing private entry would take an existing public
            # namesake with it. `SOURCES PUBLIC` and the deprecated `HEADERS`
            # spelling both land in `headers`, so the public half searches both.
            missing = set(changes.missing_sources) | set(changes.missing_headers)
            keywords = ("SOURCES", "HEADERS")
            found = find_value_tokens(
                target.statement, ("SOURCES",),
                set(changes.missing_sources), visibility='private')
            found += find_value_tokens(
                target.statement, keywords,
                set(changes.missing_headers), visibility='public')
        elif isinstance(target, FlatbuffersCppTarget):
            missing = set(changes.missing_schemas)
            keywords = ("SCHEMAS",)
            found = find_value_tokens(target.statement, keywords, missing)
        else:
            continue

        located = {strip_quotes(token.value) for token in found}
        for entry in sorted(missing - located):
            # Reporting an entry missing and then not removing it would leave
            # the file silently unchanged behind an "updated" count.
            result.errors.append(
                f"{target.target}: '{entry}' does not exist but was not found "
                f"under {' or '.join(keywords)}, so it was left in place"
            )
        if not found:
            continue

        doomed.extend(found)
        result.targets_updated.append(target.target)

    result.updated_content = remove_tokens_from_content(
        result.original_content, doomed)
    return result


def update_cmake_content(
    cmake_path: Path,
    renames: Dict[str, str],
    content: Optional[str] = None
) -> SyncResult:
    """
    Update a CMakeLists.txt file content with renamed files.

    Args:
        cmake_path: Path to CMakeLists.txt
        renames: Dictionary of old_path -> new_path renames
        content: Optional pre-loaded content (if None, reads from disk)

    Returns:
        SyncResult with original and updated content
    """
    result = SyncResult(cmake_path=cmake_path)

    if content is not None:
        result.original_content = content
    else:
        try:
            result.original_content = read_cmake_file(cmake_path)
        except IOError as e:
            result.errors.append(f"Failed to read file: {e}")
            return result

    try:
        targets = read_targets(cmake_path.parent, result.original_content)
    except CMakeParseError as e:
        result.errors.append(f"Failed to parse CMake: {e}")
        return result

    if not targets:
        logger.debug(f"No targets found in {cmake_path}")
        result.updated_content = result.original_content
        return result

    cmake_dir = cmake_path.parent
    moved: List[MovedEntry] = []

    for target in targets:
        if isinstance(target, FlatbuffersCppTarget):
            lists = [(target.schemas, ("SCHEMAS",), None, cmake_dir)]
        else:
            # Renames in a directory that only CMake can resolve are left to the author.
            lists = [
                (target.sources, ("SOURCES",), 'private', target.source_directory_in(cmake_dir)),
                (target.headers, ("SOURCES", "HEADERS"), 'public',
                 target.header_directory_in(cmake_dir)),
            ]
        for entries, keywords, visibility, directory in lists:
            for entry in entries if directory is not None else []:
                renamed = apply_rename(entry, renames, directory)
                if renamed != entry and read_as_spelled(entry):
                    moved.append(MovedEntry(target, keywords, visibility, entry, renamed,
                                            directory / entry, directory / renamed))

    # Token positions refer to the original text, so all edits are applied together at the end.
    edits: List[Tuple[Token, str]] = []
    for item in find_outdated(moved):
        logger.info(f"  {item.target.target}: {item.entry} -> {item.renamed}")
        edits += [(token, item.renamed) for token in find_value_tokens(
                      item.target.statement, item.keywords, {item.entry}, item.visibility)
                  if strip_quotes(token.value) == item.entry]
        if item.target.target not in result.targets_updated:
            result.targets_updated.append(item.target.target)

    result.updated_content = replace_tokens_in_content(result.original_content, edits)
    return result


def sync_cmake_file(
    cmake_path: Path,
    git_status: Optional[GitStatus] = None,
    dry_run: bool = False,
    renames_only: bool = False
) -> SyncResult:
    """
    Synchronize a single CMakeLists.txt file.

    Args:
        cmake_path: Path to CMakeLists.txt
        git_status: Git status with rename information (optional)
        dry_run: If True, don't write changes
        renames_only: If True, only apply git renames, don't scan filesystem

    Returns:
        SyncResult with details of changes made
    """
    logger.debug(f"Processing: {cmake_path}")

    if renames_only:
        if git_status is None or not git_status.has_renames:
            return SyncResult(
                cmake_path=cmake_path,
                original_content="",
                updated_content=""
            )
        result = update_cmake_content(cmake_path, git_status.renames)
    else:
        # Renames first, then the filesystem check against the renamed names.
        # A `git mv` leaves the old name absent from disk, so running the
        # filesystem pass first deletes the entry the rename was about to
        # rewrite -- the entry is gone, the new name never appears, and the
        # target silently loses a source file.
        renamed_content: Optional[str] = None
        rename_targets: List[str] = []
        if git_status and git_status.has_renames:
            rename_result = update_cmake_content(
                cmake_path, git_status.renames)
            if not rename_result.success:
                return rename_result
            if rename_result.has_changes:
                renamed_content = rename_result.updated_content
                rename_targets = rename_result.targets_updated

        renames = git_status.renames if git_status else {}
        result = sync_cmake_with_filesystem(
            cmake_path, content=renamed_content,
            assume_present=set(renames.values()), renames=renames)

        if renamed_content is not None and result.success:
            # original_content has to stay what is on disk, or has_changes
            # compares the renamed text against itself and reports nothing.
            result.original_content = read_cmake_file(cmake_path)
            for target in rename_targets:
                if target not in result.targets_updated:
                    result.targets_updated.append(target)

    if not result.success:
        for error in result.errors:
            logger.error(f"{cmake_path}: {error}")
        return result

    if result.has_changes:
        if dry_run:
            logger.info(f"Would update: {cmake_path}")
            for target in result.targets_updated:
                logger.info(f"  - {target}")
        else:
            try:
                write_cmake_file(cmake_path, result.updated_content)
                logger.info(f"Updated: {cmake_path}")
                for target in result.targets_updated:
                    logger.info(f"  - {target}")
            except IOError as e:
                result.errors.append(f"Failed to write file: {e}")
                logger.error(f"Failed to write {cmake_path}: {e}")
    else:
        logger.debug(f"No changes needed: {cmake_path}")

    return result


# =============================================================================
# Main Entry Point
# =============================================================================

def create_argument_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description='Validate and update CMakeLists.txt files',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Preview: missing files and git renames (default)
    python cmake_file_sync.py --source-dir Source

    # Change the files
    python cmake_file_sync.py --source-dir Source --write

    # Only follow git renames (after using 'git mv')
    python cmake_file_sync.py --source-dir Source --renames-only --write

    # Verbose output for debugging
    python cmake_file_sync.py --source-dir Source --verbose

    # Process specific directory only
    python cmake_file_sync.py --source-dir Source/Core

Workflow for renames:
    1. Rename files using 'git mv old_name.cpp new_name.cpp'
    2. Run: python cmake_file_sync.py --renames-only --write
    3. Review changes with 'git diff'
    4. Commit

Workflow for deleted files:
    1. Delete files from disk
    2. Run: python cmake_file_sync.py  (preview)
    3. Run: python cmake_file_sync.py --write
    4. Review and commit
        """
    )

    parser.add_argument(
        '--source-dir', '-s',
        type=Path,
        default=Path('Source'),
        help='Root directory to scan for CMakeLists.txt files (default: Source)'
    )

    parser.add_argument(
        '--dry-run', '-n',
        action='store_true',
        help='Show what would be changed without writing files (default)'
    )

    parser.add_argument(
        '--renames-only', '-r',
        action='store_true',
        help='Only follow git renames, do not look for deleted files'
    )

    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose/debug output'
    )

    parser.add_argument(
        '--quiet', '-q',
        action='store_true',
        help='Suppress info output, only show warnings and errors'
    )

    return parser


@dataclass
class SyncSummary:
    """Summary of all synchronization operations."""
    total_files: int = 0
    files_updated: int = 0
    files_unchanged: int = 0
    files_with_errors: int = 0
    total_targets_updated: int = 0
    errors: List[Tuple[Path, str]] = field(default_factory=list)

    def add_result(self, result: SyncResult) -> None:
        self.total_files += 1
        if result.success:
            if result.has_changes:
                self.files_updated += 1
                self.total_targets_updated += len(result.targets_updated)
            else:
                self.files_unchanged += 1
        else:
            self.files_with_errors += 1
            for error in result.errors:
                self.errors.append((result.cmake_path, error))


def main() -> int:
    """
    Main entry point for the cmake_file_sync tool.

    Returns:
        Exit code (0 for success, non-zero for errors)
    """
    parser = create_argument_parser()
    parser.add_argument('--write', action='store_true',
                        help='Apply changes after reviewing the preview')
    args = parser.parse_args()
    if args.write and args.dry_run:
        parser.error('--write conflicts with --dry-run')
    args.dry_run = not args.write

    escape_unprintable_output()

    # Setup logging
    setup_logging(verbose=args.verbose, quiet=args.quiet)

    # Print header
    if not args.quiet:
        print("CMake File Synchronizer")
        print("=======================")
        print(f"Source directory: {args.source_dir}")
        if args.renames_only:
            print("Mode: RENAMES ONLY (applying git renames)")
        else:
            print("Mode: VALIDATE (detect missing files + apply git renames)")
        if args.dry_run:
            print("DRY RUN: No files will be modified")
        print()

    # Get git status for renames (optional, but nice to have)
    git_status = None
    try:
        git_status = get_git_status(args.source_dir)
        if git_status.has_renames:
            top = run_git_command(['rev-parse', '--show-toplevel'], args.source_dir).stdout
            top = os.path.realpath(top.rstrip('\n')).replace('\\', '/')
            git_status.renames = {f"{top}/{old}": f"{top}/{new}"
                                  for old, new in git_status.renames.items()}
            logger.info(f"Detected {len(git_status.renames)} git rename(s):")
            for old_path, new_path in git_status.renames.items():
                logger.info(f"  {old_path} -> {new_path}")
    except GitError as e:
        logger.debug(f"Could not get git status: {e}")
        if args.renames_only:
            logger.error(f"Git error in renames-only mode: {e}")
            return 1

    # In renames-only mode, require git renames
    if args.renames_only and (git_status is None or not git_status.has_renames):
        logger.info("No file renames detected in git status.")
        logger.info("Tip: Use 'git mv' to rename files before running with --renames-only.")
        return 0

    # Find CMakeLists.txt files
    logger.info(f"Scanning for CMakeLists.txt files in {args.source_dir}...")
    cmake_files = find_cmake_lists(args.source_dir)

    if not cmake_files:
        logger.warning(f"No CMakeLists.txt files found in {args.source_dir}")
        return 0

    logger.info(f"Found {len(cmake_files)} CMakeLists.txt file(s)")
    print()

    # Process each file
    if args.renames_only:
        logger.info("Applying git renames...")
    else:
        logger.info("Checking for missing files...")
    summary = SyncSummary()

    for cmake_path in cmake_files:
        result = sync_cmake_file(
            cmake_path,
            git_status=git_status,
            dry_run=args.dry_run,
            renames_only=args.renames_only
        )
        summary.add_result(result)

    # Print summary
    print()
    print("Summary")
    print("-------")
    print(f"Files scanned: {summary.total_files}")
    print(f"Files updated: {summary.files_updated}")
    print(f"Files unchanged: {summary.files_unchanged}")
    print(f"Targets updated: {summary.total_targets_updated}")

    if summary.files_with_errors > 0:
        print(f"Files with errors: {summary.files_with_errors}")
        for cmake_path, error in summary.errors:
            print(f"  {cmake_path}: {error}")
        return 1

    if args.dry_run and summary.files_updated > 0:
        print()
        print("Run with --write to apply changes.")

    print()
    print("Done.")
    return 0


if __name__ == '__main__':
    sys.exit(main())

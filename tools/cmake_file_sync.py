#!/usr/bin/env python3
"""
CMake File Synchronizer

Validates and updates CMakeLists.txt files:
- Detects files listed in CMakeLists.txt that no longer exist on disk
- Applies file renames detected by git (when using 'git mv')

Run it before you commit, because git only tells it about changes that are not
committed yet.

This tool is intentionally conservative:
- It does NOT auto-add new files (multiple targets may share directories)
- It only removes references to files that are certainly gone: git once had them,
  does not ignore them, and has not left them out of this checkout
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
import functools
import logging
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple, Union

from cmake_parser import (
    CPP_TEST_SINGLE_VALUE,
    LIST_DIRECTORY_VARIABLES,
    NO_HEADER_FOLDER,
    CppBinary,
    CppTest,
    CppLibrary,
    CppTarget,
    FlatbuffersCppTarget,
    CMakeParseError,
    CMakeScript,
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
    """What git reports about the files of a repository."""
    renames: Dict[str, str] = field(default_factory=dict)  # old_path -> new_path
    deleted: Set[str] = field(default_factory=set)

    @property
    def has_renames(self) -> bool:
        return len(self.renames) > 0


class GitError(Exception):
    """Raised when a git operation fails."""
    pass


@functools.lru_cache(maxsize=None)
def _find_local_variables() -> FrozenSet[str]:
    """The names of the environment variables that are about a single repository."""
    names = subprocess.run(['git', 'rev-parse', '--local-env-vars'], capture_output=True, text=True,
                           check=False).stdout.split()
    return frozenset(names) - {'GIT_CONFIG_PARAMETERS', 'GIT_CONFIG_COUNT'}


def _environment_in(folder: Optional[Path]) -> Optional[Dict[str, str]]:
    """The environment for git in a folder, or None for that of this process.

    A hook gets variables such as GIT_INDEX_FILE, which name parts of its own repository. A submodule
    must not see them.
    """
    if (folder is None or not any(name.startswith('GIT_') for name in os.environ)
            or find_repository(folder) == find_repository(Path.cwd())):
        return None
    return {name: value for name, value in os.environ.items() if name not in _find_local_variables()}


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
            env=_environment_in(cwd),
            check=False
        )
        return result
    except FileNotFoundError:
        raise GitError("git executable not found in PATH")
    except Exception as e:
        raise GitError(f"Failed to run git command: {e}")


def get_git_status(repo_path: Optional[Path] = None) -> GitStatus:
    """
    Parse git status to detect renamed and deleted files.

    Args:
        repo_path: Path to git repository (defaults to current directory)

    Returns:
        GitStatus object with paths relative to the top of the repository

    Raises:
        GitError: If git cannot tell the status
    """
    status = GitStatus()

    # With -z, git neither quotes nor escapes a name. Without a limit, it finds the renames of a large
    # change, too.
    result = run_git_command(['-c', 'status.renames=true', '-c', 'status.renameLimit=0',
                              'status', '--porcelain=v1', '-z'], cwd=repo_path)

    if result.returncode != 0:
        raise GitError(f"git status failed: {result.stderr.strip()}")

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
            if worktree_status == 'D':  # The new file is gone, too.
                status.deleted.add(filename)
                if index_status == 'R':
                    status.deleted.add(old_path)
            elif 'R' in (index_status, worktree_status):
                status.renames[old_path] = filename
                logger.debug(f"Detected rename: {old_path} -> {filename}")
        elif 'D' in (index_status, worktree_status):
            status.deleted.add(filename)

    return status


def real_path(path: Union[str, Path]) -> str:
    """The full path of a file or folder without links, as far as the system tells it."""
    try:
        return os.path.realpath(path)
    except OSError:  # Windows can refuse to look at a drive.
        return os.path.abspath(path)


def find_repository(path: Path) -> Optional[Path]:
    """The top directory of the git repository around a directory, even if git refuses to read it."""
    path = Path(real_path(path))
    return next((folder for folder in (path, *path.parents) if os.path.exists(folder / '.git')), None)


def locate_in_git(path: str) -> Tuple[Optional[Path], str]:
    """The repository of a file, which need not exist, and the full path that the file has there."""
    folder, name = os.path.split(path)
    folder = real_path(folder).replace('\\', '/').rstrip('/')
    return find_repository(Path(folder + '/')), f"{folder}/{name}"


def get_status_of(folders: Iterable[Path]) -> GitStatus:
    """
    Ask git about all repositories that some directories belong to.

    Args:
        folders: The directories, some of which can be in a submodule

    Returns:
        GitStatus object with full paths, an empty one without a repository

    Raises:
        GitError: If git cannot tell the status of a repository
    """
    status = GitStatus()
    for repository in sorted({find_repository(folder) for folder in folders} - {None}):
        top = repository.as_posix().rstrip('/')
        found = get_git_status(repository)
        status.renames.update((f"{top}/{old}", f"{top}/{new}") for old, new in found.renames.items())
        status.deleted.update(f"{top}/{path}" for path in found.deleted)
    return status


def find_ignored(directory: Path, paths: List[str]) -> Set[str]:
    """
    Find the files and directories that git ignores.

    Args:
        directory: A directory
        paths: Paths in the same repository, full or relative to the directory

    Returns:
        Those that git ignores, none when the directory is in no repository
    """
    if not paths:
        return set()
    try:
        result = run_git_command(['check-ignore', '-z', '--stdin'], cwd=directory,
                                 text_input='\0'.join(paths))
    except GitError as e:
        logger.debug(f"Could not ask git about {directory}: {e}")
        return set()
    return set(result.stdout.split('\0')).intersection(paths)


@functools.lru_cache(maxsize=None)
def _find_not_checked_out(repository: Path) -> Tuple[Dict[str, str], List[str]]:
    """The full paths of the files that git does not look at, with the reason, and of the submodules
    that are not checked out."""
    top = repository.as_posix().rstrip('/')
    files: Dict[str, str] = {}
    submodules: List[str] = []
    try:
        listed = run_git_command(['ls-files', '--stage', '-v', '-z'], cwd=repository).stdout
    except GitError as e:
        logger.debug(f"Could not ask git about {repository}: {e}")
        return files, submodules
    for entry in listed.split('\0'):
        kind, _, name = entry.partition('\t')
        if kind[2:].startswith('160000 '):
            if not os.path.exists(repository / name / '.git'):
                submodules.append(f'{top}/{name}')
        elif kind[:1] in ('S', 's'):
            files[f'{top}/{name}'] = "this is a sparse checkout"
        elif kind[:1].islower():
            files[f'{top}/{name}'] = "git is told to assume that they have not changed"
    return files, submodules


def find_missing_submodules(repository: Path) -> List[str]:
    """The full paths of the submodules of a repository that are not checked out."""
    return _find_not_checked_out(repository)[1]


def why_not_checked_out(path: str, repository: Path) -> str:
    """
    Tell why git left out a file that a commit has.

    Args:
        path: The full path of a file that is not on disk
        repository: The top directory of its repository

    Returns:
        The reason, or an empty string if git left nothing out there
    """
    files, submodules = _find_not_checked_out(repository)
    module = next((folder for folder in submodules if path.startswith(folder + '/')), None)
    return f"the submodule {module} is not checked out" if module else files.get(path, "")


def find_former(repository: Path, paths: Iterable[str]) -> Tuple[Set[str], str]:
    """
    Find the files that a commit has had.

    Args:
        repository: The top directory of a repository
        paths: Full paths of files in it

    Returns:
        Those that the last commit or one before it has added, and why the others are none of them
    """
    top = repository.as_posix().rstrip('/') + '/'
    names = ''.join(f":(top,literal,icase){path[len(top):]}\n" for path in paths)
    reason = "git finds no commit that has them"
    try:
        result = run_git_command(
            ['-c', 'log.showRoot=true', '-c', 'log.showSignature=false', 'log', '--stdin', '--format=',
             '--name-only', '-z', '-m', '--no-renames', '--full-history', '--diff-filter=A'],
            cwd=repository, text_input=f"HEAD\n--\n{names}")
        had = {normalize_path(top + name) for name in result.stdout.split('\0')}
        found = {path for path in paths if normalize_path(path) in had}
        if len(found) < len(set(paths)):
            answer = run_git_command(['rev-parse', '--is-shallow-repository', '--verify', '-q', 'HEAD'],
                                     cwd=repository)
            if answer.stdout.startswith('true'):
                reason = "this shallow clone has no commit with them"
            elif result.returncode and not answer.returncode:  # There are commits.
                reason = "git cannot read all commits"
        return found, reason
    except GitError as e:
        logger.debug(f"Could not ask git about {repository}: {e}")
        return set(), reason


# =============================================================================
# CMakeLists.txt Discovery
# =============================================================================

def find_cmake_lists(source_dir: Path) -> List[Path]:
    """
    Recursively find all CMakeLists.txt files in a directory.

    Skips what git ignores, and build directories, which can hold the sources
    of other projects.

    Args:
        source_dir: Directory to search

    Returns:
        List of paths to CMakeLists.txt files
    """
    cmake_files: List[Path] = []

    if not source_dir.exists():
        logger.warning(f"Source directory does not exist: {source_dir}")
        return cmake_files

    # Starting git takes a while, so it is asked once for all directories of a level.
    level = [(source_dir, source_dir)]  # Each with a directory above it in the same repository
    while level:
        found: Dict[Path, List[Tuple[Path, bool]]] = {}
        for folder, top in level:
            _, folders, files = next(os.walk(folder), ('', [], []))
            if 'CMakeCache.txt' in files and folder != source_dir:
                continue
            if '.git' in folders or '.git' in files:
                top = folder
            entries = found.setdefault(top, [])
            entries += [(folder / name, True) for name in folders
                        if name != '.git' and not _is_link(folder / name)]
            if 'CMakeLists.txt' in files:
                entries.append((folder / 'CMakeLists.txt', False))
        level = []
        for top, entries in found.items():
            names = {path: path.relative_to(top).as_posix() for path, _ in entries}
            ignored = find_ignored(top, list(names.values()))
            for path, is_folder in entries:
                if names[path] in ignored:
                    logger.debug(f"Ignored: {path}")
                elif is_folder:
                    level.append((path, top))
                else:
                    cmake_files.append(path)
                    logger.debug(f"Found: {path}")

    return sorted(cmake_files)


def _is_link(folder: Path) -> bool:
    """Whether a directory is really somewhere else."""
    return os.path.islink(folder) or getattr(os.path, 'isjunction', os.path.islink)(folder)


# =============================================================================
# File Path Utilities
# =============================================================================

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


@functools.lru_cache(maxsize=2)
def _index_renames(renames: Tuple[Tuple[str, str], ...]) -> Tuple[Dict[str, Tuple[str, str]],
                                                                  Dict[str, List[Tuple[str, str, str]]]]:
    """Prepare renames, so that nobody has to look at each of them for each entry of a list.

    Args:
        renames: The old and the new path of each file

    Returns:
        Two dictionaries whose keys are paths in lowercase. One gives the rename of a file by its old
        path. The other one has the folders that a file was in, with the old path of the file, that of
        the folder, and the new one of the folder, which is empty if the file has another name there.
    """
    files: Dict[str, Tuple[str, str]] = {}
    folders: Dict[str, List[Tuple[str, str, str]]] = {}
    for old, new in renames:
        old, new = old.replace('\\', '/'), new.replace('\\', '/')
        files.setdefault(old.lower(), (old, new))
        folder = posixpath.dirname(old)
        while folder.strip('/'):
            name = old[len(folder):]
            folders.setdefault(folder.lower(), []).append(
                (old, folder, new[:-len(name)] if new.endswith(name) else ''))
            folder = posixpath.dirname(folder)
    return files, folders


def find_rename(
    file_path: str,
    renames: Dict[str, str],
    directory: Path
) -> Optional[Tuple[str, str]]:
    """
    Find the git rename of the file that an entry names.

    For a folder, that is the one that all files in it have in common.

    Args:
        file_path, renames, directory: What apply_rename takes.

    Returns:
        The old and new path of the rename, with forward slashes, or None.
    """
    full = _real_path(file_path, directory)
    files, folders = _index_renames(tuple(renames.items()))
    # The paths can be relative to the repository.
    parts = full.lower().split('/')
    ends = ['/'.join(parts[index:]) for index in range(len(parts))]
    for end in ends:
        if end in files:
            return files[end]

    # Of the folders that a file was in, the closest one counts.
    moves: Dict[str, Tuple[str, str]] = {}
    for end in ends:
        for old_path, folder, moved in folders.get(end, ()):
            moves.setdefault(old_path, (folder, moved))
    found = set(moves.values())
    folder, moved = found.pop() if len(found) == 1 else ('', '')
    # Files can have stayed behind. But on Windows, the old name also leads to a folder of which only
    # the case has changed.
    if not moved or _has_files(Path(full)) and not _is_same(full, full[:-len(folder)] + moved):
        return None
    return folder, moved


def _is_same(one: str, other: str) -> bool:
    """Whether two paths lead to the same file or folder."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def _has_files(path: Path) -> bool:
    """Whether a path is a file or a folder with files. Git leaves empty folders where files were."""
    return os.path.isfile(path) or any(files for _, _, files in os.walk(path))


def _real_path(file_path: str, directory: Path) -> str:
    """The full path of an entry, without links in that of its directory, as git gives paths."""
    return os.path.abspath(os.path.join(real_path(directory), file_path)).replace('\\', '/')


def apply_rename(
    file_path: str,
    renames: Dict[str, str],
    directory: Path,
    new_directory: Optional[Path] = None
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
        new_directory: What the entry resolves against now, if that has moved

    Returns:
        Updated file path. Unchanged if no rename applies, and if the file
        has left the directory, because it may belong to another target now.
    """
    rename = find_rename(file_path, renames, directory)
    if rename is None:
        return file_path
    old_path, new_path = rename
    if new_directory is None and posixpath.dirname(old_path) == posixpath.dirname(new_path):
        # Keep the folder as it is spelled.
        name = file_path.rstrip('/')
        renamed = name[:len(name) - len(posixpath.basename(old_path))]
        renamed += posixpath.basename(new_path) + file_path[len(name):]
    else:
        folder = _real_path('.', new_directory or directory)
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
    names: Set[str]  # All entries of its list

    def is_gone(self) -> bool:
        """Whether nothing but the renamed file has the old name."""
        return not _has_files(self.old) or (self.new.exists() and self.old.samefile(self.new))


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

def find_on_disk(directory: Path, file_path: str) -> Optional[Path]:
    """
    Find a file, whatever the case of its name and of its folders.

    Args:
        directory: Directory the entry resolves against, as resolve_file_path
            takes it
        file_path: An entry as the parsed target holds it, as
            resolve_file_path takes it

    Returns:
        The path with the names that the disk has, or None without such a file
    """
    path = resolve_file_path(file_path, directory)
    if os.path.exists(path):
        return path
    path = directory
    for name in Path(file_path).parts:
        if not os.path.exists(path / name):
            try:
                names = [other for other in sorted(os.listdir(path)) if other.lower() == name.lower()]
            except OSError:
                return None
            if not names:
                return None
            name = names[0]
        path /= name
    return path


@dataclass
class TargetChanges:
    """Changes detected for a single target."""
    target_name: str
    missing_sources: List[str] = field(default_factory=list)  # Listed but don't exist
    missing_headers: List[str] = field(default_factory=list)  # Listed but don't exist
    missing_schemas: List[str] = field(default_factory=list)  # Listed but don't exist
    # The directory that each kind of files is looked up in
    directories: Dict[str, Path] = field(default_factory=dict)

    def lists(self) -> List[Tuple[str, List[str], Path]]:
        """The missing files of each kind, with their directory."""
        lists = (('source', self.missing_sources), ('header', self.missing_headers),
                 ('schema', self.missing_schemas))
        return [(kind, entries, self.directories[kind]) for kind, entries in lists if entries]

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


VARIABLES_RE = re.compile(r'(?:\$(?:ENV|CACHE)?\{(?:[^{}]|\$\{[^{}]*\})*\})+')


def find_hidden_directory(target: CppTarget, keyword: str, directory: Path, entries: List[str]) -> str:
    """
    Find the variables in a call that can hold its SOURCE_DIR or HEADER_DIR.

    Args:
        target: The parsed target
        keyword: The one of the two keywords that is asked for
        directory: The directory if no variable holds it
        entries: The files that are looked up in it

    Returns:
        The variables, or an empty string if the call names the directory, or if the usual one is right,
        because one of the files is there
    """
    tokens = target.statement.arguments if target.statement is not None else []
    before = [''] + [strip_quotes(token.value) for token in tokens]
    hidden = [token.value for token, word in zip(tokens, before)
              if VARIABLES_RE.fullmatch(token.value) and word not in CPP_TEST_SINGLE_VALUE]
    if not hidden or keyword in before or any(
            read_as_spelled(entry) and find_on_disk(directory, entry) for entry in entries):
        return ''
    return ' and '.join(hidden)


def compute_target_changes(
    cmake_dir: Path,
    target: Union[CppTarget, FlatbuffersCppTarget],
    assume_present: Optional[Set[str]] = None,
    git_status: Optional[GitStatus] = None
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
        git_status: What git reports, with full paths.

    Returns:
        TargetChanges with lists of missing files
    """
    changes = TargetChanges(target_name=target.target)
    exempt = {normalize_path(path) for path in assume_present or ()}
    git_status = git_status or GitStatus()
    deleted = {normalize_path(path) for path in git_status.deleted}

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
        changes.directories['schema'] = cmake_dir
        for schema in target.schemas:
            if judged(schema, cmake_dir) and not _is_on_disk(target.target, cmake_dir, schema):
                changes.missing_schemas.append(schema)

    elif isinstance(target, (CppBinary, CppLibrary, CppTest)):
        for kind, keyword, directory, entries, missing in (
                ('source', 'SOURCE_DIR', target.source_directory_in(cmake_dir),
                 target.sources, changes.missing_sources),
                ('header', 'HEADER_DIR', target.header_directory_in(cmake_dir),
                 target.headers, changes.missing_headers)):
            has_no_folder = keyword == 'HEADER_DIR' and target.header_dir == NO_HEADER_FOLDER
            named = cmake_dir / 'Include' if has_no_folder else directory
            changes.directories[kind] = named or cmake_dir
            if named is not None and entries and not _has_files(named):
                folder = normalize_path(_real_path('.', named)) + '/'
                if any(normalize_path(old).startswith(folder) for old in git_status.renames):
                    logger.warning(f"  {target.target}: git reports that the files in {named} have moved, "
                                   f"so its files are left in place. Change {keyword}")
                    continue
            hidden = find_hidden_directory(target, keyword, directory or cmake_dir, entries)
            if hidden and any(judged(entry, directory or cmake_dir) for entry in entries):
                logger.warning(f"  {target.target}: {hidden} can hold the {keyword}, so its files are not "
                               f"checked")
                continue
            # A directory only CMake can resolve leaves every entry of its
            # list unjudged, for the reason `judged` gives.
            if directory is None:
                if has_no_folder:
                    # The folder can also have gone with the last header in it.
                    missing += [entry for entry in entries if judged(entry, named)
                                and normalize_path(_real_path(entry, named)) in deleted]
                reason = target.unknown_directories(cmake_dir).get(keyword)
                if reason and any(judged(entry, cmake_dir) and entry not in missing for entry in entries):
                    logger.warning(f"  {target.target}: {reason}, so its files are not checked")
                continue
            for entry in entries:
                if not judged(entry, directory) or _is_on_disk(target.target, directory, entry):
                    continue
                if (keyword == 'HEADER_DIR' and not target.header_dir
                        and find_on_disk(cmake_dir, entry)):
                    # The project may set HEADER_DIR where this tool does not see it.
                    logger.warning(f"  {target.target}: {entry} is not in {directory}, but beside "
                                   f"the CMakeLists.txt, so it is left in place")
                else:
                    missing.append(entry)

    return changes


def _is_on_disk(target_name: str, directory: Path, entry: str) -> bool:
    """Whether the file of an entry exists, with a warning if the case of its name differs."""
    path = find_on_disk(directory, entry)
    if path is not None and not os.path.exists(resolve_file_path(entry, directory)):
        logger.warning(f"  {target_name}: {entry} has the name {os.path.relpath(path, directory)} on "
                       f"disk. This system does not take the two for the same".replace('\\', '/'))
    return path is not None


def find_former_directory(cmake_dir: Path, renames: Dict[str, str]) -> Optional[Path]:
    """The directory that git has moved the CMakeLists.txt of a directory away from, if it has."""
    list_file = normalize_path(_real_path('CMakeLists.txt', cmake_dir))
    return next((Path(old).parent for old, new in renames.items()
                 if normalize_path(new) == list_file), None)


def keep_doubtful(cmake_dir: Path, target: Union[CppTarget, FlatbuffersCppTarget],
                  changes: TargetChanges, git_status: Optional[GitStatus] = None) -> None:
    """
    Take files out of the missing ones that may not be gone, with a warning.

    Git tells which are gone: it once had them, does not ignore them, and has not left them out of
    this checkout. Where there is no git at all, their directory has to exist.
    """
    git_status = git_status or GitStatus()
    gone = {normalize_path(path) for path in (*git_status.deleted, *git_status.renames)}
    former = find_former_directory(cmake_dir, git_status.renames)
    before: Dict[str, Optional[Path]] = {}  # The directories as seen from the former CMakeLists.txt
    if former is not None:
        before['schema'] = former
        if isinstance(target, CppTarget):
            before['source'] = target.source_directory_in(former)
            before['header'] = target.header_directory_in(former)

    # The full path of each missing file, with the one from before the move
    files: Dict[str, str] = {}
    doubts: Dict[str, str] = {}
    has_git = find_repository(cmake_dir) is not None
    for kind, entries, directory in changes.lists():
        for entry in entries:
            path = _real_path(entry, directory)
            files[path] = _real_path(entry, before.get(kind) or directory)
            if files[path] != path and os.path.exists(files[path]):
                doubts[path] = (f"git has moved the CMakeLists.txt away from {former.as_posix()}, where "
                                f"they still exist")
            elif not has_git and not os.path.isdir(directory):
                doubts[path] = f"there is no folder {directory.as_posix()}"

    # Starting git takes a while, so it is asked once for all files of a repository.
    repositories: Dict[Optional[Path], Dict[str, str]] = {}  # The files by the path that git has
    for path in files:
        repository, name = locate_in_git(path)
        repositories.setdefault(repository, {})[name] = path
    for repository, names in repositories.items():
        if repository is None:
            reasons = dict.fromkeys(names, "they are in no repository" if has_git else "")
        else:
            reasons = {name: why_not_checked_out(name, repository) for name in names}
            reasons.update(dict.fromkeys(find_ignored(
                repository, [name for name in names if not reasons[name]]), "git ignores them"))
        for name, reason in reasons.items():
            if reason:
                doubts.setdefault(names[name], reason)

    places: Dict[Path, Dict[str, Set[str]]] = {}
    for path, old in files.items():
        if path not in doubts and has_git and not gone.intersection(map(normalize_path, (path, old))):
            for repository, name in map(locate_in_git, (path, old)):
                if repository is not None:
                    places.setdefault(repository, {}).setdefault(name, set()).add(path)
    found: Set[str] = set()
    for repository, paths in places.items():
        former_files, reason = find_former(repository, paths)
        for name, listed in paths.items():
            if name in former_files:
                found.update(listed)
            else:
                doubts.update(dict.fromkeys(listed, reason))
    for path in found:
        doubts.pop(path, None)

    kept: Dict[str, List[str]] = {}
    for _, entries, directory in changes.lists():
        for entry in list(entries):
            reason = doubts.get(_real_path(entry, directory))
            if reason:
                entries.remove(entry)
                kept.setdefault(reason, []).append(entry)
    for reason, entries in kept.items():
        logger.warning(f"  {target.target}: These missing files stay listed, because {reason}: "
                       f"{', '.join(entries)}")


# =============================================================================
# CMakeLists.txt Update Logic
# =============================================================================

@dataclass
class SyncResult:
    """Result of synchronizing a CMakeLists.txt file."""
    cmake_path: Path
    targets_updated: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)  # Calls that only CMake can read
    undecided: Set[str] = field(default_factory=set)  # Full paths of entries for the author to correct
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
            plain = value
            for variable in LIST_DIRECTORY_VARIABLES:
                plain = plain.replace(variable, '', 1) if plain.startswith(variable) else plain
            if strip_quotes(token.value) != token.value:
                value = token.value.replace(strip_quotes(token.value), value)
            elif re.search(r'[\s()#";$\\]', plain):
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


@functools.lru_cache(maxsize=None)
def parse_once(content: str) -> CMakeScript:
    """Parse a CMakeLists.txt, which several steps look at."""
    return parse(content)


def read_targets(cmake_dir: Path, content: str,
                 result: 'SyncResult') -> List[Union[CppTarget, FlatbuffersCppTarget]]:
    """Parse the targets of a CMakeLists.txt, with the HEADER_DIR that their project sets.

    Args:
        cmake_dir: Directory containing CMakeLists.txt
        content: Its text
        result: Gets a message for each call that says too little about its target

    Returns:
        The other targets
    """
    unreadable: List[CMakeParseError] = []
    targets = parse_targets(parse_once(content), str(cmake_dir), unreadable)
    result.skipped = [str(error) for error in unreadable]
    add_project_settings(targets, cmake_dir)
    return targets


def find_outputs(content: str) -> Set[str]:
    """The files that the build makes with the rules of a CMakeLists.txt, also in functions."""
    outputs: Set[str] = set()
    for statement in parse_once(content).statements:
        if statement.command in ("genrule", "targets_codegen"):
            try:
                outputs.update(parse_genrule(statement).outputs)
            except CMakeParseError as error:
                logger.debug(f"Skipping a rule: {error}")
    return outputs


def sync_cmake_with_filesystem(
    cmake_path: Path,
    content: Optional[str] = None,
    assume_present: Optional[Set[str]] = None,
    git_status: Optional[GitStatus] = None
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
        git_status: What git reports, with full paths, to tell where a missing
            file went.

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
        targets = read_targets(cmake_path.parent, result.original_content, result)
        # The build makes these, so they are in no source directory.
        made = find_outputs(result.original_content)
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
        changes = compute_target_changes(cmake_dir, target, assume_present, git_status)
        keep_doubtful(cmake_dir, target, changes, git_status)

        if not changes.has_changes:
            logger.debug(f"  {target.target}: all files exist")
            continue

        logger.info(f"  {target.target}: {changes.summary()}")

        # Log details of missing files
        for kind, files, directory in changes.lists():
            for f in files:
                rename = find_rename(f, git_status.renames if git_status else {}, directory)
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


# A list of files: its entries, where they are, as find_value_tokens takes it, and the directories that
# they can be relative to, in order, or None for one that only CMake can resolve
FileList = Tuple[List[str], Tuple[str, ...], Optional[str], List[Optional[Path]]]


def find_file_lists(target: Union[CppTarget, FlatbuffersCppTarget], cmake_dir: Path) -> List[FileList]:
    """The lists of files in a call, whose CMakeLists.txt is in a directory."""
    if isinstance(target, FlatbuffersCppTarget):
        return [(target.schemas, ("SCHEMAS",), None, [cmake_dir])]
    source_dir = target.source_directory_in(cmake_dir)
    header_dir = target.header_directory_in(cmake_dir)
    lists: List[FileList] = [
        (target.sources, ("SOURCES",), 'private', [source_dir]),
        (target.headers, ("SOURCES", "HEADERS"), 'public', [header_dir]),
        (target.data, ("DATA",), None, [source_dir]),
    ]
    # A header to precompile can also be beside the CMakeLists.txt.
    lists += [([entry for where, entry in target.precompiled if where == group],
               ("PRECOMPILE_HEADERS",), group, [directory, cmake_dir])
              for group, directory in (('private', source_dir), ('public', header_dir))]
    return lists


def find_listed(cmake_files: Iterable[Path]) -> Set[str]:
    """The full paths of all files that some CMakeLists.txt files list."""
    listed: Set[str] = set()
    for cmake_path in cmake_files:
        try:
            targets = read_targets(cmake_path.parent, read_cmake_file(cmake_path),
                                   SyncResult(cmake_path=cmake_path))
        except (OSError, CMakeParseError) as error:
            logger.debug(f"Skipping {cmake_path}: {error}")
            continue
        for target in targets:
            for entries, _, _, directories in find_file_lists(target, cmake_path.parent):
                for directory in directories if entries else []:
                    if directory is not None:
                        folder = Path(real_path(directory))
                        listed.update(os.path.abspath(folder / entry).replace('\\', '/') for entry in entries)
    return listed


def find_moved(
    entry: str,
    renames: Dict[str, str],
    directories: List[Tuple[Optional[Path], Optional[Path]]]
) -> Optional[Tuple[str, Path, Path]]:
    """
    Find out whether git reports that the file of an entry has a new name.

    Args:
        entry: An entry as the parsed target holds it. It can begin with the
            variable for the directory of the CMakeLists.txt.
        renames: What apply_rename takes
        directories: The directories that it can be relative to, in order, or
            None for one that only CMake can resolve, which is left to the
            author. Each has the one from before git has moved the
            CMakeLists.txt, or None if it has not. The last pair is that of
            the CMakeLists.txt itself.

    Returns:
        The new entry, and the full old and new path, or None
    """
    prefix = next((variable + '/' for variable in LIST_DIRECTORY_VARIABLES
                   if entry.startswith(variable + '/')), '')
    name = entry[len(prefix):]
    if not read_as_spelled(name) or name[:1] == '"':
        return None
    for directory, former in directories[-1:] if prefix else directories[:-1]:
        if directory is None:
            continue
        renamed = apply_rename(name, renames, directory)
        if renamed == name and former is not None:
            renamed = apply_rename(name, renames, former, directory)
        if renamed != name:
            return prefix + renamed, directory / name, directory / renamed
    return None


def update_cmake_content(
    cmake_path: Path,
    renames: Dict[str, str],
    content: Optional[str] = None,
    listed_elsewhere: Iterable[str] = ()
) -> SyncResult:
    """
    Update a CMakeLists.txt file content with renamed files.

    Args:
        cmake_path: Path to CMakeLists.txt
        renames: Dictionary of old_path -> new_path renames
        content: Optional pre-loaded content (if None, reads from disk)
        listed_elsewhere: The normalized paths that find_listed gives for all CMakeLists.txt files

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
        targets = read_targets(cmake_path.parent, result.original_content, result)
    except CMakeParseError as e:
        result.errors.append(f"Failed to parse CMake: {e}")
        return result

    if not targets:
        logger.debug(f"No targets found in {cmake_path}")
        result.updated_content = result.original_content
        return result

    cmake_dir = cmake_path.parent
    former = find_former_directory(cmake_dir, renames)
    moved: List[MovedEntry] = []
    listed: Set[str] = set()  # The full paths of all entries

    for target in targets:
        before = find_file_lists(target, former) if former is not None else []
        for index, (entries, keywords, visibility, directories) in enumerate(
                find_file_lists(target, cmake_dir)):
            names = {normalize_path(entry) for entry in entries}
            listed.update(normalize_path(_real_path(entry, directory)) for entry in entries
                          for directory in directories if directory is not None)
            pairs = list(zip([*directories, cmake_dir],
                             [*(before[index][3] if before else [None] * len(directories)), former]))
            found = [(entry, *move) for entry in entries
                     for move in [find_moved(entry, renames, pairs)] if move is not None]
            # The author can have moved the files, and changed the variable that holds their directory.
            doubtful = [entry for entry, _, _, new in found
                        if normalize_path(new.as_posix()).endswith('/' + normalize_path(entry))]
            keyword = 'HEADER_DIR' if visibility == 'public' else 'SOURCE_DIR'
            hidden = doubtful and isinstance(target, CppTarget) and find_hidden_directory(
                target, keyword, directories[0] or cmake_dir,
                entries + [renamed for entry, renamed, _, _ in found if entry not in doubtful])
            for entry, renamed, old, new in found:
                if hidden and entry in doubtful:
                    logger.warning(f"  {target.target}: git reports that {entry} is now {renamed}, but "
                                   f"{hidden} can hold the {keyword}. Change the entry if that is not so")
                else:
                    moved.append(MovedEntry(target, keywords, visibility, entry, renamed, old, new, names))

    # Token positions refer to the original text, so all edits are applied together at the end.
    edits: List[Tuple[Token, str]] = []
    outdated = find_outdated(moved)
    for item in moved:
        if item not in outdated and normalize_path(_real_path('.', item.new)) not in listed:
            logger.warning(f"  {item.target.target}: git reports that {item.entry} is now {item.renamed}, "
                           f"but there is another file with the old name. Add the new name if the target "
                           f"needs both")
    leaving = {normalize_path(_real_path('.', item.old)) for item in outdated}
    for item in outdated:
        changed = {normalize_path(other.entry) for other in outdated if other.names is item.names}
        if normalize_path(item.renamed) in item.names - changed:
            logger.info(f"  {item.target.target}: {item.entry} is now {item.renamed}, which is listed "
                        f"already, so the old name can go")
            continue
        if normalize_path(_real_path('.', item.new)) in listed.union(listed_elsewhere) - leaving:
            # Git also takes a new file for a renamed one if it is similar to one that is gone.
            logger.warning(f"  {item.target.target}: git reports that {item.entry} is now {item.renamed}, "
                           f"but another list has that file already. Change the entry or take it out")
            result.undecided.add(_real_path('.', item.old))
            continue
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
    renames_only: bool = False,
    listed_elsewhere: Iterable[str] = ()
) -> SyncResult:
    """
    Synchronize a single CMakeLists.txt file.

    Args:
        cmake_path: Path to CMakeLists.txt
        git_status: Git status with rename information (optional)
        dry_run: If True, don't write changes
        renames_only: If True, only apply git renames, don't scan filesystem
        listed_elsewhere: The normalized paths that find_listed gives for all CMakeLists.txt files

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
        result = update_cmake_content(cmake_path, git_status.renames,
                                      listed_elsewhere=listed_elsewhere)
    else:
        # Renames first, then the filesystem check against the renamed names.
        # A `git mv` leaves the old name absent from disk, so running the
        # filesystem pass first deletes the entry the rename was about to
        # rewrite -- the entry is gone, the new name never appears, and the
        # target silently loses a source file.
        renamed_content: Optional[str] = None
        rename_targets: List[str] = []
        present = set(git_status.renames.values()) if git_status else set()
        if git_status and git_status.has_renames:
            rename_result = update_cmake_content(
                cmake_path, git_status.renames, listed_elsewhere=listed_elsewhere)
            if not rename_result.success:
                return rename_result
            present |= rename_result.undecided
            if rename_result.has_changes:
                renamed_content = rename_result.updated_content
                rename_targets = rename_result.targets_updated

        result = sync_cmake_with_filesystem(
            cmake_path, content=renamed_content,
            assume_present=present,
            git_status=git_status)

        if renamed_content is not None and result.success:
            # original_content has to stay what is on disk, or has_changes
            # compares the renamed text against itself and reports nothing.
            result.original_content = read_cmake_file(cmake_path)
            for target in rename_targets:
                if target not in result.targets_updated:
                    result.targets_updated.append(target)

    for error in result.skipped:
        logger.warning(f"{cmake_path}: {error}, so this call is left as it is")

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

Workflow for renames, before the commit:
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

    # Find CMakeLists.txt files
    logger.info(f"Scanning for CMakeLists.txt files in {args.source_dir}...")
    cmake_files = find_cmake_lists(args.source_dir)

    if not cmake_files:
        logger.warning(f"No CMakeLists.txt files found in {args.source_dir}")
        return 0

    logger.info(f"Found {len(cmake_files)} CMakeLists.txt file(s)")

    # Get the renames of all repositories, also of a submodule that has no CMakeLists.txt here
    listed = find_listed(cmake_files)
    try:
        git_status = get_status_of({*(path.parent for path in cmake_files),
                                    *(Path(os.path.dirname(path)) for path in listed)})
    except GitError as e:
        logger.error(f"{e}. Without git, this tool would take renamed files for deleted ones, so it "
                     f"changes nothing")
        return 1

    if git_status.has_renames:
        logger.info(f"Detected {len(git_status.renames)} git rename(s):")
        for old_path, new_path in git_status.renames.items():
            logger.info(f"  {old_path} -> {new_path}")
    elif args.renames_only:
        logger.info("No file renames detected in git status.")
        logger.info("Tip: Use 'git mv' to rename files before running with --renames-only.")
        return 0
    print()

    # Process each file
    if args.renames_only:
        logger.info("Applying git renames...")
    else:
        logger.info("Checking for missing files...")
    summary = SyncSummary()
    listed = set(map(normalize_path, listed))

    for cmake_path in cmake_files:
        result = sync_cmake_file(
            cmake_path,
            git_status=git_status,
            dry_run=args.dry_run,
            renames_only=args.renames_only,
            listed_elsewhere=listed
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

#!/usr/bin/env python3
"""
vcpkg Package Scanner

Utilities for scanning vcpkg installations to discover packages and their headers,
and map them to CMake target names.
"""

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Protocol, Set

from cmake_parser import CppLibrary

if TYPE_CHECKING:
    from cmake_regenerate import TargetRegistry


class TargetRegistryProtocol(Protocol):
    """Protocol for target registry to avoid circular imports."""
    def register_target(self, target: CppLibrary) -> None: ...


# =============================================================================
# Include Directory Scanning
# =============================================================================

def scan_include_directory(
    include_dir: Path,
    target_name: str,
    registry: TargetRegistryProtocol,
    extensions: Optional[Set[str]] = None,
    verbose: bool = True
) -> int:
    """
    Scan an include directory and register all headers under a third-party target.

    Args:
        include_dir: Directory to scan for headers
        target_name: Name for the third-party target
        registry: Target registry to add to
        extensions: File extensions to consider as headers (default: .h, .hpp, .hxx, .hh, .inc)
        verbose: Whether to print status messages

    Returns:
        Number of headers registered
    """
    if extensions is None:
        extensions = {'.h', '.hpp', '.hxx', '.hh', '.inc'}

    if not include_dir.exists():
        if verbose:
            print(f"Warning: Include directory does not exist: {include_dir}")
        return 0

    headers = []
    for root, _, files in os.walk(include_dir):
        for file in files:
            if any(file.endswith(ext) for ext in extensions):
                full_path = Path(root) / file
                # Get path relative to include directory
                relative = full_path.relative_to(include_dir)
                headers.append(str(relative).replace('\\', '/'))

    if headers:
        target = CppLibrary(
            cmake_lists_path=None,
            target=target_name,
            sources=[],
            headers=headers,
            public_dependencies=[],
            private_dependencies=[],
            third_party=True
        )
        registry.register_target(target)
        if verbose:
            print(f"  Registered {len(headers)} headers from {include_dir} as '{target_name}'")

    return len(headers)


# =============================================================================
# vcpkg Package Scanning
# =============================================================================

# Common platform suffixes for vcpkg package directories
VCPKG_PLATFORM_SUFFIXES = [
    '_x64-windows', '_x86-windows', '_arm64-windows',
    '_x64-linux', '_x64-osx', '_arm64-osx'
]


def extract_package_name(package_dir_name: str) -> str:
    """
    Extract the package name from a vcpkg package directory name.

    Removes platform-specific suffixes like '_x64-windows'.

    Args:
        package_dir_name: Directory name (e.g., 'spdlog_x64-windows')

    Returns:
        Package name without suffix (e.g., 'spdlog')
    """
    for suffix in VCPKG_PLATFORM_SUFFIXES:
        if package_dir_name.endswith(suffix):
            return package_dir_name[:-len(suffix)]
    return package_dir_name


def scan_vcpkg_packages(
    vcpkg_packages_dir: Path,
    registry: TargetRegistryProtocol,
    verbose: bool = True
) -> int:
    """
    Scan vcpkg packages directory for installed libraries.

    This scans the 'packages' directory that vcpkg uses during building,
    where each package has its own subdirectory with an 'include' folder.

    Args:
        vcpkg_packages_dir: Path to vcpkg packages directory (e.g. build/_deps/vcpkg-src/packages)
        registry: Target registry to add to
        verbose: Whether to print status messages

    Returns:
        Number of packages scanned
    """
    if not vcpkg_packages_dir.exists():
        if verbose:
            print(f"Warning: vcpkg packages directory does not exist: {vcpkg_packages_dir}")
        return 0

    packages_scanned = 0
    for package_dir in vcpkg_packages_dir.iterdir():
        if not package_dir.is_dir():
            continue

        include_dir = package_dir / "include"
        if not include_dir.exists():
            continue

        package_name = extract_package_name(package_dir.name)
        target_name = f"{package_name}::{package_name}"

        if scan_include_directory(include_dir, target_name, registry, verbose=verbose) > 0:
            packages_scanned += 1

    return packages_scanned


# =============================================================================
# vcpkg Installed Directory Scanning
# =============================================================================

# Header file extensions to recognize
HEADER_EXTENSIONS = {'.h', '.hpp', '.hxx', '.hh', '.inc', '.inl'}


def parse_cmake_targets_from_file(cmake_file: Path) -> List[str]:
    """
    Parse all CMake target names from a CMake config file.

    Looks for patterns:
        foreach(_cmake_expected_target IN ITEMS Namespace::Target)
        add_library(Namespace::Target STATIC|SHARED|INTERFACE IMPORTED)
        _sdl_create_target_alias_compat(Namespace::Alias Namespace::Target)

    Args:
        cmake_file: Path to a CMake file to parse

    Returns:
        List of target names found
    """
    targets = []
    try:
        content = cmake_file.read_text(encoding='utf-8', errors='ignore')

        for match in re.finditer(
            r'foreach\s*\(\s*_cmake_expected_target\s+IN\s+ITEMS\s+([A-Za-z0-9_:-]+)',
            content
        ):
            targets.append(match.group(1))

        # SDL-style alias pattern: _sdl_create_target_alias_compat(Alias RealTarget)
        for match in re.finditer(
            r'_sdl_create_target_alias_compat\s*\(\s*([A-Za-z0-9_:]+)\s+[A-Za-z0-9_:-]+\s*\)',
            content
        ):
            targets.append(match.group(1))

        for match in re.finditer(
            r'add_library\s*\(\s*([A-Za-z0-9_:-]+)\s+(?:STATIC|SHARED|INTERFACE)\s+IMPORTED',
            content
        ):
            targets.append(match.group(1))

    except (IOError, OSError):
        pass

    return targets


def _select_best_target(targets: List[str], package_name: str) -> str:
    """
    Select the best CMake target from a list of candidates.

    Prefers:
    1. Alias targets (e.g. SDL3::SDL3 over SDL3::SDL3-shared)
    2. Non-header-only targets (filters out ::Headers)
    3. Targets matching Namespace::Namespace pattern
    """
    if not targets:
        return f"{package_name}::{package_name}"

    non_header = [t for t in targets if '::Headers' not in t]
    if not non_header:
        non_header = targets

    clean = [t for t in non_header if not t.endswith('-shared') and not t.endswith('-static')]
    if clean:
        return clean[0]

    return non_header[0]


def get_cmake_target_name(
    package_name: str,
    vcpkg_installed_dir: Path
) -> str:
    """
    Determine the CMake target name for a vcpkg package.

    Searches the share/<package>/ directory (and common case variations)
    for CMake config files and parses them to find the actual target name.
    """
    share_base = vcpkg_installed_dir / "share"
    candidate_dirs = [share_base / package_name]

    if '-' in package_name:
        underscore_name = package_name.replace('-', '_')
        candidate_dirs.append(share_base / underscore_name)

    # Check unofficial- prefix (some vcpkg packages use this)
    candidate_dirs.append(share_base / f"unofficial-{package_name}")

    # Also try case-insensitive matches (e.g. sdl3-image -> SDL3_image)
    if share_base.exists():
        package_lower = package_name.lower().replace('-', '_')
        unofficial_lower = f"unofficial_{package_lower}"
        for d in share_base.iterdir():
            if not d.is_dir():
                continue
            dir_lower = d.name.lower().replace('-', '_')
            if dir_lower in (package_lower, unofficial_lower):
                if d not in candidate_dirs:
                    candidate_dirs.append(d)

    all_targets = []
    for share_dir in candidate_dirs:
        if share_dir.exists():
            for cmake_file in share_dir.glob("*.cmake"):
                all_targets.extend(parse_cmake_targets_from_file(cmake_file))

    seen = set()
    unique_targets = []
    for t in all_targets:
        if t not in seen:
            seen.add(t)
            unique_targets.append(t)

    return _select_best_target(unique_targets, package_name)


def extract_package_name_from_list_file(filename: str, triplet: str) -> str:
    """
    Extract package name from a vcpkg .list filename.

    Args:
        filename: Stem of the .list file (e.g., 'spdlog_1.15.0_x64-windows')
        triplet: The triplet suffix (e.g., 'x64-windows')

    Returns:
        Package name (e.g., 'spdlog')
    """
    # Remove triplet suffix: "spdlog_1.15.0_x64-windows" → "spdlog_1.15.0"
    parts = filename.rsplit(f"_{triplet}", 1)[0]
    # Find the package name (everything before the version)
    # Version is typically the last underscore-separated component with dots
    return parts.rsplit("_", 1)[0] if "_" in parts else parts


def parse_vcpkg_list_file(
    list_file: Path,
    include_prefix: str,
    extensions: Set[str]
) -> List[str]:
    """
    Parse a vcpkg .list file to extract header paths.

    Args:
        list_file: Path to the .list file
        include_prefix: Prefix to match (e.g., 'x64-windows/include/')
        extensions: Set of file extensions to include

    Returns:
        List of header paths relative to the include directory
    """
    headers = []
    try:
        with open(list_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line.startswith(include_prefix) and any(line.endswith(ext) for ext in extensions):
                    # Extract relative path from include directory
                    header_path = line[len(include_prefix):]
                    headers.append(header_path)
    except (IOError, OSError):
        pass
    return headers


def scan_vcpkg_installed(
    vcpkg_installed_dir: Path,
    registry: TargetRegistryProtocol,
    verbose: bool = True
) -> tuple[int, int]:
    """
    Scan a vcpkg_installed directory using the .list metadata files.

    This reads vcpkg's own metadata to determine which headers belong to which
    package, then maps package names to CMake target names.

    Args:
        vcpkg_installed_dir: Path to vcpkg_installed/<triplet> directory
        registry: Target registry to add to
        verbose: Whether to print status messages

    Returns:
        Tuple of (total_headers, total_packages)
    """
    # Find the vcpkg info directory (sibling to triplet directory)
    vcpkg_info_dir = vcpkg_installed_dir.parent / "vcpkg" / "info"
    if not vcpkg_info_dir.exists():
        if verbose:
            print(f"Warning: vcpkg info directory not found at {vcpkg_info_dir}")
            print(f"  Falling back to directory-based scanning")
        return scan_vcpkg_installed_fallback(vcpkg_installed_dir, registry, verbose)

    triplet = vcpkg_installed_dir.name  # e.g., "x64-windows"
    include_prefix = f"{triplet}/include/"

    # Parse each .list file to find headers for each package
    total_headers = 0
    total_targets = 0

    for list_file in vcpkg_info_dir.glob(f"*_{triplet}.list"):
        package_name = extract_package_name_from_list_file(list_file.stem, triplet)

        # Read the list file and extract headers
        headers = parse_vcpkg_list_file(list_file, include_prefix, HEADER_EXTENSIONS)

        if not headers:
            continue

        # Get CMake target name (auto-detected from CMake config files)
        target_name = get_cmake_target_name(package_name, vcpkg_installed_dir)

        # Register the target
        target = CppLibrary(
            cmake_lists_path=None,
            target=target_name,
            sources=[],
            headers=headers,
            public_dependencies=[],
            private_dependencies=[],
            third_party=True
        )
        registry.register_target(target)
        total_headers += len(headers)
        total_targets += 1

    if verbose:
        print(f"  Registered {total_headers} headers from {total_targets} vcpkg packages")

    return total_headers, total_targets


def scan_vcpkg_installed_fallback(
    vcpkg_installed_dir: Path,
    registry: TargetRegistryProtocol,
    verbose: bool = True
) -> tuple[int, int]:
    """
    Fallback scanner when vcpkg metadata is not available.

    Groups headers by top-level directory in the include folder.

    Args:
        vcpkg_installed_dir: Path to vcpkg_installed/<triplet> directory
        registry: Target registry to add to
        verbose: Whether to print status messages

    Returns:
        Tuple of (total_headers, total_packages)
    """
    include_dir = vcpkg_installed_dir / "include"
    if not include_dir.exists():
        if verbose:
            print(f"Warning: Include directory does not exist: {include_dir}")
        return 0, 0

    # Group headers by top-level directory
    target_headers: Dict[str, List[str]] = {}

    for root, _, files in os.walk(include_dir):
        for file in files:
            if not any(file.endswith(ext) for ext in HEADER_EXTENSIONS):
                continue

            full_path = Path(root) / file
            relative = str(full_path.relative_to(include_dir)).replace('\\', '/')

            # Use first directory component as package name, or filename for root-level headers
            parts = relative.split('/')
            if len(parts) > 1:
                package_name = parts[0].lower()
            else:
                package_name = file.rsplit('.', 1)[0].lower()

            if package_name not in target_headers:
                target_headers[package_name] = []
            target_headers[package_name].append(relative)

    # Register all targets
    total_headers = 0
    for package_name, headers in target_headers.items():
        target_name = f"{package_name}::{package_name}"
        target = CppLibrary(
            cmake_lists_path=None,
            target=target_name,
            sources=[],
            headers=headers,
            public_dependencies=[],
            private_dependencies=[],
            third_party=True
        )
        registry.register_target(target)
        total_headers += len(headers)

    if verbose:
        print(f"  Registered {total_headers} headers as {len(target_headers)} third-party targets (fallback mode)")

    return total_headers, len(target_headers)

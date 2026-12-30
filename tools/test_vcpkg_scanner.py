#!/usr/bin/env python3
"""
Unit tests for vcpkg_scanner.py
"""

import os
import tempfile
import unittest
from pathlib import Path
from typing import List
from unittest.mock import MagicMock

from cmake_parser import CppLibrary
from vcpkg_scanner import (
    VCPKG_PLATFORM_SUFFIXES,
    _select_best_target,
    extract_package_name,
    extract_package_name_from_list_file,
    find_cmake_targets,
    parse_cmake_targets_from_file,
    parse_vcpkg_list_file,
    scan_include_directory,
    scan_vcpkg_installed,
    scan_vcpkg_installed_fallback,
    scan_vcpkg_packages,
    target_for_header,
)


class MockRegistry:
    """Mock registry for testing."""

    def __init__(self):
        self.targets: List[CppLibrary] = []

    def register_target(self, target: CppLibrary) -> None:
        self.targets.append(target)


class TestExtractPackageName(unittest.TestCase):
    """Tests for extract_package_name function."""

    def test_windows_x64_suffix(self):
        """Should remove _x64-windows suffix."""
        self.assertEqual(extract_package_name("spdlog_x64-windows"), "spdlog")

    def test_windows_x86_suffix(self):
        """Should remove _x86-windows suffix."""
        self.assertEqual(extract_package_name("boost_x86-windows"), "boost")

    def test_windows_arm64_suffix(self):
        """Should remove _arm64-windows suffix."""
        self.assertEqual(extract_package_name("fmt_arm64-windows"), "fmt")

    def test_linux_suffix(self):
        """Should remove _x64-linux suffix."""
        self.assertEqual(extract_package_name("zlib_x64-linux"), "zlib")

    def test_osx_x64_suffix(self):
        """Should remove _x64-osx suffix."""
        self.assertEqual(extract_package_name("openssl_x64-osx"), "openssl")

    def test_osx_arm64_suffix(self):
        """Should remove _arm64-osx suffix."""
        self.assertEqual(extract_package_name("curl_arm64-osx"), "curl")

    def test_no_suffix(self):
        """Should return name unchanged if no known suffix."""
        self.assertEqual(extract_package_name("mypackage"), "mypackage")

    def test_unknown_suffix(self):
        """Should return name unchanged for unknown suffixes."""
        self.assertEqual(extract_package_name("pkg_arm-linux"), "pkg_arm-linux")


class TestExtractPackageNameFromListFile(unittest.TestCase):
    """Tests for extract_package_name_from_list_file function."""

    def test_simple_package(self):
        """Should extract package name from simple filename."""
        result = extract_package_name_from_list_file("spdlog_1.15.0_x64-windows", "x64-windows")
        self.assertEqual(result, "spdlog")

    def test_package_with_multiple_underscores(self):
        """Should handle package names with underscores."""
        result = extract_package_name_from_list_file("boost_filesystem_1.82.0_x64-windows", "x64-windows")
        self.assertEqual(result, "boost_filesystem")

    def test_no_version(self):
        """Should handle filenames without version."""
        result = extract_package_name_from_list_file("simple_x64-windows", "x64-windows")
        self.assertEqual(result, "simple")

    def test_different_triplet(self):
        """Should work with different triplets."""
        result = extract_package_name_from_list_file("fmt_9.1.0_x64-linux", "x64-linux")
        self.assertEqual(result, "fmt")


class TestParseCmakeTargetsFromFile(unittest.TestCase):
    """Tests for parse_cmake_targets_from_file function."""

    def test_foreach_pattern(self):
        """Should find target from foreach pattern."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
cmake_minimum_required(VERSION 3.0)
foreach(_cmake_expected_target IN ITEMS spdlog::spdlog)
    list(APPEND _cmake_targets "${_cmake_expected_target}")
endforeach()
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("spdlog::spdlog", result)

    def test_foreach_pattern_with_spaces(self):
        """Should handle various whitespace in foreach pattern."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
foreach( _cmake_expected_target  IN  ITEMS  EnTT::EnTT)
    message(STATUS "Target: ${_cmake_expected_target}")
endforeach()
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("EnTT::EnTT", result)

    def test_names_with_signs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('foreach(_cmake_expected_target IN ITEMS reproc++ Lua::lua5.4)\n'
                                  'add_library(gRPC::grpc++ STATIC IMPORTED)\n'
                                  'add_executable(gRPC::c++_plugin IMPORTED)\n'
                                  'add_library(gRPC::c++_plugin STATIC IMPORTED)\n')
            self.assertEqual(parse_cmake_targets_from_file(cmake_file), ["reproc++", "gRPC::grpc++"])

    def test_add_library_fallback(self):
        """Should fall back to add_library IMPORTED pattern."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "targets.cmake"
            cmake_file.write_text('''
add_library(MyLib::mylib STATIC IMPORTED)
set_target_properties(MyLib::mylib PROPERTIES
    IMPORTED_LOCATION "${_IMPORT_PREFIX}/lib/mylib.lib"
)
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("MyLib::mylib", result)

    def test_interface_library(self):
        """Should find INTERFACE IMPORTED libraries."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
add_library(header_only::lib INTERFACE IMPORTED)
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("header_only::lib", result)

    def test_shared_library(self):
        """Should find SHARED IMPORTED libraries."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
add_library(dynamic::lib SHARED IMPORTED)
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("dynamic::lib", result)

    def test_no_target_found(self):
        """Should return empty list if no target pattern found."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
cmake_minimum_required(VERSION 3.0)
project(myproject)
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertEqual(result, [])

    def test_nonexistent_file(self):
        """Should return empty list for nonexistent file."""
        result = parse_cmake_targets_from_file(Path("/nonexistent/file.cmake"))
        self.assertEqual(result, [])

    def test_sdl_alias_pattern(self):
        """Should find SDL-style alias targets."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cmake_file = Path(tmpdir) / "config.cmake"
            cmake_file.write_text('''
function(_sdl_create_target_alias_compat NEW_TARGET TARGET)
    add_library(${NEW_TARGET} ALIAS ${TARGET})
endfunction()
_sdl_create_target_alias_compat(SDL3::SDL3 SDL3::SDL3-shared)
''')
            result = parse_cmake_targets_from_file(cmake_file)
            self.assertIn("SDL3::SDL3", result)


class TestSelectBestTarget(unittest.TestCase):
    """Tests for _select_best_target function."""

    def test_prefers_alias_over_shared(self):
        targets = ["SDL3::Headers", "SDL3::SDL3-shared", "SDL3::SDL3"]
        result = _select_best_target(targets, "sdl3")
        self.assertEqual(result, "SDL3::SDL3")

    def test_filters_headers(self):
        targets = ["SDL3::Headers", "SDL3::SDL3-shared"]
        result = _select_best_target(targets, "sdl3")
        self.assertEqual(result, "SDL3::SDL3-shared")

    def test_empty_list(self):
        result = _select_best_target([], "mylib")
        self.assertEqual(result, "mylib::mylib")

    def test_single_target(self):
        result = _select_best_target(["spdlog::spdlog"], "spdlog")
        self.assertEqual(result, "spdlog::spdlog")


class TestTargetForHeader(unittest.TestCase):
    """Tests for target_for_header function."""

    def test_the_names_of_header_folder_and_package_decide(self):
        rmlui = ["Lua::Lua", "RmlUi::Core", "RmlUi::Debugger", "RmlUi::RmlUi"]
        absl = ["absl::strings", "absl::cord", "absl::status", "absl::base"]
        gtest = ["GTest::gtest", "GTest::gtest_main", "GTest::gmock", "GTest::gmock_main"]
        for header, package, targets, expected in (
                ("some/header.h", "single", ["Single::other"], "Single::other"),
                ("SDL3/SDL.h", "sdl3", ["SDL3::Headers", "SDL3::SDL3-shared", "SDL3::SDL3"], "SDL3::SDL3"),
                ("RmlUi/Core.h", "rmlui", rmlui, "RmlUi::Core"),
                ("RmlUi/Core/Element.h", "rmlui", rmlui, "RmlUi::Core"),
                ("RmlUi/Config/Config.h", "rmlui", rmlui, "RmlUi::RmlUi"),
                ("gtest/gtest.h", "gtest", gtest, "GTest::gtest"),
                ("gmock/gmock-matchers.h", "gtest", gtest, "GTest::gmock"),
                ("vorbis/vorbisfile.h", "libvorbis", ["Vorbis::vorbis", "Vorbis::vorbisfile"],
                 "Vorbis::vorbisfile"),
                ("absl/strings/str_cat.h", "abseil", absl, "absl::strings"),
                ("absl/strings/cord.h", "abseil", absl, "absl::cord"),
                ("absl/random/random.h", "abseil", absl, None),
                ("google/protobuf/message.h", "protobuf", ["protobuf::protoc", "protobuf::libprotobuf"],
                 "protobuf::libprotobuf"),
                ("fmt/format.h", "fmt", ["fmt::fmt", "fmt::fmt-header-only"], "fmt::fmt"),
                ("lua.hpp", "lua", ["First::lua", "Second::lua"], None),
                ("ft2build.h", "freetype", ["freetype", "Freetype::Freetype"], "Freetype::Freetype"),
                ("lz4.h", "lz4", ["lz4::lz4", "LZ4::lz4_shared", "LZ4::lz4"], "lz4::lz4"),
                ("grpcpp/server.h", "grpc", ["gRPC::grpc", "gRPC::grpc++"], "gRPC::grpc++"),
                ("grpc/grpc.h", "grpc", ["gRPC::grpc++", "gRPC::grpc"], "gRPC::grpc"),
                ("zlib.h", "zlib", [], None)):
            with self.subTest(header=header):
                self.assertEqual(target_for_header(header, targets, package), expected)

    def test_the_most_likely_target_of_a_package(self):
        self.assertEqual(_select_best_target(["absl::strings", "absl::status"], "abseil"), "absl::strings")
        self.assertEqual(_select_best_target(["protobuf::protoc", "protobuf::libprotobuf"], "protobuf"),
                         "protobuf::libprotobuf")


class TestParseVcpkgListFile(unittest.TestCase):
    """Tests for parse_vcpkg_list_file function."""

    def test_parse_headers(self):
        """Should extract header paths from list file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            list_file = Path(tmpdir) / "package.list"
            list_file.write_text('''x64-windows/
x64-windows/include/
x64-windows/include/spdlog/
x64-windows/include/spdlog/spdlog.h
x64-windows/include/spdlog/logger.h
x64-windows/include/spdlog/common.hpp
x64-windows/lib/
x64-windows/lib/spdlog.lib
''')
            result = parse_vcpkg_list_file(
                list_file,
                "x64-windows/include/"
            )
            self.assertEqual(sorted(result), [
                "spdlog/common.hpp",
                "spdlog/logger.h",
                "spdlog/spdlog.h",
            ])

    def test_different_triplet(self):
        """Should work with different triplet prefix."""
        with tempfile.TemporaryDirectory() as tmpdir:
            list_file = Path(tmpdir) / "package.list"
            list_file.write_text('''x64-linux/include/mylib/header.hpp
x64-linux/lib/libmylib.a
''')
            result = parse_vcpkg_list_file(
                list_file,
                "x64-linux/include/"
            )
            self.assertEqual(result, ["mylib/header.hpp"])

    def test_any_file_can_be_a_header(self):
        """Should have every file, but no folder, unless some extensions are given."""
        with tempfile.TemporaryDirectory() as tmpdir:
            list_file = Path(tmpdir) / "package.list"
            list_file.write_text('''x64-windows/include/Eigen/
x64-windows/include/Eigen/Dense
x64-windows/include/lib/impl.ipp
x64-windows/include/lib/v1.2/
x64-windows/include/lib/v1.2/Core
''')
            self.assertEqual(parse_vcpkg_list_file(list_file, "x64-windows/include/"),
                             ["Eigen/Dense", "lib/impl.ipp", "lib/v1.2/Core"])
            self.assertEqual(parse_vcpkg_list_file(list_file, "x64-windows/include/", {'.ipp'}),
                             ["lib/impl.ipp"])

    def test_empty_file(self):
        """Should return empty list for empty file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            list_file = Path(tmpdir) / "empty.list"
            list_file.write_text('')
            result = parse_vcpkg_list_file(
                list_file,
                "x64-windows/include/"
            )
            self.assertEqual(result, [])

    def test_nonexistent_file(self):
        """Should return empty list for nonexistent file."""
        result = parse_vcpkg_list_file(
            Path("/nonexistent/file.list"),
            "x64-windows/include/"
        )
        self.assertEqual(result, [])


class TestFindCmakeTargets(unittest.TestCase):
    """Tests for find_cmake_targets function."""

    def find(self, files):
        """The targets that these files below share tell of the package mypackage."""
        with tempfile.TemporaryDirectory() as tmpdir:
            for name, text in files.items():
                path = Path(tmpdir) / "share" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            return find_cmake_targets("mypackage", Path(tmpdir))

    def test_finds_targets_in_cmake_files(self):
        """Should find the names in the CMake files of the package only."""
        self.assertEqual(self.find({
            "mypackage/mypackageConfig.cmake": 'foreach(_cmake_expected_target IN ITEMS MyPackage::Core)',
            "MyPackage/other.cmake": 'add_library(MyPackage::Extra STATIC IMPORTED)',
            "other/otherConfig.cmake": 'add_library(Other::Other STATIC IMPORTED)',
        }), ["MyPackage::Core", "MyPackage::Extra"])

    def test_leaves_out_programs(self):
        """Should not take a program for a library."""
        self.assertEqual(self.find({
            "mypackage/tools.cmake": 'foreach(_cmake_expected_target IN ITEMS MyPackage::tool)\n'
                                     'add_executable(MyPackage::tool IMPORTED)\n'
                                     'add_library(MyPackage::Core STATIC IMPORTED)\n'}), ["MyPackage::Core"])

    def test_without_any_target(self):
        """Should return nothing if no file names a target."""
        self.assertEqual(self.find({}), [])
        self.assertEqual(self.find({"mypackage/mypackageConfig.cmake": 'cmake_minimum_required(VERSION 3.0)'}), [])


class TestScanIncludeDirectory(unittest.TestCase):
    """Tests for scan_include_directory function."""

    def test_scans_headers(self):
        """Should scan and register headers from directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            include_dir = Path(tmpdir)

            # Create some header files
            (include_dir / "lib").mkdir()
            (include_dir / "header.h").touch()
            (include_dir / "lib" / "subheader.hpp").touch()
            (include_dir / "lib" / "Dense").touch()

            registry = MockRegistry()
            count = scan_include_directory(include_dir, "test::lib", registry, verbose=False)

            self.assertEqual(count, 3)
            self.assertEqual(len(registry.targets), 1)
            target = registry.targets[0]
            self.assertEqual(target.target, "test::lib")
            self.assertTrue(target.third_party)
            self.assertEqual(sorted(target.headers), ["header.h", "lib/Dense", "lib/subheader.hpp"])

    def test_custom_extensions(self):
        """Should use custom extensions when provided."""
        with tempfile.TemporaryDirectory() as tmpdir:
            include_dir = Path(tmpdir)

            (include_dir / "file.h").touch()
            (include_dir / "file.custom").touch()

            registry = MockRegistry()
            count = scan_include_directory(
                include_dir, "test::lib", registry,
                extensions={'.custom'},
                verbose=False
            )

            self.assertEqual(count, 1)
            self.assertEqual(registry.targets[0].headers, ["file.custom"])

    def test_nonexistent_directory(self):
        """Should return 0 for nonexistent directory."""
        registry = MockRegistry()
        count = scan_include_directory(
            Path("/nonexistent/dir"), "test::lib", registry, verbose=False
        )

        self.assertEqual(count, 0)
        self.assertEqual(len(registry.targets), 0)

    def test_empty_directory(self):
        """Should return 0 for empty directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            registry = MockRegistry()
            count = scan_include_directory(
                Path(tmpdir), "test::lib", registry, verbose=False
            )

            self.assertEqual(count, 0)
            self.assertEqual(len(registry.targets), 0)


class TestScanVcpkgPackages(unittest.TestCase):
    """Tests for scan_vcpkg_packages function."""

    def test_scans_packages(self):
        """Should scan vcpkg packages directory structure."""
        with tempfile.TemporaryDirectory() as tmpdir:
            packages_dir = Path(tmpdir)

            # Create package structure
            pkg1_dir = packages_dir / "spdlog_x64-windows"
            pkg1_include = pkg1_dir / "include"
            pkg1_include.mkdir(parents=True)
            (pkg1_include / "spdlog.h").touch()

            pkg2_dir = packages_dir / "fmt_x64-windows"
            pkg2_include = pkg2_dir / "include" / "fmt"
            pkg2_include.mkdir(parents=True)
            (pkg2_include / "format.h").touch()

            registry = MockRegistry()
            count = scan_vcpkg_packages(packages_dir, registry, verbose=False)

            self.assertEqual(count, 2)
            target_names = {t.target for t in registry.targets}
            self.assertIn("spdlog::spdlog", target_names)
            self.assertIn("fmt::fmt", target_names)

    def test_skips_packages_without_include(self):
        """Should skip packages without include directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            packages_dir = Path(tmpdir)

            # Package without include
            pkg_dir = packages_dir / "noinclude_x64-windows"
            pkg_dir.mkdir()
            (pkg_dir / "lib").mkdir()

            registry = MockRegistry()
            count = scan_vcpkg_packages(packages_dir, registry, verbose=False)

            self.assertEqual(count, 0)
            self.assertEqual(len(registry.targets), 0)

    def test_nonexistent_directory(self):
        """Should handle nonexistent packages directory."""
        registry = MockRegistry()
        count = scan_vcpkg_packages(Path("/nonexistent"), registry, verbose=False)

        self.assertEqual(count, 0)


class TestScanVcpkgInstalled(unittest.TestCase):
    """Tests for scan_vcpkg_installed function."""

    def test_scans_with_metadata(self):
        """Should scan using vcpkg metadata files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)

            # Create vcpkg_installed structure
            triplet_dir = base / "x64-windows"
            triplet_dir.mkdir()

            info_dir = base / "vcpkg" / "info"
            info_dir.mkdir(parents=True)

            # Create a .list file
            list_file = info_dir / "spdlog_1.15.0_x64-windows.list"
            list_file.write_text('''x64-windows/include/spdlog/spdlog.h
x64-windows/include/spdlog/logger.h
x64-windows/lib/spdlog.lib
''')

            # Create share dir with cmake config (for target name detection)
            share_dir = triplet_dir / "share" / "spdlog"
            share_dir.mkdir(parents=True)
            (share_dir / "spdlogConfig.cmake").write_text('''
foreach(_cmake_expected_target IN ITEMS spdlog::spdlog)
endforeach()
''')

            registry = MockRegistry()
            headers, packages = scan_vcpkg_installed(triplet_dir, registry, verbose=False)

            self.assertEqual(packages, 1)
            self.assertEqual(headers, 2)
            self.assertEqual(registry.targets[0].target, "spdlog::spdlog")
            self.assertEqual(sorted(registry.targets[0].headers), [
                "spdlog/logger.h",
                "spdlog/spdlog.h"
            ])

    def test_falls_back_without_metadata(self):
        """Should use fallback when vcpkg info not found."""
        with tempfile.TemporaryDirectory() as tmpdir:
            triplet_dir = Path(tmpdir) / "x64-windows"
            include_dir = triplet_dir / "include"
            (include_dir / "mylib").mkdir(parents=True)
            (include_dir / "mylib" / "header.h").touch()

            registry = MockRegistry()
            headers, packages = scan_vcpkg_installed(triplet_dir, registry, verbose=False)

            self.assertGreater(headers, 0)
            self.assertGreater(packages, 0)


class TestScanVcpkgInstalledFallback(unittest.TestCase):
    """Tests for scan_vcpkg_installed_fallback function."""

    def test_groups_by_directory(self):
        """Should group headers by top-level directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            triplet_dir = Path(tmpdir)
            include_dir = triplet_dir / "include"
            include_dir.mkdir()

            # Create headers in subdirectories
            (include_dir / "libA").mkdir()
            (include_dir / "libA" / "header1.h").touch()
            (include_dir / "libA" / "header2.h").touch()

            (include_dir / "libB").mkdir()
            (include_dir / "libB" / "api.hpp").touch()

            registry = MockRegistry()
            headers, packages = scan_vcpkg_installed_fallback(triplet_dir, registry, verbose=False)

            self.assertEqual(headers, 3)
            self.assertEqual(packages, 2)

            target_names = {t.target for t in registry.targets}
            self.assertIn("liba::liba", target_names)  # lowercase
            self.assertIn("libb::libb", target_names)

    def test_root_level_headers(self):
        """Should handle root-level headers by using filename."""
        with tempfile.TemporaryDirectory() as tmpdir:
            triplet_dir = Path(tmpdir)
            include_dir = triplet_dir / "include"
            include_dir.mkdir()

            (include_dir / "standalone.h").touch()

            registry = MockRegistry()
            headers, packages = scan_vcpkg_installed_fallback(triplet_dir, registry, verbose=False)

            self.assertEqual(headers, 1)
            self.assertEqual(packages, 1)
            self.assertEqual(registry.targets[0].target, "standalone::standalone")

    def test_nonexistent_include(self):
        """Should handle missing include directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            registry = MockRegistry()
            headers, packages = scan_vcpkg_installed_fallback(Path(tmpdir), registry, verbose=False)

            self.assertEqual(headers, 0)
            self.assertEqual(packages, 0)


class TestConstants(unittest.TestCase):
    """Tests for module constants."""

    def test_platform_suffixes(self):
        """Should have common platform suffixes."""
        self.assertIn('_x64-windows', VCPKG_PLATFORM_SUFFIXES)
        self.assertIn('_x64-linux', VCPKG_PLATFORM_SUFFIXES)
        self.assertIn('_x64-osx', VCPKG_PLATFORM_SUFFIXES)
        self.assertIn('_arm64-osx', VCPKG_PLATFORM_SUFFIXES)


if __name__ == '__main__':
    unittest.main()

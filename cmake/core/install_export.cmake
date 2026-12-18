# Install/export support for cpp_target-created targets.
#
# By default a cpp_library target is a build-tree-only artifact: its public include
# directories are plain source paths (implicitly BUILD_INTERFACE) and no install/export
# rules are generated, so a downstream project cannot consume it via find_package. Passing
# INSTALL (and optionally EXPORT <set>) to cpp_library/cpp_binary opts the target into a
# standard, relocatable install:
#
#   * public include directories are wrapped in $<BUILD_INTERFACE:...> and given a matching
#     $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}> so the target is export-safe,
#   * install(TARGETS ... EXPORT <set>) installs the built artifact into the export set,
#   * the public headers are installed under ${CMAKE_INSTALL_INCLUDEDIR}, and
#   * a relocatable <Project>Config.cmake + <Project>ConfigVersion.cmake + the exported
#     targets files are collected in one project config, so that downstream
#     find_package(<Project> CONFIG REQUIRED) yields the namespaced target (e.g.
#     MyProject::MyLib) with the same name it has in the build tree.
#
# Everything here expands to ordinary CMake install()/export() commands; a consumer can
# still apply any install() of their own afterward.

include_guard(GLOBAL)

# Wrap a rule's public include directories so the target can be exported.
#
# A plain source/build path in a target's INTERFACE_INCLUDE_DIRECTORIES makes
# install(EXPORT ...) a hard error, because such a path is meaningless once the package is
# relocated. Each plain public include directory is therefore rewrapped as
# $<BUILD_INTERFACE:<abs>> (for in-tree consumers) and a single
# $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}> entry is appended (for installed
# consumers). Entries that already contain a generator expression are passed through
# untouched, so a caller can hand-craft BUILD/INSTALL_INTERFACE entries when needed.
#
# OUT_ENTRIES receives the wrapped include list to hand to target_include_directories.
# OUT_DIRS receives the absolute directories whose contents are public headers (the
# install(DIRECTORY ...) sources). HEADER_DIR is the rule's default header directory and is
# always treated as public. The raw public include directories are passed as ARGN.
function(_targets_wrap_public_includes OUT_ENTRIES OUT_DIRS HEADER_DIR)
  include(GNUInstallDirs)
  set(entries "")
  set(dirs "")
  foreach(inc IN LISTS ARGN)
    if(inc MATCHES "\\$<")
      list(APPEND entries "${inc}")
    else()
      if(IS_ABSOLUTE "${inc}")
        set(abs "${inc}")
      else()
        set(abs "${CMAKE_CURRENT_SOURCE_DIR}/${inc}")
      endif()
      list(APPEND entries "$<BUILD_INTERFACE:${abs}>")
      list(APPEND dirs "${abs}")
    endif()
  endforeach()
  list(APPEND entries "$<BUILD_INTERFACE:${HEADER_DIR}>")
  list(APPEND dirs "${HEADER_DIR}")
  list(APPEND entries "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>")
  set(${OUT_ENTRIES} "${entries}" PARENT_SCOPE)
  set(${OUT_DIRS} "${dirs}" PARENT_SCOPE)
endfunction()

# One config per project. Re-render it as sibling directories register sets.
function(_targets_finalize_export_set EXPORT_SET NAMESPACE item)
  include(GNUInstallDirs)
  include(CMakePackageConfigHelpers)
  set(pkg "${PROJECT_NAME}")
  set(key "_targets_exports_${PROJECT_BINARY_DIR}_${pkg}")
  set(config_dest "${CMAKE_INSTALL_LIBDIR}/cmake/${pkg}")
  get_property(sets GLOBAL PROPERTY "${key}")
  if(NOT EXPORT_SET IN_LIST sets)
    install(EXPORT ${EXPORT_SET} NAMESPACE "${pkg}::" DESTINATION "${config_dest}")
    set_property(GLOBAL APPEND PROPERTY "${key}" "${EXPORT_SET}")
    set_property(GLOBAL PROPERTY "${key}_${EXPORT_SET}" "${NAMESPACE}")
    list(APPEND sets "${EXPORT_SET}")
  endif()

  get_property(name TARGET "${item}" PROPERTY EXPORT_NAME)
  if(NOT name)
    set(name "${item}")
  endif()
  string(LENGTH "${pkg}" offset)
  string(SUBSTRING "${NAMESPACE}" ${offset} -1 suffix)
  if(suffix)
    string(SUBSTRING "${suffix}" 2 -1 path)
    set_property(TARGET "${item}" PROPERTY EXPORT_NAME "${path}::${name}")
  endif()
  # Preserve the original first-directory spelling for existing downstream code.
  get_property(first GLOBAL PROPERTY "${key}_${EXPORT_SET}")
  if(NOT first STREQUAL NAMESPACE)
    get_target_property(kind "${item}" TYPE)
    set(command add_library)
    if(kind STREQUAL "EXECUTABLE")
      set(command add_executable)
    endif()
    set_property(GLOBAL APPEND_STRING PROPERTY "${key}_aliases"
      "if(NOT TARGET ${first}::${name})\n  ${command}(${first}::${name} ALIAS ${NAMESPACE}::${name})\nendif()\n")
  endif()
  set(content "@PACKAGE_INIT@\n")
  foreach(group IN LISTS sets)
    string(APPEND content "include(\"\${CMAKE_CURRENT_LIST_DIR}/${group}.cmake\")\n")
  endforeach()
  get_property(aliases GLOBAL PROPERTY "${key}_aliases")
  set(config_in "${PROJECT_BINARY_DIR}/${pkg}Config.cmake.in")
  file(WRITE "${config_in}" "${content}${aliases}check_required_components(${pkg})\n")
  configure_package_config_file("${config_in}" "${PROJECT_BINARY_DIR}/${pkg}Config.cmake"
    INSTALL_DESTINATION "${config_dest}")
  get_property(installed GLOBAL PROPERTY "${key}_installed")
  if(installed)
    return()
  endif()
  set_property(GLOBAL PROPERTY "${key}_installed" TRUE)
  if(PROJECT_VERSION)
    write_basic_package_version_file(
      "${PROJECT_BINARY_DIR}/${pkg}ConfigVersion.cmake"
      VERSION "${PROJECT_VERSION}"
      COMPATIBILITY SameMajorVersion)
    install(FILES
      "${PROJECT_BINARY_DIR}/${pkg}Config.cmake"
      "${PROJECT_BINARY_DIR}/${pkg}ConfigVersion.cmake"
      DESTINATION "${config_dest}")
  else()
    install(FILES
      "${PROJECT_BINARY_DIR}/${pkg}Config.cmake"
      DESTINATION "${config_dest}")
  endif()
endfunction()

# Install a cpp_target-created target and, when an export set is named, add it to that set
# and generate the package config for downstream find_package. Called by cpp_target when
# INSTALL/EXPORT is requested.
#
# TARGET      the target to install (required).
# EXPORT      export-set name; when empty the target is installed but not exported.
# NAMESPACE   the target's namespace (without ::), used as the export namespace.
# HEADER_DIRS absolute directories whose contents are installed as public headers.
function(_targets_install_target)
  set(options)
  set(one_value_args TARGET EXPORT NAMESPACE)
  set(multi_value_args HEADER_DIRS)
  cmake_parse_arguments(PARSE_ARGV 0 install
    "${options}" "${one_value_args}" "${multi_value_args}")

  include(GNUInstallDirs)

  set(export_args "")
  if(install_EXPORT)
    set(export_args EXPORT ${install_EXPORT})
  endif()

  # Install the target's artifacts into the standard GNUInstallDirs locations. Every target
  # these rules create has one: a header-only library archives the shipped placeholder
  # translation unit, so a downstream find_package resolves an import location like any
  # other.
  install(TARGETS ${install_TARGET} ${export_args}
    ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}"
    LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}"
    RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}")

  # Install the public headers: the contents of each public include directory that exists.
  # A trailing slash on the source installs the directory contents (preserving any nested
  # layout) rather than the directory itself. Directories are de-duplicated so an include
  # dir that coincides with HEADER_DIR is not installed twice.
  set(seen "")
  foreach(dir IN LISTS install_HEADER_DIRS)
    get_filename_component(dir_abs "${dir}" ABSOLUTE)
    if(NOT IS_DIRECTORY "${dir_abs}")
      continue()
    endif()
    if(dir_abs IN_LIST seen)
      continue()
    endif()
    list(APPEND seen "${dir_abs}")
    install(DIRECTORY "${dir_abs}/" DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}")
  endforeach()

  # Generate the export set's package config once, so downstream find_package works.
  if(install_EXPORT)
    _targets_finalize_export_set("${install_EXPORT}" "${install_NAMESPACE}" "${install_TARGET}")
  endif()
endfunction()

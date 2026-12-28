# Install/export support for cpp_target-created targets.
#
# By default a cpp_library target is a build-tree-only artifact: its public include
# directories refer to its build tree and no install/export
# rules are generated, so a downstream project cannot consume it via find_package. Passing
# INSTALL (and optionally EXPORT <set>) to cpp_library/cpp_binary opts the target into a
# standard, relocatable install:
#
#   * public include directories are wrapped in $<BUILD_INTERFACE:...> and given a matching
#     $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}> so the target is export-safe,
#   * install(TARGETS ... EXPORT <set>) installs the built artifact into the export set,
#   * the declared public headers are installed under ${CMAKE_INSTALL_INCLUDEDIR}, and
#   * a relocatable <Project>Config.cmake + <Project>ConfigVersion.cmake + the exported
#     targets files are collected in one project config, so that downstream
#     find_package(<Project> CONFIG REQUIRED) yields the namespaced target (e.g.
#     MyProject::MyLib) with the same name it has in the build tree.
#
# Everything here expands to ordinary CMake install()/export() commands; a consumer can
# still apply any install() of their own afterward.

include_guard(GLOBAL)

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

# Report the names that consumers include a public header by: its path below HEADER_DIR, or
# else its path below each public include directory that holds it. None when no public include
# directory holds the header.
function(_targets_include_names out item header)
  get_property(roots TARGET "${item}" PROPERTY TARGETS_HEADER_ROOT)
  cmake_path(IS_PREFIX roots "${header}" NORMALIZE inside)
  if(NOT inside)
    _targets_include_roots(roots "${item}" INTERFACE_INCLUDE_DIRECTORIES)
  endif()
  set(names "")
  foreach(root IN LISTS roots)
    cmake_path(IS_PREFIX root "${header}" NORMALIZE inside)
    if(inside)
      file(RELATIVE_PATH name "${root}" "${header}")
      list(APPEND names "${name}")
    endif()
  endforeach()
  list(REMOVE_DUPLICATES names)
  set(${out} "${names}" PARENT_SCOPE)
endfunction()

# Report the headers of a target that an installation ships.
function(_targets_installed_headers out item)
  get_property(headers TARGET "${item}" PROPERTY TARGETS_PUBLIC_HEADERS)
  get_property(export TARGET "${item}" PROPERTY TARGETS_EXPORT_HEADER)
  list(FILTER headers EXCLUDE REGEX "[.](cpp|cxx|cc|c|m|mm|cu)$")
  set(${out} ${headers} ${export} PARENT_SCOPE)
endfunction()

# Install a cpp_target-created target and, when an export set is named, add it to that set
# and generate the package config for downstream find_package. Called by cpp_target when
# INSTALL/EXPORT is requested.
#
# TARGET      the target to install (required).
# EXPORT      export-set name; when empty the target is installed but not exported.
# NAMESPACE   the target's namespace (without ::), used as the export namespace.
function(_targets_install_target)
  set(options)
  set(one_value_args TARGET EXPORT NAMESPACE)
  set(multi_value_args)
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

  # Install the declared public headers and nothing else that shares their directory.
  _targets_installed_headers(headers "${install_TARGET}")
  foreach(header IN LISTS headers)
    _targets_include_names(names "${install_TARGET}" "${header}")
    foreach(name IN LISTS names)
      get_filename_component(dir "${name}" DIRECTORY)
      install(FILES "${header}" DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}/${dir}")
    endforeach()
    if(NOT names)
      message(WARNING
        "cpp_target: '${install_TARGET}' does not install '${header}', because no PUBLIC "
        "include directory of the target holds it. Name its directory under INCLUDES PUBLIC.")
    endif()
  endforeach()

  # Generate the export set's package config once, so downstream find_package works.
  if(install_EXPORT)
    _targets_finalize_export_set("${install_EXPORT}" "${install_NAMESPACE}" "${install_TARGET}")
  endif()
endfunction()

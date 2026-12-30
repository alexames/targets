# Install what targets build. INSTALL and EXPORT of the C++ rules and targets_package() share
# this code, so that both give the same result. It consists of ordinary install() rules, and a
# project can add its own.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/package_config.cmake")

# An empty value counts as none, whatever the version of CMake.
if(POLICY CMP0174)
  cmake_policy(SET CMP0174 NEW)
endif()

# find_program() finds only what can be executed.
cmake_policy(SET CMP0109 NEW)

# The functions below read these variables of their caller:
#
#   context   opens every message and reads like "targets_package: Engine"
#   package   the package, whose files may not share a destination
#   run, dev  the components with what programs need and with what only developers need
#   symbols   the component for the debug symbols of MSVC, or empty
#   scan      a name for the set of libraries from other projects, or empty to leave those out
#   patterns  the arguments of install(DIRECTORY) that leave files out
macro(_targets_install_defaults)
  include(GNUInstallDirs)
  set(run Runtime)
  set(dev Development)
  set(symbols "")
  set(scan "")
  set(patterns "")
endmacro()

# Report whether a build makes a file of the target that the loader has to find its libraries for.
function(_targets_is_loaded out item)
  get_target_property(kind "${item}" TYPE)
  set(${out} FALSE PARENT_SCOPE)
  if(kind MATCHES "^(EXECUTABLE|SHARED_LIBRARY|MODULE_LIBRARY)$")
    set(${out} TRUE PARENT_SCOPE)
  endif()
endfunction()

# Report whether a program of another package is a script. That needs no libraries, and CMake cannot
# look for them in it.
function(_targets_is_script out item)
  set(${out} FALSE PARENT_SCOPE)
  _targets_property(endings TARGET "${item}" PROPERTY IMPORTED_CONFIGURATIONS)
  list(TRANSFORM endings PREPEND "_")
  foreach(ending IN LISTS endings ITEMS "")
    _targets_property(path TARGET "${item}" PROPERTY "IMPORTED_LOCATION${ending}")
    if(path AND EXISTS "${path}" AND NOT IS_DIRECTORY "${path}")
      file(READ "${path}" start LIMIT 2 HEX)
      # What ELF, PE and the formats of macOS begin with
      if(NOT start MATCHES "^(7f45|4d5a|cffa|cefa|feed|cafe|beba)$")
        set(${out} TRUE PARENT_SCOPE)
      endif()
    endif()
  endforeach()
endfunction()

# Install one file or directory. kind is FILES, PROGRAMS, DIRECTORIES, or PROGRAM_DIRECTORIES for
# a directory with programs only. ARGN can add advice for the case that another file has the place.
function(_targets_install_file kind folder component source)
  cmake_path(NORMAL_PATH folder)
  string(REGEX REPLACE "(.)/$" "\\1" folder "${folder}")
  # Name the rule that makes this, because Make knows only what the targets of a directory make.
  string(REGEX REPLACE "/$" "" path "${source}")
  _targets_find_makers(makers "${path}")
  if(makers AND CMAKE_VERSION VERSION_GREATER_EQUAL 4.5)
    list(PREPEND makers BUILD_DEPENDS)
  else()
    set(makers "")
  endif()
  get_filename_component(name "${source}" NAME)
  set(rename "")
  if(name AND NOT source MATCHES "[$]<" AND NOT source MATCHES "/$")
    set(path "${folder}/${name}")
    cmake_path(NORMAL_PATH path)
    _targets_claim("package/${package}" "${path}" "${source}" ${ARGN})
    if(IS_SYMLINK "${source}" AND NOT name MATCHES "[.](so|dylib)([.]|$)")
      # install() copies a link as such, and the package may not have what it points to. Shared
      # libraries have links beside them on purpose.
      get_filename_component(source "${source}" REALPATH)
      set(rename RENAME "${name}")
      if(kind MATCHES "DIRECTORIES$")
        string(APPEND source "/")
        set(folder "${path}")
      endif()
    endif()
  endif()
  if(kind STREQUAL "PROGRAM_DIRECTORIES")
    install(DIRECTORY "${source}" DESTINATION "${folder}" COMPONENT "${component}"
      FILE_PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE
        WORLD_READ WORLD_EXECUTE
      ${makers} ${patterns})
  elseif(kind STREQUAL "DIRECTORIES")
    install(DIRECTORY "${source}" DESTINATION "${folder}" COMPONENT "${component}"
      USE_SOURCE_PERMISSIONS ${makers} ${patterns})
  else()
    install(${kind} "${source}" DESTINATION "${folder}" COMPONENT "${component}" ${rename} ${makers})
  endif()
endfunction()

# Report whether a file may be executed, which Windows does not record. What the build makes can be
# missing now, unlike the files of a package that lies in the build tree.
function(_targets_is_executable out path)
  set(${out} FALSE PARENT_SCOPE)
  cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${path}" NORMALIZE generated)
  if(path MATCHES "/(vcpkg_installed|_deps/[^/]+-src)/")
    set(generated FALSE)
  endif()
  if(CMAKE_HOST_WIN32 OR generated)
    return()
  endif()
  get_filename_component(name "${path}" NAME)
  get_filename_component(folder "${path}" DIRECTORY)
  unset(_targets_executable CACHE)
  find_program(_targets_executable NAMES "${name}" PATHS "${folder}"
    NO_DEFAULT_PATH NO_CMAKE_FIND_ROOT_PATH)
  if(_targets_executable)
    set(${out} TRUE PARENT_SCOPE)
  endif()
  unset(_targets_executable CACHE)
endfunction()

# Install the data of a program or library below folder, from entry number first on.
function(_targets_install_data item first folder)
  _targets_property(count TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT)
  set(patterns "")
  set(index "${first}")
  while(count AND NOT index GREATER count)
    foreach(key RESOURCE DEST KIND)
      _targets_property(${key} TARGET "${item}" PROPERTY TARGETS_${key}_${index})
    endforeach()
    if("${RESOURCE}" MATCHES "^[$]<TARGET_FILE:[^<>]+>$")
      math(EXPR index "${index}+1")
      continue()  # See _targets_install_target_files().
    endif()
    if("${KIND}" STREQUAL "FILES")
      _targets_is_executable(program "${RESOURCE}")
      if(program OR "${RESOURCE}" MATCHES "[$]<TARGET_FILE:")
        set(KIND PROGRAMS)
      endif()
    endif()
    _targets_folder_of(place "${folder}" "${DEST}")
    _targets_install_file(${KIND} "${place}" "${run}" "${RESOURCE}"
      "Remove INSTALL from the rule of one program, and list it in targets_package() as BINARIES INTO "
      "<folder> <program>. This gives it a folder of its own, along with its data.")
    math(EXPR index "${index}+1")
  endwhile()
  _targets_install_target_files("${item}" "${folder}" FALSE)
endfunction()

# Install the files of other targets that item has as data, below folder. A program or plugin brings
# its own libraries and data. A target that is declared later follows when all of the project is
# known. last says that there is no such chance any more.
function(_targets_install_target_files item folder last)
  _targets_property(count TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT)
  if(NOT count)
    return()
  endif()
  foreach(index RANGE 1 ${count})
    _targets_property(entry TARGET "${item}" PROPERTY TARGETS_RESOURCE_${index})
    _targets_property(place TARGET "${item}" PROPERTY TARGETS_DEST_${index})
    if(NOT "${entry}" MATCHES "^[$]<TARGET_FILE:([^<>]+)>$")
      continue()
    endif()
    set(label "${CMAKE_MATCH_1}")
    get_filename_component(place "${folder}/${place}" DIRECTORY)
    cmake_path(NORMAL_PATH place)
    _targets_property(known GLOBAL PROPERTY "_targets_places_${package}_${label}")
    if("${run}|${place}" IN_LIST known)
      continue()
    elseif(NOT TARGET "${label}" AND last)
      message(FATAL_ERROR
        "${context} holds the data of ${item}, which has ${entry}, but there is no target ${label} "
        "here. If it comes from another package, find that in the top CMakeLists.txt.")
    elseif(NOT TARGET "${label}")
      continue()
    endif()
    # An alias and the name of its target can both be in use.
    set_property(GLOBAL APPEND PROPERTY "_targets_places_${package}_${label}" "${run}|${place}")
    get_target_property(name "${label}" NAME)
    _targets_property(known GLOBAL PROPERTY "_targets_places_${package}_${name}")
    if(NOT name STREQUAL label AND "${run}|${place}" IN_LIST known)
      continue()
    endif()
    _targets_is_loaded(loaded "${name}")
    if(loaded)
      _targets_install_item("${name}" BINARIES "${place}")
      get_target_property(imported "${name}" IMPORTED)
      if(NOT imported)
        _targets_install_needed("${name}" "${place}")
      endif()
    else()
      _targets_install_file(FILES "${place}" "${run}" "${entry}")
    endif()
  endforeach()
endfunction()

# Install data that a target got after the calls that install the target.
function(_targets_install_later_data item first)
  _targets_property(plans TARGET "${item}" PROPERTY TARGETS_PLANS)
  foreach(plan IN LISTS plans)
    _targets_load_plan("${plan}")
    _targets_install_data("${item}" "${first}" "${folder}")
  endforeach()
endfunction()

# Report the public headers of a library, with the one that EXPORT_HEADER makes.
function(_targets_public_headers out item)
  _targets_property(headers TARGET "${item}" PROPERTY TARGETS_PUBLIC_HEADERS)
  _targets_property(export TARGET "${item}" PROPERTY TARGETS_EXPORT_HEADER)
  list(FILTER headers EXCLUDE REGEX "[.](cpp|cxx|cc|c|m|mm|cu)>*$")
  list(APPEND headers ${export})
  set(${out} "${headers}" PARENT_SCOPE)
endfunction()

# Report the full paths in the entry of a list. An expression without arguments can be a part of
# one, as in /full/path/$<CONFIG>/checks.h. This reports nothing if another expression is.
function(_targets_whole_paths out entry)
  string(ASCII 1 open)
  string(ASCII 2 close)
  string(ASCII 5 comma)
  string(REPLACE "$<COMMA>" "${comma}" text "${entry}")
  string(REGEX REPLACE "[$]<([A-Za-z0-9_]+)>" "${open}\\1${close}" text "${text}")
  set(paths "")
  if(NOT text MATCHES "[^<,:;][$]<|>[^>,:;]")
    _targets_expression_paths(paths "${text}")
    string(REPLACE "${open}" "$<" paths "${paths}")
    string(REPLACE "${close}" ">" paths "${paths}")
    string(REPLACE "${comma}" "," paths "${paths}")
  endif()
  set(${out} "${paths}" PARENT_SCOPE)
endfunction()

# Report the folders that the public headers of a library can be included from: HEADER_DIR and the
# public include directories, an outer one before those in it.
function(_targets_header_roots out item)
  _targets_property(roots TARGET "${item}" PROPERTY TARGETS_HEADER_ROOT)
  _targets_property(entries TARGET "${item}" PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
  foreach(entry IN LISTS entries)
    _targets_whole_paths(paths "${entry}")
    list(APPEND roots ${paths})
  endforeach()
  list(SORT roots)
  list(REMOVE_DUPLICATES roots)
  set(${out} "${roots}" PARENT_SCOPE)
endfunction()

# Report which of the folders in ARGN gives a header of a library its path in packages: the first
# that holds the header. One that leaves an expression such as $<CONFIG> in this path comes after the
# others. For a generated header, folders around the build directory come last, because the path from
# there to the build directory means nothing in a package. The answer stays the same when the library
# gets more include directories, because a package can have the header by then.
function(_targets_header_base out item header)
  _targets_property(base GLOBAL PROPERTY "_targets_base_${item}_${header}")
  if(base)
    set(${out} "${base}" PARENT_SCOPE)
    return()
  endif()
  cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${header}" NORMALIZE generated)
  set(bases "")
  set(varying "")
  set(outside "")
  foreach(root IN LISTS ARGN)
    cmake_path(IS_PREFIX root "${header}" NORMALIZE holds)
    cmake_path(IS_PREFIX root "${CMAKE_BINARY_DIR}" NORMALIZE around)
    if(NOT holds)
      continue()
    endif()
    file(RELATIVE_PATH name "${root}" "${header}")
    if(generated AND around AND NOT root STREQUAL CMAKE_BINARY_DIR)
      list(APPEND outside "${root}")
    elseif(name MATCHES "[$]<")
      list(APPEND varying "${root}")
    else()
      list(APPEND bases "${root}")
    endif()
  endforeach()
  list(APPEND bases ${varying} ${outside})
  set(base "")
  if(NOT "${bases}" STREQUAL "")
    list(GET bases 0 base)
    set_property(GLOBAL PROPERTY "_targets_base_${item}_${header}" "${base}")
  endif()
  set(${out} "${base}" PARENT_SCOPE)
endfunction()

# Install the public headers of a library in ARGN by the paths that consumers include them by.
# This sets left to those that no public include directory holds so far.
function(_targets_install_headers left item)
  _targets_header_roots(roots "${item}")
  set(rest "")
  foreach(header IN LISTS ARGN)
    # The header can depend on a condition, as in $<$<CONFIG:Debug>:/full/path/checks.h>. Then
    # so does the folder that it goes to if the expression has several paths.
    _targets_whole_paths(paths "${header}")
    set(folders "")
    string(REPLACE "$<COMMA>" "," folder "${header}")
    foreach(path IN LISTS paths)
      _targets_header_base(base "${item}" "${path}" ${roots})
      if(base)
        file(RELATIVE_PATH name "${base}" "${path}")
        get_filename_component(directory "${name}" DIRECTORY)
        list(APPEND folders "${CMAKE_INSTALL_INCLUDEDIR}/${directory}")
        string(REPLACE "${path}" "${CMAKE_INSTALL_INCLUDEDIR}/${directory}" folder "${folder}")
      else()
        set(paths "")
      endif()
    endforeach()
    list(REMOVE_DUPLICATES folders)
    if(NOT paths)
      list(APPEND rest "${header}")
      continue()
    elseif(NOT folders MATCHES ";")
      set(folder "${folders}")
    endif()
    _targets_install_file(FILES "${folder}" "${dev}" "${header}")
  endforeach()
  set(${left} "${rest}" PARENT_SCOPE)
endfunction()

# Make the include directories in ARGN fit for an export, where the folders of this computer mean
# nothing. An expression can hold several, which are pieces of ARGN then. The directories of another
# library, as in $<TARGET_PROPERTY:Vec::Vec,INTERFACE_INCLUDE_DIRECTORIES>, stay: a consumer has them.
function(_targets_hide_folders out)
  set(result "")
  set(entry "")
  foreach(piece IN LISTS ARGN)
    string(APPEND entry "${piece}")
    string(REGEX REPLACE "[^<]" "" opened "${entry}")
    string(REGEX REPLACE "[^>]" "" closed "${entry}")
    string(LENGTH "${opened}" opened)
    string(LENGTH "${closed}" closed)
    if(opened GREATER closed)
      string(APPEND entry ";")
      continue()
    endif()
    string(REGEX REPLACE "[$]<TARGET_PROPERTY:[^<>]*>" "" rest "${entry}")
    if(NOT entry MATCHES "^$|^[$]<BUILD_INTERFACE:|INSTALL_INTERFACE:"
       AND (rest STREQUAL entry OR rest MATCHES "(^|[:,;])([A-Za-z]:)?[/\\\\]|[$]<TARGET_"
         OR entry MATCHES "[:,](SOURCE|BINARY)_DIR>"))
      set(entry "$<BUILD_INTERFACE:${entry}>")
    endif()
    list(APPEND result "${entry}")
    set(entry "")
  endforeach()
  set(${out} "${result}" PARENT_SCOPE)
endfunction()

# Install the headers of a library in ARGN, which are left now that its include directories are
# complete, and make these fit for an export: the folders of this computer mean nothing in a package.
function(_targets_finish_headers item)
  _targets_install_headers(left "${item}" ${ARGN})
  if(left)
    list(GET left 0 header)
    _targets_whole_paths(paths "${header}")
    if(NOT paths)
      message(FATAL_ERROR
        "${context} installs ${item} with the public header ${header}, but its place in the package "
        "is not known before the build. Use an expression for the whole path, or $<CONFIG> in it.")
    endif()
    message(FATAL_ERROR
      "${context} installs ${item} with the public header ${header}, but no PUBLIC include "
      "directory of the library holds it, so nobody could include the installed copy. Name its "
      "directory under INCLUDES PUBLIC.")
  endif()

  # A library that offers no headers must not name a folder that the package may not have. If only
  # its include directories are known, something else has to install the headers, and the config looks
  # whether it did. An include directory inside of another one exists in the package as well.
  _targets_public_headers(headers "${item}")
  _targets_header_roots(roots "${item}")
  _targets_include_roots(public "${item}" INTERFACE_INCLUDE_DIRECTORIES)
  _targets_property(entries TARGET "${item}" PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
  set(folders "")
  if(headers)
    set(folders "${CMAKE_INSTALL_INCLUDEDIR}")
  elseif(public AND NOT "${entries}" MATCHES "INSTALL_INTERFACE:")
    set_property(TARGET "${item}" PROPERTY TARGETS_OTHER_HEADERS "${CMAKE_INSTALL_INCLUDEDIR}")
  endif()
  foreach(header IN LISTS headers)
    _targets_whole_paths(paths "${header}")
    foreach(path IN LISTS paths)
      _targets_header_base(base "${item}" "${path}" ${roots})
      foreach(root IN LISTS roots)
        cmake_path(IS_PREFIX base "${root}" NORMALIZE inside)
        cmake_path(IS_PREFIX root "${path}" NORMALIZE holds)
        if(inside AND holds AND NOT root STREQUAL base)
          file(RELATIVE_PATH name "${base}" "${root}")
          list(APPEND folders "${CMAKE_INSTALL_INCLUDEDIR}/${name}")
        endif()
      endforeach()
    endforeach()
    list(REMOVE_DUPLICATES folders)
  endforeach()
  foreach(key INTERFACE_INCLUDE_DIRECTORIES INTERFACE_SYSTEM_INCLUDE_DIRECTORIES)
    _targets_property(entries TARGET "${item}" PROPERTY ${key})
    _targets_hide_folders(wrapped ${entries})
    if(key STREQUAL "INTERFACE_INCLUDE_DIRECTORIES")
      foreach(folder IN LISTS folders)
        set(entry "$<INSTALL_INTERFACE:${folder}>")
        if(NOT entry IN_LIST wrapped)  # Several packages can hold the library.
          list(APPEND wrapped "${entry}")
        endif()
      endforeach()
    endif()
    if(wrapped)
      set_property(TARGET "${item}" PROPERTY ${key} "${wrapped}")
    endif()
  endforeach()
endfunction()

# Let a program or library that goes to folder find the libraries of its package, wherever the
# package is unpacked. What the project or the target chose stays.
function(_targets_set_rpath item folder)
  _targets_property(chosen TARGET "${item}" PROPERTY TARGETS_OWN_RPATH)
  _targets_property(current TARGET "${item}" PROPERTY INSTALL_RPATH)
  _targets_property(ours TARGET "${item}" PROPERTY TARGETS_INSTALL_RPATH)
  if(NOT UNIX OR DEFINED CMAKE_INSTALL_RPATH OR CMAKE_SKIP_INSTALL_RPATH OR CMAKE_SKIP_RPATH
     OR chosen OR NOT "${current}" STREQUAL "${ours}")
    return()
  endif()
  foreach(place folder CMAKE_INSTALL_LIBDIR)
    get_filename_component(full_${place} "${${place}}" ABSOLUTE BASE_DIR "${CMAKE_INSTALL_PREFIX}")
  endforeach()
  file(RELATIVE_PATH relative "${full_folder}" "${full_CMAKE_INSTALL_LIBDIR}")
  set(origin "$ORIGIN")
  if(APPLE)
    set(origin "@loader_path")
  endif()
  if(relative)
    string(APPEND origin "/${relative}")
  endif()
  # Several packages can hold the target, each in another folder.
  list(APPEND ours "${origin}")
  list(REMOVE_DUPLICATES ours)
  set_target_properties("${item}" PROPERTIES INSTALL_RPATH "${ours}" TARGETS_INSTALL_RPATH "${ours}")
endfunction()

# Report whether cmake --install leaves out what the calling directory installs, because it or a
# directory around it has EXCLUDE_FROM_ALL. top is the last directory around it, which does not count.
function(_targets_is_left_out out top)
  set(result FALSE)
  set(folder "${CMAKE_CURRENT_SOURCE_DIR}")
  while(NOT "${folder}" STREQUAL "" AND NOT folder STREQUAL top)
    _targets_property(excluded DIRECTORY "${folder}" PROPERTY EXCLUDE_FROM_ALL)
    if(excluded)
      set(result TRUE)
    endif()
    _targets_property(folder DIRECTORY "${folder}" PROPERTY PARENT_DIRECTORY)
  endwhile()
  set(${out} "${result}" PARENT_SCOPE)
endfunction()

# Remember that the package has a shared library in folder, in the component run. With scan, its
# libraries of other projects come along.
function(_targets_note_place library folder)
  set(place "${CMAKE_INSTALL_LIBDIR}")
  if(WIN32)
    set(place "${folder}")
  endif()
  set_property(GLOBAL APPEND PROPERTY "_targets_places_${package}_${library}"
    "${run}|${place}|" "${run}|${place}|${scan}")
endfunction()

# Keep the variables of the caller that _targets_finish_packages() needs to complete a package, and
# report a number for them. role is that of _targets_install_item().
macro(_targets_save_plan out)
  _targets_property(${out} GLOBAL PROPERTY _targets_plans)
  if(NOT ${out})
    set(${out} 0)
  endif()
  math(EXPR ${out} "${${out}}+1")
  set_property(GLOBAL PROPERTY _targets_plans "${${out}}")
  foreach(name item role folder left context package run dev symbols scan
      CMAKE_INSTALL_BINDIR CMAKE_INSTALL_LIBDIR CMAKE_INSTALL_INCLUDEDIR)
    set_property(GLOBAL PROPERTY "_targets_plan_${${out}}_${name}" "${${name}}")
  endforeach()
endmacro()

macro(_targets_load_plan plan)
  foreach(name item role folder left context package run dev symbols scan
      CMAKE_INSTALL_BINDIR CMAKE_INSTALL_LIBDIR CMAKE_INSTALL_INCLUDEDIR)
    _targets_property(${name} GLOBAL PROPERTY "_targets_plan_${plan}_${name}")
  endforeach()
endmacro()

# Install a target. role says as what:
#
#   LIBRARIES  a library to link, with its headers
#   BINARIES   a program or a plugin, which goes to folder and can come from another package
#   NEEDED     a shared library that a program in folder needs, without its data
#
# Data goes to folder. ARGN can name the export set.
function(_targets_install_item item role folder)
  set(left "")
  get_target_property(kind "${item}" TYPE)
  get_target_property(imported "${item}" IMPORTED)
  _targets_is_loaded(loaded "${item}")
  if(imported)
    _targets_is_script(script "${item}")
    if(script)
      set(loaded FALSE)
    endif()
  endif()
  # COMPONENT RUNTIME would start the settings for programs in install(TARGETS), so a component
  # of this name has to be the default.
  set(CMAKE_INSTALL_DEFAULT_COMPONENT_NAME "${run}")
  set(component "")
  set(namelink "")
  if(NOT dev STREQUAL run)
    set(component COMPONENT "${dev}")
    set(namelink NAMELINK_COMPONENT "${dev}")
  endif()
  set(library_folder "${CMAKE_INSTALL_LIBDIR}")
  if(role STREQUAL "BINARIES")
    set(library_folder "${folder}")
    cmake_path(NORMAL_PATH folder OUTPUT_VARIABLE place)
    set_property(GLOBAL APPEND PROPERTY "_targets_places_${package}_${item}" "${run}|${place}")
  endif()
  set(places RUNTIME DESTINATION "${folder}" LIBRARY DESTINATION "${library_folder}")
  if(role STREQUAL "LIBRARIES")
    list(APPEND places ${namelink}
      ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}" ${component}
      OBJECTS DESTINATION "${CMAKE_INSTALL_LIBDIR}/objects" ${component})
  elseif(role STREQUAL "NEEDED")
    list(APPEND places NAMELINK_SKIP)
  elseif(kind STREQUAL "EXECUTABLE")
    # Plugins link the import library of a program that has ENABLE_EXPORTS.
    list(APPEND places ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}" ${component})
  endif()

  set(collect "")
  if(loaded AND kind STREQUAL "EXECUTABLE")
    _targets_set_rpath("${item}" "${folder}")
  elseif(loaded)
    _targets_set_rpath("${item}" "${library_folder}")
  endif()
  if(loaded AND scan AND NOT WIN32)
    set(collect RUNTIME_DEPENDENCY_SET "${scan}")
    set_property(TARGET "${item}" APPEND PROPERTY TARGETS_COLLECTED "${package}")
  endif()
  if(loaded AND scan)
    set_property(GLOBAL APPEND PROPERTY "_targets_scanned_${scan}" "${folder}" "${item}")
  endif()
  if(imported AND CMAKE_VERSION VERSION_LESS 3.21)
    install(PROGRAMS "$<TARGET_FILE:${item}>" DESTINATION "${folder}")
    return()
  elseif(imported)
    install(IMPORTED_RUNTIME_ARTIFACTS "${item}" ${collect}
      RUNTIME DESTINATION "${folder}" LIBRARY DESTINATION "${folder}")
    return()
  endif()
  install(TARGETS "${item}" ${ARGN} ${collect} ${places})
  if(EMSCRIPTEN AND kind STREQUAL "EXECUTABLE")
    # CMake knows only the script or page of such a program. What it loads lies beside it.
    foreach(ending js wasm data)
      install(FILES "$<TARGET_FILE_DIR:${item}>/$<TARGET_FILE_BASE_NAME:${item}>.${ending}"
        DESTINATION "${folder}" OPTIONAL)
    endforeach()
  endif()
  if(MSVC AND symbols AND loaded)
    install(FILES "$<TARGET_PDB_FILE:${item}>" DESTINATION "${folder}"
      COMPONENT "${symbols}" OPTIONAL)
  endif()

  if(role STREQUAL "LIBRARIES")
    _targets_is_left_out(left_out "${PROJECT_SOURCE_DIR}")
    if(kind STREQUAL "SHARED_LIBRARY" AND NOT left_out)
      _targets_note_place("${item}" "${folder}")
    endif()
    _targets_public_headers(headers "${item}")
    _targets_install_headers(left "${item}" ${headers})
  endif()
  if(NOT role STREQUAL "NEEDED")
    _targets_save_plan(plan)
    _targets_finish_later("${plan}")
    set_property(TARGET "${item}" APPEND PROPERTY TARGETS_PLANS "${plan}")
    _targets_install_data("${item}" 1 "${folder}")
    _targets_property(packages TARGET "${item}" PROPERTY TARGETS_PACKAGE)
    list(APPEND packages "${package}")
    list(REMOVE_DUPLICATES packages)
    set_property(TARGET "${item}" PROPERTY TARGETS_PACKAGE "${packages}")
  endif()
endfunction()

# Install the shared libraries of this build that a program in folder needs to start, unless the
# component has them there. A program on Windows looks for them in its own folder.
function(_targets_install_needed item folder)
  targets_get_dependencies(TARGET "${item}" OUTPUT needed TRANSITIVE)
  foreach(library IN LISTS needed)
    get_target_property(kind "${library}" TYPE)
    get_target_property(imported "${library}" IMPORTED)
    if(imported OR NOT kind STREQUAL "SHARED_LIBRARY")
      continue()
    endif()
    if(scan)
      set_property(GLOBAL APPEND PROPERTY "_targets_own_${scan}" "${library}")
    endif()
    set(place "${CMAKE_INSTALL_LIBDIR}")
    if(WIN32)
      set(place "${folder}")
    endif()
    _targets_property(places GLOBAL PROPERTY "_targets_places_${package}_${library}")
    if(NOT "${run}|${place}|${scan}" IN_LIST places)
      _targets_note_place("${library}" "${folder}")
      _targets_install_item("${library}" NEEDED "${folder}")
    endif()
  endforeach()
endfunction()

# Complete the package that the plan belongs to: at the end of the project, when all of it is known,
# and once more at the end of the build, because a later project can declare a library.
function(_targets_finish_later plan)
  _targets_is_left_out(left_out "${PROJECT_SOURCE_DIR}")
  set(home "${PROJECT_BINARY_DIR}")
  if(left_out)
    set(home "${CMAKE_CURRENT_BINARY_DIR}")
  endif()
  _targets_property(waiting GLOBAL PROPERTY "_targets_waiting_in_${home}")
  if("${waiting}" STREQUAL "")
    _targets_at_end_of("${home}" _targets_finish_packages "${home}")
  endif()
  set_property(GLOBAL APPEND PROPERTY "_targets_waiting_in_${home}" "${plan}")

  _targets_is_left_out(left_out "${CMAKE_SOURCE_DIR}")
  if(NOT left_out AND NOT home STREQUAL CMAKE_BINARY_DIR)
    _targets_property(waiting GLOBAL PROPERTY _targets_waiting_again)
    if("${waiting}" STREQUAL "")
      _targets_at_end_of("${CMAKE_BINARY_DIR}" _targets_finish_packages again)
    endif()
    set_property(GLOBAL APPEND PROPERTY _targets_waiting_again "${plan}")
  endif()
endfunction()

function(_targets_finish_packages home)
  set(key "_targets_waiting_in_${home}")
  if(home STREQUAL "again")
    set(key _targets_waiting_again)
  endif()
  set(last FALSE)
  if(home STREQUAL "again" OR home STREQUAL CMAKE_BINARY_DIR)
    set(last TRUE)
  endif()
  set(all "")
  _targets_property(plans GLOBAL PROPERTY "${key}")
  while(plans)
    list(APPEND all ${plans})
    set_property(GLOBAL PROPERTY "${key}" "")
    foreach(plan IN LISTS plans)
      _targets_load_plan("${plan}")
      _targets_is_loaded(loaded "${item}")
      if(role STREQUAL "LIBRARIES" AND NOT home STREQUAL "again")
        _targets_finish_headers("${item}" ${left})
      endif()
      if(loaded)
        _targets_install_needed("${item}" "${folder}")
      endif()
      _targets_install_target_files("${item}" "${folder}" ${last})
    endforeach()
    # A program among the data can have data, too.
    _targets_property(plans GLOBAL PROPERTY "${key}")
  endwhile()
  foreach(plan IN LISTS all)
    _targets_load_plan("${plan}")
    if(scan)
      _targets_install_foreign_libraries()
    endif()
  endforeach()
endfunction()

# Install a target that has INSTALL or EXPORT, as part of the package with the name of the
# project, and add it to the export set if one is named. Like install() itself, this counts from
# here on. What later additions to the target can change follows at the end of the project.
function(_targets_install_rule item export)
  _targets_install_defaults()
  # A project can choose one component for everything that does not name its own. CMake itself
  # calls it Unspecified.
  set(default "${CMAKE_INSTALL_DEFAULT_COMPONENT_NAME}")
  if(default AND NOT default STREQUAL "Unspecified")
    set(run "${default}")
    set(dev "${default}")
  endif()
  set(package "${PROJECT_NAME}")
  set(context "The package ${package}")
  set(role LIBRARIES)
  get_target_property(kind "${item}" TYPE)
  if(kind STREQUAL "EXECUTABLE")
    set(role BINARIES)
  endif()
  set(set "")
  if(export)
    set(set EXPORT "${export}")
  endif()
  set_property(TARGET "${item}" PROPERTY TARGETS_INSTALL "${PROJECT_BINARY_DIR}")
  _targets_declare_package()
  _targets_install_item("${item}" ${role} "${CMAKE_INSTALL_BINDIR}" ${set})
  if(export)
    set_property(TARGET "${item}" PROPERTY TARGETS_EXPORT_SET "${export}")
    _targets_export("${item}" "${export}")
  endif()
endfunction()

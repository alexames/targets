# Runs on Windows while a package with RUNTIME_DEPENDENCIES AUTO is installed. It installs the
# DLLs of other projects that the programs and libraries of one folder need.
#
# install(RUNTIME_DEPENDENCY_SET) does not suit Windows. Every program has its DLLs beside it in
# the build directory, and that command stops if two programs have a copy of the same one. It
# also takes no list for DIRECTORIES that is only known when the build files are written.

cmake_policy(PUSH)
cmake_policy(VERSION 3.25)
if(POLICY CMP0207)
  cmake_policy(SET CMP0207 NEW)
endif()

# context   opens every message and reads like "targets_package: Engine"
# folder    where the programs are installed
# files     the programs and libraries, in the build directory
# dlls      the DLLs that they link, as far as CMake knows
# search    more folders to look in
# excluded  regular expressions for the names and paths of what to leave out
# own       the names of the DLLs of this build, which other rules install
# compiler  the runtime DLLs of the compiler that may be redistributed
function(_targets_install_dlls context folder files dlls search excluded own compiler)
  set(folders "${search}")
  foreach(dll IN LISTS dlls)
    get_filename_component(directory "${dll}" DIRECTORY)
    list(APPEND folders "${directory}")
  endforeach()
  list(REMOVE_DUPLICATES folders)
  string(TOLOWER "${excluded}" excluded_names)  # That is how CMake compares the names of DLLs.
  set(system "[/\\\\][Ww][Ii][Nn][Dd][Oo][Ww][Ss][/\\\\][Ss][Yy][Ss][Tt][Ee][Mm]32[/\\\\]")
  file(GET_RUNTIME_DEPENDENCIES
    LIBRARIES ${files}
    DIRECTORIES ${folders}
    RESOLVED_DEPENDENCIES_VAR found
    UNRESOLVED_DEPENDENCIES_VAR missing
    CONFLICTING_DEPENDENCIES_PREFIX copies
    PRE_EXCLUDE_REGEXES "^api-ms-" "^ext-ms-" ${excluded_names}
    # Windows comes without the runtime library of the compiler.
    POST_INCLUDE_REGEXES
      "[/\\\\]([Mm][Ss][Vv][Cc][Pp]|[Vv][Cc][Rr][Uu][Nn][Tt][Ii][Mm][Ee])[0-9][^/\\\\]*$"
      "[/\\\\]([Cc][Oo][Nn][Cc][Rr][Tt]|[Vv][Cc][Oo][Mm][Pp]|[Mm][Ff][Cc])[0-9][^/\\\\]*$"
    POST_EXCLUDE_REGEXES "${system}" ${excluded})
  if(missing)
    list(JOIN missing ", " missing)
    message(FATAL_ERROR
      "${context} needs ${missing}, but it is not known where that is. Name the folder under "
      "RUNTIME_SEARCH_DIRS, or leave the file out with RUNTIME_EXCLUDE_REGEXES.")
  endif()

  string(TOLOWER "${own}" own)
  foreach(name IN LISTS copies_FILENAMES)
    string(TOLOWER "${name}" lower)
    if(lower IN_LIST own)
      continue()
    endif()
    # A copy beside a program comes before that of Windows.
    set(paths "${copies_${name}}")
    list(FILTER paths EXCLUDE REGEX "${system}")
    if(NOT paths)
      set(paths "${copies_${name}}")
    endif()
    list(GET paths 0 path)
    file(SHA256 "${path}" expected)
    foreach(copy IN LISTS paths)
      file(SHA256 "${copy}" digest)
      if(NOT digest STREQUAL expected)
        message(FATAL_ERROR
          "${context} needs two different files for ${folder}/${name}: ${path} and ${copy}. "
          "INTO gives a program a folder of its own.")
      endif()
    endforeach()
    list(APPEND found "${path}")
  endforeach()

  if(NOT IS_ABSOLUTE "${folder}")
    set(folder "${CMAKE_INSTALL_PREFIX}/${folder}")
  endif()
  foreach(path IN LISTS found)
    get_filename_component(name "${path}" NAME)
    string(TOLOWER "${name}" name)
    if(name IN_LIST own)
      continue()
    endif()
    if(path MATCHES "${system}")
      # Take the one for the processor of the program. A Debug build has none to redistribute.
      set(path "")
      foreach(dll IN LISTS compiler)
        get_filename_component(candidate "${dll}" NAME)
        string(TOLOWER "${candidate}" candidate)
        if(candidate STREQUAL name)
          set(path "${dll}")
        endif()
      endforeach()
    endif()
    if(path)
      file(INSTALL DESTINATION "${folder}" TYPE SHARED_LIBRARY FILES "${path}")
    endif()
  endforeach()
  set(CMAKE_INSTALL_MANIFEST_FILES "${CMAKE_INSTALL_MANIFEST_FILES}" PARENT_SCOPE)
endfunction()

cmake_policy(POP)

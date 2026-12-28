include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/properties.cmake")

# Report the interpreter behind candidate, or an empty string when candidate does not run
# Python 3.8 or newer. The python.exe that only advertises the Microsoft Store fails this way.
#
# A symbolic link stays as it is. Package managers replace the file behind it with one of another
# name when they install a new version.
function(_targets_probe_python out candidate)
  string(CONCAT script
    "import os, sys\n"
    "path, link = getattr(sys, '_base_executable', None) or sys.executable, sys.argv[1]\n"
    "if os.path.realpath(link) == os.path.realpath(path): path = link\n"
    "sys.stdout.buffer.write(path.encode() if sys.version_info >= (3, 8) else b'')\n")
  execute_process(
    COMMAND "${candidate}" -I -S -c "${script}" "${candidate}"
    RESULT_VARIABLE result OUTPUT_VARIABLE path ERROR_QUIET ENCODING UTF8)
  set(${out} "" PARENT_SCOPE)
  if("${result}" STREQUAL "0")
    file(TO_CMAKE_PATH "${path}" path)
    if(EXISTS "${path}")
      set(${out} "${path}" PARENT_SCOPE)
    endif()
  endif()
endfunction()

# Find the Python that runs this package's checks and generators, and report its path in out.
#
# TARGETS_PYTHON is the interpreter that the project chose, or else the first on PATH. The
# project's own scripts run with it. The scripts of this package need nothing but the standard
# library, so they skip whatever stands in front of the interpreter: virtual environments,
# version managers and the Microsoft Store each start one more process for every compile.
#
# With OPTIONAL, out is empty if there is none.
function(_targets_python out)
  set(doc "Python 3.8 or newer, for the include checks and the generators")
  find_program(TARGETS_PYTHON NAMES python3 python NO_CMAKE_FIND_ROOT_PATH DOC "${doc}")
  if(EXISTS "${_targets_python_exe}" AND "${_targets_python_for}" STREQUAL "${TARGETS_PYTHON}")
    _targets_watch_python("${_targets_python_exe}")
    set(${out} "${_targets_python_exe}" PARENT_SCOPE)
    return()
  endif()

  set(python "")
  if(CMAKE_HOST_WIN32 AND (NOT TARGETS_PYTHON OR TARGETS_PYTHON MATCHES "[/\\]WindowsApps[/\\]"))
    # The Store comes first on PATH, with a slow interpreter or none. Prefer any other.
    file(TO_CMAKE_PATH "$ENV{PATH}" dirs)
    foreach(dir IN LISTS dirs)
      if(NOT python AND NOT dir MATCHES "/WindowsApps(/|$)" AND EXISTS "${dir}/python.exe")
        _targets_probe_python(python "${dir}/python.exe")
      endif()
    endforeach()
    _targets_probe_python(store "${TARGETS_PYTHON}")
    if(python AND NOT store)
      set(TARGETS_PYTHON "${python}" CACHE FILEPATH "${doc}" FORCE)
    endif()
  endif()
  if(NOT python)
    _targets_probe_python(python "${TARGETS_PYTHON}")
  endif()
  if(NOT python AND ARGN STREQUAL "OPTIONAL")
    set(${out} "" PARENT_SCOPE)
    return()
  elseif(NOT python)
    message(FATAL_ERROR
      "Targets needs Python 3.8 or newer for its include checks and generators, but "
      "TARGETS_PYTHON is '${TARGETS_PYTHON}', which does not run it. Install Python, or set "
      "TARGETS_PYTHON to an interpreter.")
  endif()
  set(_targets_python_exe "${python}" CACHE INTERNAL "The interpreter behind TARGETS_PYTHON")
  set(_targets_python_for "${TARGETS_PYTHON}" CACHE INTERNAL "The TARGETS_PYTHON it is behind")
  _targets_watch_python("${python}")
  set(${out} "${python}" PARENT_SCOPE)
endfunction()

# Run CMake again when the interpreter is gone, which then finds the one that took its place.
function(_targets_watch_python python)
  _targets_property(watched GLOBAL PROPERTY _targets_watches_python)
  if(NOT watched AND NOT CMAKE_SCRIPT_MODE_FILE)
    set_property(GLOBAL PROPERTY _targets_watches_python TRUE)
    set_property(DIRECTORY "${CMAKE_SOURCE_DIR}" APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${python}")
  endif()
endfunction()

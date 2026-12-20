include_guard(GLOBAL)

# file(WRITE) and file(MAKE_DIRECTORY) otherwise resolve relative names in
# the source tree. Allow siblings of the current binary directory under -B.
function(_targets_build_path out path label)
  if("${path}" STREQUAL "")
    message(FATAL_ERROR "${label} requires a nonempty output path")
  endif()
  get_filename_component(absolute "${path}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_BINARY_DIR}")
  _targets_check_output("${CMAKE_BINARY_DIR}" "${absolute}" "${label}")
  set(${out} "${absolute}" PARENT_SCOPE)
endfunction()

# The cache restore runs in script mode, where CMAKE_BINARY_DIR is the
# working directory. Pass the configured top-level binary tree explicitly.
function(_targets_check_output binary absolute label)
  cmake_path(IS_PREFIX binary "${absolute}" NORMALIZE inside)
  if(NOT inside)
    message(FATAL_ERROR "${label} must stay under CMAKE_BINARY_DIR: ${absolute}")
  endif()
  # On Windows file(REAL_PATH) can return the junction itself. Inspect
  # each component below -B, including links above an existing subdirectory.
  if(CMAKE_HOST_WIN32)
    cmake_path(RELATIVE_PATH absolute BASE_DIRECTORY "${binary}" OUTPUT_VARIABLE relative)
    string(REPLACE "/" ";" parts "${relative}")
    set(current "${binary}")
    foreach(part IN LISTS parts)
      cmake_path(APPEND current "${part}")
      if(IS_SYMLINK "${current}")
        message(FATAL_ERROR "${label} crosses a link below CMAKE_BINARY_DIR: ${current}")
      endif()
    endforeach()
    return()
  endif()
  # Resolve the nearest existing ancestor even for not-yet-created files.
  set(parent "${absolute}")
  while(NOT EXISTS "${parent}")
    if(IS_SYMLINK "${parent}" OR parent STREQUAL binary)
      message(FATAL_ERROR "${label} cannot resolve output path: ${parent}")
    endif()
    cmake_path(GET parent PARENT_PATH parent)
  endwhile()
  file(REAL_PATH "${parent}" resolved)
  file(REAL_PATH "${binary}" root)
  cmake_path(IS_PREFIX root "${resolved}" NORMALIZE inside)
  if(NOT inside)
    message(FATAL_ERROR "${label} resolves outside CMAKE_BINARY_DIR: ${resolved}")
  endif()
endfunction()

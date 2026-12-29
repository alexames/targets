include_guard(GLOBAL)

# file(WRITE) and file(MAKE_DIRECTORY) otherwise resolve relative names in
# the source tree. Allow siblings of the current binary directory under -B.
function(_targets_build_path out path label)
  if("${path}" STREQUAL "")
    message(FATAL_ERROR "${label} requires a nonempty output path")
  endif()
  get_filename_component(absolute "${path}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_BINARY_DIR}")
  set(${out} "${absolute}" PARENT_SCOPE)
  set(binary "${CMAKE_BINARY_DIR}")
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

# Escape a path for file(GLOB), which takes a folder like "app [v2]" for a pattern.
function(_targets_glob_path out path)
  string(REGEX REPLACE "([][*?])" "[\\1]" path "${path}")
  set(${out} "${path}" PARENT_SCOPE)
endfunction()

# Report what ends the names of the files that tell the build what a rule has made. The configurations
# of Visual Studio and Ninja Multi-Config each have their own. With another generator, they follow each
# other in the same place, and so do these files. Otherwise, a build that goes back to a configuration
# would take what another one has made since for its own.
function(_targets_config_suffix OUT_VAR)
  _targets_property(several GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
  set(suffix "")
  if(several)
    set(suffix "-$<CONFIG>")
  endif()
  set(${OUT_VAR} "${suffix}" PARENT_SCOPE)
endfunction()

# Report whether the custom commands of this directory can have a DEPFILE. For a directory with a space
# in its name, CMake 3.20 writes a Makefile that has no rule for the file. It does not evaluate generator
# expressions there either, so configurations that build at the same time would share a file.
function(_targets_takes_depfile OUT_VAR)
  file(RELATIVE_PATH folder "${CMAKE_BINARY_DIR}" "${CMAKE_CURRENT_BINARY_DIR}")
  set(result TRUE)
  if(CMAKE_VERSION VERSION_LESS 3.21 AND NOT CMAKE_GENERATOR MATCHES "Ninja"
     AND (NOT CMAKE_GENERATOR MATCHES "Makefiles" OR folder MATCHES " "))
    set(result FALSE)
  elseif(CMAKE_VERSION VERSION_LESS 3.21 AND NOT "${CMAKE_CROSS_CONFIGS}" STREQUAL "")
    set(result FALSE)
  endif()
  set(${OUT_VAR} "${result}" PARENT_SCOPE)
endfunction()

# Choose the DEPFILE of a custom command, for the command and the tool that writes it. With CMake 3.20,
# configurations that build one after the other share a file.
function(_targets_depfile OUT_VAR PATH)
  _targets_takes_depfile(takes_depfile)
  if(CMAKE_VERSION VERSION_LESS 3.21 AND takes_depfile)
    string(REPLACE "$<CONFIG>" "${CMAKE_BUILD_TYPE}" PATH "${PATH}")
  endif()
  set(${OUT_VAR} "${PATH}" PARENT_SCOPE)
endfunction()

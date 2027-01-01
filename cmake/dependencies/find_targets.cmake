# find_targets(): add_subdirectory() every directory in a tree that declares targets.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/../core/output_paths.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/project.cmake")

# add_subdirectory() each directory under DIRECTORY that contains a file named NAME.
#
#   DIRECTORY  the tree to search (default: the calling CMakeLists directory)
#   NAME       the file that marks a directory as one to add (default: CMakeLists.txt)
#   EXCLUDE    folders to leave out, relative to DIRECTORY
#
# The search runs at configure time, so a directory added afterward is not picked up until the
# next configure. Only directories strictly below DIRECTORY are matched, so calling this from a
# CMakeLists does not re-add its own directory. Each match is added in glob order, so a tree whose
# targets reference each other wants import_dependencies() instead.
function(find_targets)
  cmake_parse_arguments(PARSE_ARGV 0 args "" "DIRECTORY;NAME" "EXCLUDE")
  _targets_check(find_targets args DIRECTORY NAME EXCLUDE)
  if(NOT args_NAME)
    set(args_NAME "CMakeLists.txt")
  endif()
  get_filename_component(root "${args_DIRECTORY}" ABSOLUTE)
  if(NOT IS_DIRECTORY "${root}")
    message(FATAL_ERROR "find_targets: there is no folder ${root}.")
  endif()

  _targets_excluded_folders(excluded "${root}" ${args_EXCLUDE})
  set(waiting "${root}")
  while(waiting)
    list(POP_FRONT waiting folder)
    if(NOT folder STREQUAL root AND EXISTS "${folder}/${args_NAME}")
      message(STATUS "Targets: find_targets: Adding subdirectory ${folder}")
      add_subdirectory("${folder}")
    endif()
    _targets_glob_path(pattern "${folder}")
    file(GLOB children "${pattern}/*")
    list(REVERSE children)
    foreach(child IN LISTS children)
      # A link can lead back to a folder around it.
      if(IS_DIRECTORY "${child}" AND NOT IS_SYMLINK "${child}")
        _targets_skips_folder(skipped "${child}" ${excluded})
        if(NOT skipped)
          list(PREPEND waiting "${child}")
        endif()
      endif()
    endforeach()
  endwhile()
endfunction()

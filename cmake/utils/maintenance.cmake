# What a project calls to look after itself: where the optional scripts are, and the skill that
# teaches coding agents to use the rules.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/../core/output_paths.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/project.cmake")

function(targets_tools_dir output)
  get_filename_component(root "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../.." ABSOLUTE)
  set(${output} "${root}/tools" PARENT_SCOPE)
endfunction()

# Bring the skills in FOLDER up to date. A file in there lists what this function has written, so
# that files which a later version no longer has can be removed.
function(_targets_copy_skills rule folder)
  get_filename_component(root "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../skills" ABSOLUTE)
  file(GLOB_RECURSE paths RELATIVE "${root}" "${root}/*")
  if(NOT paths)
    message(FATAL_ERROR
      "${rule}: this copy of Targets has no skills. The folder skills belongs next to cmake.")
  endif()
  foreach(path IN LISTS paths)
    configure_file("${root}/${path}" "${folder}/${path}" COPYONLY)
  endforeach()

  set(index "${folder}/.targets-skills")
  set(previous "")
  if(EXISTS "${index}")
    file(STRINGS "${index}" previous)
  endif()
  if(previous STREQUAL paths)
    return()
  endif()
  foreach(path IN LISTS previous)
    # Anybody can edit the list, so stay in the folder.
    if(path IN_LIST paths OR path MATCHES "^/|:|(^|/)[.][.](/|$)")
      continue()
    endif()
    file(REMOVE "${folder}/${path}")
    get_filename_component(parent "${folder}/${path}" DIRECTORY)
    file(GLOB remaining "${parent}/*")
    if(NOT remaining)
      file(REMOVE_RECURSE "${parent}")
    endif()
  endforeach()
  string(REPLACE ";" "\n" lines "${paths}")
  file(WRITE "${index}" "${lines}\n")
endfunction()

# Keep the skill for coding agents in the source tree, where the agents look for it.
function(targets_deploy_skills)
  cmake_parse_arguments(PARSE_ARGV 0 skill "" "" "DESTINATION")
  _targets_check(targets_deploy_skills skill)
  _targets_is_top_level(top)
  if(NOT top)
    return()
  endif()
  if(NOT skill_DESTINATION)
    set(skill_DESTINATION
      "${PROJECT_SOURCE_DIR}/.claude/skills" "${PROJECT_SOURCE_DIR}/.agents/skills")
  endif()
  foreach(folder IN LISTS skill_DESTINATION)
    cmake_path(ABSOLUTE_PATH folder BASE_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" NORMALIZE)
    _targets_copy_skills(targets_deploy_skills "${folder}")
  endforeach()
endfunction()

# The function of version 0.15. A relative DESTINATION is in the build directory, as the default is.
function(targets_deploy_claude_skills)
  cmake_parse_arguments(PARSE_ARGV 0 skill "" "DESTINATION" "")
  _targets_check(targets_deploy_claude_skills skill)
  if(NOT skill_DESTINATION)
    set(skill_DESTINATION "${CMAKE_BINARY_DIR}/.claude/skills")
  elseif(NOT IS_ABSOLUTE "${skill_DESTINATION}")
    _targets_build_path(skill_DESTINATION "${skill_DESTINATION}" "targets_deploy_claude_skills")
  endif()
  _targets_copy_skills(targets_deploy_claude_skills "${skill_DESTINATION}")
endfunction()

# Deploy the skill for coding agents into a checkout, over one of an earlier version.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
set(repo "${CMAKE_CURRENT_LIST_DIR}/../../..")
include("${repo}/cmake/core/output_paths.cmake")
# file(GLOB) would take this name for a pattern.
set(source "${work}/source [v2]")
set(prelude "cmake_minimum_required(VERSION 3.20)\nproject(Skills LANGUAGES NONE)\n
  include(\"${repo}/cmake/Targets.cmake\")\n")

function(configure)
  execute_process(COMMAND "${CMAKE_COMMAND}" -S "${source}" -B "${work}/build" ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${output}")
  endif()
  set(output "${output}" PARENT_SCOPE)
endfunction()

function(expect folder)
  _targets_glob_path(pattern "${folder}")
  file(GLOB_RECURSE found RELATIVE "${folder}" "${pattern}/*")
  list(SORT found)
  if(NOT found STREQUAL "${ARGN}")
    message(FATAL_ERROR "Expected ${ARGN}\nin ${folder}, but found ${found}")
  endif()
endfunction()

file(GLOB_RECURSE skill RELATIVE "${repo}/skills" "${repo}/skills/*")
set(all .targets-skills ${skill})
list(SORT all)

# An embedded project leaves the checkout alone. Here it declares the same.
file(WRITE "${source}/embedded/CMakeLists.txt" "${prelude}targets_deploy_skills()\n")
file(WRITE "${source}/CMakeLists.txt" "${prelude}add_subdirectory(embedded)\ntargets_deploy_skills()
  targets_import_all()\nfind_targets(DIRECTORY \"\${PROJECT_SOURCE_DIR}/more\")\n")
file(WRITE "${source}/Source/One/CMakeLists.txt" "message(STATUS \"found One\")\n")
file(WRITE "${source}/more/Two/CMakeLists.txt" "message(STATUS \"found Two\")\n")

# What version 0.15 left behind, a skill of the project, and a list that leads out of the folder.
set(claude "${source}/.claude/skills")
set(old targets-author/SKILL.md targets-author/references/a.md targets-audit/SKILL.md targets-model.md)
foreach(path ${old} targets-audit/notes.txt mine/SKILL.md ../../../outside/a.txt)
  file(WRITE "${claude}/${path}" "old\n")
endforeach()
string(REPLACE ";" "\n" lines "${old}")
file(WRITE "${claude}/.targets-skills" "${lines}\nmine\n../../CMakeLists.txt\n"
  "../../../outside/a.txt\n..\\..\\..\\outside\\a.txt\n${work}/outside/a.txt\n")
configure()
if(NOT EXISTS "${work}/outside/a.txt")
  message(FATAL_ERROR "A file outside of the folder is gone")
endif()
if(NOT output MATCHES "found One.*found Two")
  message(FATAL_ERROR "The directories of the project were not found: ${output}")
endif()
set(expected ${all} mine/SKILL.md targets-audit/notes.txt)
list(SORT expected)
expect("${claude}" ${expected})
if(IS_DIRECTORY "${claude}/targets-author")
  message(FATAL_ERROR "The empty folder targets-author is still there")
endif()
expect("${source}/.agents/skills" ${all})
expect("${source}/embedded" CMakeLists.txt)

# An edit of the copy is undone, and nothing else is written again.
set(copy "${claude}/targets-cmake/SKILL.md")
set(other "${claude}/targets-cmake/references/errors.md")
file(TOUCH "${copy}")
file(APPEND "${copy}" "edited\n")
file(TIMESTAMP "${other}" before "%s")
file(TIMESTAMP "${claude}/.targets-skills" before_index "%s")
execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
configure()
file(TIMESTAMP "${other}" after "%s")
file(TIMESTAMP "${claude}/.targets-skills" after_index "%s")
file(READ "${copy}" text)
if(text MATCHES "edited" OR NOT before EQUAL after OR NOT before_index EQUAL after_index)
  message(FATAL_ERROR "Expected one file to change: ${before} ${after} ${before_index} ${after_index}")
endif()

# A checkout can be read-only. That matters only when there is something to write, and not to root.
if(UNIX)
  execute_process(COMMAND id -u OUTPUT_VARIABLE user OUTPUT_STRIP_TRAILING_WHITESPACE)
  foreach(text "" "edited")
    file(APPEND "${copy}" "${text}")
    execute_process(COMMAND chmod -R a-w "${source}")
    configure()
    execute_process(COMMAND chmod -R u+w "${source}")
    if(NOT user EQUAL 0 AND ((text AND NOT output MATCHES "is read-only") OR
        (NOT text AND output MATCHES "Warning")))
      message(FATAL_ERROR "With '${text}' added to a read-only skill: ${output}")
    endif()
  endforeach()
endif()

# Another folder, and the function of version 0.15, which writes to the build directory.
file(WRITE "${source}/CMakeLists.txt"
  "${prelude}targets_deploy_skills(DESTINATION tools/skills)\ntargets_deploy_claude_skills()\n")
configure()
expect("${source}/tools/skills" ${all})
expect("${work}/build/.claude/skills" ${all})

# There is no source directory before project().
file(WRITE "${source}/CMakeLists.txt" "cmake_minimum_required(VERSION 3.20)\n
  include(\"${repo}/cmake/Targets.cmake\")\ntargets_deploy_skills()\nproject(Late LANGUAGES NONE)\n")
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${source}" -B "${work}/late"
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
if(result EQUAL 0 OR NOT output MATCHES "call project\\(\\) first")
  message(FATAL_ERROR "Expected an error about project(): ${output}")
endif()

# Deploy the skill for coding agents into a checkout, over one of an earlier version.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
set(repo "${CMAKE_CURRENT_LIST_DIR}/../../..")
set(source "${work}/source")
set(prelude "cmake_minimum_required(VERSION 3.20)\nproject(Skills LANGUAGES NONE)\n
  include(\"${repo}/cmake/Targets.cmake\")\n")

function(configure)
  execute_process(COMMAND "${CMAKE_COMMAND}" -S "${source}" -B "${work}/build" ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${output}")
  endif()
endfunction()

function(expect folder)
  file(GLOB_RECURSE found RELATIVE "${folder}" "${folder}/*")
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
file(WRITE "${source}/CMakeLists.txt" "${prelude}add_subdirectory(embedded)\ntargets_deploy_skills()\n")

# What version 0.15 left behind, a skill of the project, and a list that leads out of the folder.
set(claude "${source}/.claude/skills")
foreach(path targets-author/SKILL.md targets-audit/SKILL.md targets-audit/notes.txt targets-model.md
    mine/SKILL.md)
  file(WRITE "${claude}/${path}" "old\n")
endforeach()
file(WRITE "${claude}/.targets-skills"
  "targets-author/SKILL.md\ntargets-audit/SKILL.md\ntargets-model.md\n../../CMakeLists.txt\n")
configure()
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

# Another folder, and the function of version 0.15, which writes to the build directory.
file(WRITE "${source}/CMakeLists.txt"
  "${prelude}targets_deploy_skills(DESTINATION tools/skills)\ntargets_deploy_claude_skills()\n")
configure()
expect("${source}/tools/skills" ${all})
expect("${work}/build/.claude/skills" ${all})

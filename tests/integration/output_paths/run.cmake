cmake_minimum_required(VERSION 3.20)
get_filename_component(repo "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
unset(ENV{TARGETS_CODEGEN_CACHE_DIR})
string(RANDOM suffix)
set(root "${work}/${suffix}")
set(src "${root}/Project")
file(MAKE_DIRECTORY "${src}")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/CMakeLists.txt" "${CMAKE_CURRENT_LIST_DIR}/generator.cmake"
  DESTINATION "${src}")
file(WRITE "${src}/payload.txt" "payload")

foreach(bin "${root}/Project-Build" "${src}/Build")
  execute_process(COMMAND "${CMAKE_COMMAND}" -S "${src}" -B "${bin}" "-Drepo=${repo}"
    "-DTARGETS_CODEGEN_CACHE_DIR=${bin}/_targets/codegen-cache"
    COMMAND_ERROR_IS_FATAL ANY)
  execute_process(COMMAND "${CMAKE_COMMAND}" --build "${bin}" --config Release --target Blob
    COMMAND_ERROR_IS_FATAL ANY)
  foreach(path .claude/skills/.targets-skills generated/payload_txt.cpp generated/payload_txt.h
      reports/inventory.json result.txt _targets/codegen-cache)
    if(NOT EXISTS "${bin}/${path}")
      message(FATAL_ERROR "Missing build output ${bin}/${path}")
    endif()
  endforeach()
  file(GLOB_RECURSE files RELATIVE "${src}" "${src}/*")
  list(FILTER files EXCLUDE REGEX "^Build/")
  if(NOT files STREQUAL "CMakeLists.txt;generator.cmake;payload.txt")
    message(FATAL_ERROR "Unexpected source files: ${files}")
  endif()
endforeach()

file(MAKE_DIRECTORY "${root}/outside/existing" "${root}/bad-link")
if(CMAKE_HOST_WIN32)
  execute_process(COMMAND cmd.exe /d /c mklink /J jump "..\\outside"
    WORKING_DIRECTORY "${root}/bad-link" COMMAND_ERROR_IS_FATAL ANY)
else()
  file(CREATE_LINK "${root}/outside" "${root}/bad-link/jump" SYMBOLIC)
endif()
foreach(mode inventory output byproduct import resource link)
  execute_process(COMMAND "${CMAKE_COMMAND}" -S "${src}" -B "${root}/bad-${mode}"
    "-Drepo=${repo}" "-Dmode=${mode}" RESULT_VARIABLE result OUTPUT_QUIET ERROR_VARIABLE error)
  if(NOT result OR NOT error MATCHES "CMAKE_BINARY_DIR|relative installation destination")
    message(FATAL_ERROR "Expected an output path error for ${mode}: ${error}")
  endif()
endforeach()
if(EXISTS "${root}/outside/existing/result.json")
  message(FATAL_ERROR "Inventory followed a link outside the build tree")
endif()

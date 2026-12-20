cmake_minimum_required(VERSION 3.20)
project(OutputPaths LANGUAGES NONE)
include("${repo}/cmake/Targets.cmake")

if(mode STREQUAL "link")
  targets_inventory(OUTPUT "jump/existing/result.json")
elseif(mode STREQUAL "inventory")
  targets_inventory(OUTPUT "../escaped.json")
elseif(mode STREQUAL "byproduct")
  targets_codegen(TARGET generate TOOL "${CMAKE_COMMAND}" OUTPUTS here.txt
    BYPRODUCTS "${CMAKE_BINARY_DIR}-other/escaped.txt")
elseif(mode STREQUAL "output")
  targets_codegen(TARGET generate TOOL "${CMAKE_COMMAND}" OUTPUTS ../escaped.txt)
elseif(mode STREQUAL "import")
  targets_configure(BINARY_ROOT ../escaped)
elseif(mode STREQUAL "resource")
  _targets_relative_destination([=[..\escaped]=])
else()
  enable_language(CXX)
  targets_deploy_claude_skills()
  embed_binary(TARGET Blob FILES payload.txt OUTPUT_DIR generated)
  targets_inventory(OUTPUT reports/inventory.json)
  targets_codegen(TARGET generate TOOL "${CMAKE_COMMAND}" CACHEABLE
    INPUTS generator.cmake OUTPUTS result.txt
    ENVIRONMENT "BOUNDARY=${CMAKE_BINARY_DIR}"
    ARGUMENTS -P "${CMAKE_CURRENT_SOURCE_DIR}/generator.cmake")
  add_dependencies(Blob generate)
endif()

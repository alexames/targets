cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
execute_process(COMMAND "${CMAKE_COMMAND}" -G "${generator}" -DCMAKE_BUILD_TYPE=Release "-Drepo=${repo}"
  -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}" COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}" --config Release COMMAND_ERROR_IS_FATAL ANY)
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}" --target targets_audit --config Release
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
# Unused does not include the header of Leaf, and Program none of Unused. Marker has no headers.
if(result OR NOT output MATCHES "Dependencies::Program: Dependencies::Unused[\r\n]"
   OR NOT output MATCHES "Dependencies::Unused: Dependencies::Leaf[\r\n]")
  message(FATAL_ERROR "Which dependencies does nothing need? ${output}")
endif()

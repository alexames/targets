cmake_minimum_required(VERSION 3.20)
foreach(mode POST_BUILD PRE_TEST)
  set(build "${work}/${mode}")
  file(REMOVE_RECURSE "${build}")
  foreach(command
      "-S;${CMAKE_CURRENT_LIST_DIR};-B;${build};-Drepo=${repo};-Dmode=${mode};-DCMAKE_BUILD_TYPE=Release"
      "--build;${build};--config;Release")
    execute_process(COMMAND "${CMAKE_COMMAND}" ${command} RESULT_VARIABLE result
      OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
    if(result)
      message(FATAL_ERROR "${mode}: ${printed}")
    endif()
  endforeach()
  execute_process(COMMAND "${CMAKE_CTEST_COMMAND}" --test-dir "${build}" -C Release -N
    OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT printed MATCHES "Total Tests: 500\n")
    string(REGEX MATCH "Total Tests: [0-9]+" total "${printed}")
    message(SEND_ERROR "${mode}: expected 500 tests, but got '${total}'")
  endif()
endforeach()

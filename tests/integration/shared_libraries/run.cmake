# Programs run the current code of a shared library after an edit that leaves its interface alone,
# and so do the rules whose tool uses it.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/" DESTINATION "${work}/source")
set(build "${work}/build")

function(run)
  execute_process(COMMAND ${ARGN} RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

# Build with a library that gives the answer, and expect it everywhere.
function(check answer cache)
  # Some filesystems and Make tell times apart by the second.
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
  file(WRITE "${work}/source/answer.cpp" "#include \"answer.h\"\nint answer() { return ${answer}; }\n")
  if(NOT EXISTS "${build}/CMakeCache.txt")
    run("${CMAKE_COMMAND}" -S "${work}/source" -B "${build}" "-Drepo=${repo}"
      -DCMAKE_BUILD_TYPE=Release)
  endif()
  run("${CMAKE_COMMAND}" --build "${build}" --config Release)
  if(NOT printed MATCHES "cache ${cache}")
    message(SEND_ERROR "${answer}: expected a cache ${cache}\n${printed}")
  endif()
  file(READ "${build}/cached.txt" cached)
  file(READ "${build}/plain.txt" plain)
  set(answers "${cached} ${plain}")
  file(READ "${build}/programs-Release" programs)
  foreach(program IN LISTS programs)
    run("${program}")
    string(APPEND answers " ${printed}")
  endforeach()
  if(NOT answers STREQUAL "${answer} ${answer} ${answer} ${answer}")
    message(SEND_ERROR "Expected ${answer} four times, but got ${answers}")
  endif()
endfunction()

check(1 miss)
check(2 miss)
# The library is the same as at first, and so is the tool.
check(1 hit)
run("${CMAKE_COMMAND}" --build "${build}" --config Release)
if(printed MATCHES "ninja" AND NOT printed MATCHES "no work to do")
  message(SEND_ERROR "The build does not settle:\n${printed}")
endif()

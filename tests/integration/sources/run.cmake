# Build and run everything in two configurations. MSVC also needs both ways in which CMake keeps
# the format of the debug information. Before 3.25 there is only one, and cl warns (D9025), because the
# directory has a target that is not of this library.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")

function(run)
  execute_process(COMMAND "${CMAKE_COMMAND}" ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0 OR output MATCHES "testing is not enabled"
     OR (CMAKE_VERSION VERSION_GREATER_EQUAL 3.25 AND output MATCHES "D9025"))
    message(FATAL_ERROR "${ARGN}: ${output}")
  endif()
  set(output "${output}" PARENT_SCOPE)
endfunction()

foreach(variant Debug-NEW Release-OLD)
  string(REPLACE "-" ";" variant "${variant}")
  list(POP_FRONT variant config policy)
  set(build "${work}/${config}")
  run(-S "${CMAKE_CURRENT_LIST_DIR}" -B "${build}" "-Drepo=${repo}" -DCMAKE_BUILD_TYPE=${config}
    -DCMAKE_POLICY_DEFAULT_CMP0141=${policy})
  run(--build "${build}" --config ${config} --parallel)
  foreach(program App FullPaths Indirect)
    file(GLOB found "${build}/${program}${CMAKE_EXECUTABLE_SUFFIX}" "${build}/${program}.exe"
      "${build}/${config}/${program}" "${build}/${config}/${program}.exe")
    list(GET found 0 found)
    execute_process(COMMAND "${found}" RESULT_VARIABLE result)
    if(NOT result EQUAL 0)
      message(FATAL_ERROR "${found} returned ${result} in ${config}")
    endif()
  endforeach()
endforeach()

# A test that ctest never hears of is reported, once.
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/forgotten"
  "-Drepo=${repo}" -Dforgotten=ON
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
string(REGEX MATCHALL "testing is not[ \r\n]+enabled in" warnings "${output}")
list(LENGTH warnings count)
if(NOT result EQUAL 0 OR NOT count EQUAL 1)
  message(FATAL_ERROR "${count} warnings about testing: ${output}")
endif()

# Without the property, cl reports that one flag replaces another.
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/old"
  "-Drepo=${repo}" -DCMAKE_BUILD_TYPE=Debug -DCMAKE_POLICY_DEFAULT_CMP0141=OLD
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
if(result EQUAL 0)
  execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}/old" --config Debug --parallel
    --target Second Third RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
endif()
if(NOT result EQUAL 0)
  message(FATAL_ERROR "With the format in the flags: ${output}")
endif()

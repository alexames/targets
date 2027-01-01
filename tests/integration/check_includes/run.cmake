cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
execute_process(COMMAND "${CMAKE_COMMAND}" -G "${generator}" -DCMAKE_BUILD_TYPE=Release "-Drepo=${repo}"
  -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}" COMMAND_ERROR_IS_FATAL ANY)
file(READ "${work}/_targets/inputs-Release.txt" map)
execute_process(COMMAND "${python}" -I -S -B "${repo}/tools/check_inputs.py" "${work}/_targets/inputs-Release.txt"
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
# What each line says: <file> <line> <target> <end of the message>
set(expected
  "mid.h 1 Mid PUBLIC dependency on Core"
  "program.cpp 3 Program private file"
  "program.cpp 4 Program private file"
  "C.cpp 3 C PRIVATE dependency on A"
  "ruled.cpp 2 Ruled PRIVATE dependency on A")
string(REGEX MATCHALL "error: [^\n]*" found "${output}")
list(LENGTH found count)
list(LENGTH expected wanted)
if(NOT count EQUAL wanted OR NOT result)
  message(SEND_ERROR "${count} problems, and not ${wanted}:\n${output}")
endif()
foreach(entry IN LISTS expected)
  string(REGEX MATCH "^([^ ]+) ([0-9]+) ([^ ]+) (.*)$" entry "${entry}")
  if(NOT output MATCHES "${CMAKE_MATCH_1}[(:]${CMAKE_MATCH_2}[):]+ error: ${CMAKE_MATCH_3} includes [^\n]*${CMAKE_MATCH_4}")
    message(SEND_ERROR "This does not appear: ${entry}\n${output}")
  endif()
endforeach()
if(map MATCHES "target=(Foreign|Left)\n")
  message(SEND_ERROR "EXCLUDE does not work.")
endif()

# A rule that lists what it uses compiles.
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}" --target RuledWell --config Release
  OUTPUT_QUIET COMMAND_ERROR_IS_FATAL ANY)

# Without the targets that have problems, it says where it cannot tell.
execute_process(COMMAND "${CMAKE_COMMAND}" -Dscenario=some "${work}" OUTPUT_QUIET COMMAND_ERROR_IS_FATAL ANY)
file(READ "${work}/_targets/inputs-Release.txt" map)
string(REGEX MATCHALL "target=[^\n]*" found "${map}")
if(NOT "${found}" STREQUAL "target=Ruled;target=RuledWell;target=A;target=B;target=Outside")
  message(SEND_ERROR "TARGETS gives ${found}")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}" --target targets_audit --config Release
  RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
if(result OR NOT output MATCHES "shared is an include directory of A, B[.] The check cannot tell")
  message(SEND_ERROR "${output}")
endif()

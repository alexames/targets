# An edit has to reach the program with ccache in between. These are the ones that ccache does not see
# by itself, depending on its version: of a header whose #include stands behind blanks, of a header in
# a precompiled header, and of a C++ module that another file imports.
cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/../cache_environment.cmake")
prepare_cache_test()
set(source "${WORK_DIR}/source")
set(build "${WORK_DIR}/build")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/project/" DESTINATION "${source}")
file(WRITE "${source}/indented.cpp"
  "#if 1\n  #include \"indented.h\"\n#endif\nint main() { return INDENTED; }\n")
file(WRITE "${source}/precompiled.cpp" "int main() { return COMMON; }\n")
file(WRITE "${source}/numbers.cpp" "module numbers;\n")
file(WRITE "${source}/math.cpp" "int add(int a, int b) { return a + b; }\n")
file(WRITE "${source}/imported.cpp" "import numbers;\nint main() { return number; }\n")

function(run)
  execute_process(COMMAND ${ARGV} RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    list(JOIN ARGV " " command)
    message(FATAL_ERROR "${command}: ${result}\n${output}")
  endif()
  set(output "${output}" PARENT_SCOPE)
endfunction()

foreach(number 1 2 3)
  file(WRITE "${source}/indented.h" "#pragma once\n#define INDENTED ${number}\n")
  file(WRITE "${source}/common.h" "#pragma once\n#define COMMON ${number}\n")
  file(WRITE "${source}/numbers.cppm"
    "export module numbers;\nexport inline constexpr int number = ${number};\n")
  if(number EQUAL 1)
    run("${CMAKE_COMMAND}" -G "${TEST_GENERATOR}" "-DCMAKE_MAKE_PROGRAM=${TEST_MAKE_PROGRAM}"
      -DCMAKE_BUILD_TYPE=Release "-Drepo=${repo}" -S "${source}" -B "${build}")
    message(STATUS "${output}")
  endif()
  run("${CMAKE_COMMAND}" --build "${build}")
  file(READ "${build}/programs.txt" programs)
  foreach(program IN LISTS programs)
    file(GLOB path "${build}/${program}" "${build}/${program}.exe")
    execute_process(COMMAND "${path}" RESULT_VARIABLE result)
    if(NOT result EQUAL number)
      message(SEND_ERROR "${program} exits with ${result}. Its sources say ${number}.")
    endif()
  endforeach()
endforeach()

# Everything else still goes through the cache.
run("${cache_program}" --print-stats)
if(NOT output MATCHES "cache_miss[ \t]+[1-9]")
  message(FATAL_ERROR "ccache has no part in this build: ${output}")
endif()

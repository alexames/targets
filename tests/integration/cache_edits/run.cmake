# An edit has to reach the program with a compiler cache in between, whether the object before it came
# from this checkout or from another one. These are the edits that ccache or sccache does not see by
# itself, depending on the version: of a header whose #include stands behind blanks, of a header in a
# precompiled header, of one that had another name before, and of a C++ module that another file imports. A
# path in a string stays that of its own checkout.
#
# CACHE is the program to use, ccache or sccache.
cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/../cache_environment.cmake")
prepare_cache_test(${CACHE})

function(run)
  execute_process(COMMAND ${ARGV} RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    list(JOIN ARGV " " command)
    message(FATAL_ERROR "${command}: ${result}\n${output}")
  endif()
  set(output "${output}" PARENT_SCOPE)
endfunction()

function(count_hits out)
  if(CACHE STREQUAL "ccache")
    run("${cache_program}" --print-stats)
    string(REGEX MATCHALL "(direct|preprocessed)_cache_hit[ \t]+[0-9]+" numbers "${output}")
  else()
    run("${cache_program}" --show-stats)
    string(REGEX MATCH "Cache hits  +[0-9]+" numbers "${output}")
  endif()
  string(REGEX REPLACE "[^0-9;]" "" numbers "${numbers}")
  string(REPLACE ";" "+" numbers "${numbers}")
  math(EXPR hits "${numbers}")
  set(${out} "${hits}" PARENT_SCOPE)
endfunction()

# Build a checkout in which every header has NUMBER, and see what the programs say.
function(build checkout number)
  set(source "${WORK_DIR}/${checkout}/source")
  set(build "${WORK_DIR}/${checkout}/build")
  if(NOT EXISTS "${source}")
    file(COPY "${CMAKE_CURRENT_LIST_DIR}/project/" DESTINATION "${source}")
    file(WRITE "${source}/indented.cpp"
      "#if 1\n  #include \"indented.h\"\n#endif\nint main() { return INDENTED; }\n")
    file(WRITE "${source}/reading.cpp" "#include <fstream>\n#include \"place.h\"\n"
      "int main() { int number = 0; std::ifstream(PLACE \"/number.txt\") >> number; return number; }\n")
    file(WRITE "${source}/precompiled.cpp" "int main() { return COMMON; }\n")
    file(WRITE "${source}/plain.cpp" "#include \"common.h\"\nint main() { return COMMON; }\n")
    file(WRITE "${source}/numbers.cpp" "module numbers;\n")
    file(WRITE "${source}/math.cpp" "int add(int a, int b) { return a + b; }\n")
    file(WRITE "${source}/imported.cpp" "import numbers;\nint main() { return number; }\n")
  endif()
  # The text behind the preprocessor does not tell this name.
  math(EXPR builds "${builds} + 1")
  set(builds ${builds} PARENT_SCOPE)
  file(REMOVE_RECURSE "${source}/renamed")
  file(WRITE "${source}/renamed/name${builds}.h" "#pragma once\ninline int renamed() { return ${number}; }\n")
  file(WRITE "${source}/renamed.cpp" "#include \"renamed/name${builds}.h\"\nint main() { return renamed(); }\n")
  file(WRITE "${source}/number.txt" "${number}\n")
  file(WRITE "${source}/indented.h" "#pragma once\n#define INDENTED ${number}\n")
  file(WRITE "${source}/common.h" "#pragma once\n#define COMMON ${number}\n")
  file(WRITE "${source}/numbers.cppm"
    "export module numbers;\nexport inline constexpr int number = ${number};\n")
  if(NOT EXISTS "${build}")
    run("${CMAKE_COMMAND}" -G "${TEST_GENERATOR}" "-DCMAKE_MAKE_PROGRAM=${TEST_MAKE_PROGRAM}"
      -DCMAKE_BUILD_TYPE=Release "-Drepo=${repo}" "-Dprogram=${cache_program}" -S "${source}"
      -B "${build}")
    message(STATUS "${output}")
  endif()
  run("${CMAKE_COMMAND}" --build "${build}")
  file(READ "${build}/programs.txt" programs)
  foreach(program IN LISTS programs)
    file(GLOB path "${build}/${program}" "${build}/${program}.exe")
    execute_process(COMMAND "${path}" RESULT_VARIABLE result)
    if(NOT result EQUAL number)
      message(SEND_ERROR "${program} of checkout ${checkout} exits with ${result}. Its sources say "
        "${number}.")
    endif()
  endforeach()
  set(output "${output}" PARENT_SCOPE)
endfunction()

set(builds 0)
build(one 1)
build(one 2)
build(one 2)  # with another name for one header
count_hits(before)
file(REMOVE_RECURSE "${WORK_DIR}/one/build")
build(one 2)
count_hits(again)
build(two 2)  # from the entries of the first
count_hits(after)
build(two 3)
build(one 4)

if(NOT again GREATER before)
  message(FATAL_ERROR "A new build directory got nothing from the cache.")
endif()
# Checkouts share entries, unless this program or version cannot do that without mixing up their paths.
run("${cache_program}" --version)
if(output MATCHES "^sccache" OR (CMAKE_HOST_WIN32 AND output MATCHES "ccache version 4[.]1(2[.][2-9]|3)"))
  if(NOT after EQUAL again)
    message(FATAL_ERROR "The second checkout got objects of the first one, which have its paths.")
  endif()
elseif(NOT after GREATER again)
  message(FATAL_ERROR "The second checkout got nothing from the cache.")
endif()
if(CACHE STREQUAL "sccache")
  run("${cache_program}" --stop-server)
endif()

# With REPRODUCIBLE, a clean rebuild gives the same files. So does a build of another copy of the
# sources, wherever the copy and its build folder are, with a compiler cache or without one.
cmake_minimum_required(VERSION 3.20)
if(NOT config)
  set(config RelWithDebInfo)
endif()
file(REMOVE_RECURSE "${work}")
file(WRITE "${work}/external/external.h"
  "#pragma once\ninline const char* external() { return __FILE__; }\n")

function(run)
  execute_process(COMMAND ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0 OR printed MATCHES "warning (D9|LNK)")
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
endfunction()

# Build the copy of the project in sources, and return the files that it makes.
function(build out sources binary cache)
  if(NOT EXISTS "${work}/${sources}")
    file(COPY "${CMAKE_CURRENT_LIST_DIR}/" DESTINATION "${work}/${sources}")
    run("${CMAKE_COMMAND}" -S "${work}/${sources}" -B "${work}/${binary}" "-Drepo=${repo}"
      "-Dexternal=${work}/external" "-Dcache=${cache}" "-DCMAKE_BUILD_TYPE=${config}")
  endif()
  run("${CMAKE_COMMAND}" --build "${work}/${binary}" --config ${config} --clean-first)
  file(READ "${work}/${binary}/files-${config}.txt" files)
  set(${out} "${files}" PARENT_SCOPE)
endfunction()

build(files first first/build OFF)
list(GET files 0 program)
execute_process(COMMAND "${program}" OUTPUT_VARIABLE printed RESULT_VARIABLE result)
string(REPLACE "\\" "/" printed "${printed}")
set(expected
  "([.]/)?library[.]cpp"
  "generated/generated[.]h"
  "made[.]h"
  "([.]/)?build_info[.]h"
  "[^\n]*/external/external[.]h"
  "([.]/)?shared/shared[.]cpp"
  "([.][.]/)?generated/generated[.]h"
  "([.]/)?shared/foreign/foreign[.]h")
list(JOIN expected "\n" expected)
if(NOT printed MATCHES "^${expected}\n$")
  message(SEND_ERROR "The program prints ${printed} (${result})")
endif()
set(kept "")
foreach(file IN LISTS files)
  get_filename_component(copy "${file}" NAME)
  file(COPY "${file}" DESTINATION "${work}/kept")
  list(APPEND kept "${work}/kept/${copy}")
endforeach()

function(compare label)
  foreach(file expected IN ZIP_LISTS ARGN kept)
    execute_process(COMMAND "${CMAKE_COMMAND}" -E compare_files "${expected}" "${file}"
      RESULT_VARIABLE different OUTPUT_QUIET ERROR_QUIET)
    if(different)
      message(SEND_ERROR "${label} makes a different ${file}")
    endif()
  endforeach()
endfunction()

# Archives and linkers write times in seconds.
execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
build(files first first/build OFF)
compare("A clean rebuild" ${files})
build(files second/place second/place/output/deeper OFF)
compare("A deeper folder" ${files})

# The path of the build folder is the beginning of the path of the sources.
build(files beside/engine-src beside/engine OFF)
compare("A folder beside the sources" ${files})

# What else lies there is not part of the build.
file(READ "${work}/first/build/made_with.txt" made_with)
if(made_with MATCHES "^(Ninja|Unix Makefiles)")
  file(WRITE "${work}/first/build.log" "")
  run("${CMAKE_COMMAND}" -S "${work}/first" -B "${work}/first/build")
  execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}/first/build" --config ${config}
    OUTPUT_VARIABLE printed)
  if(printed MATCHES "library[.]cpp")
    message(SEND_ERROR "A file beside the build folder makes it compile again:\n${printed}")
  endif()
endif()

find_program(ccache ccache)
if(ccache AND made_with MATCHES "^(Ninja|Unix Makefiles)")
  set(ENV{CCACHE_DIR} "${work}/cache")
  foreach(place third fourth)
    build(files ${place} ${place}/build REQUIRED)
    compare("The compiler cache in ${place}" ${files})
  endforeach()
endif()

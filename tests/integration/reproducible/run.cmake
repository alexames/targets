# With REPRODUCIBLE, a clean rebuild gives the same files, and so does a build of another copy
# of the sources in another place.
cmake_minimum_required(VERSION 3.20)
set(config RelWithDebInfo)
file(REMOVE_RECURSE "${work}")

function(run)
  execute_process(COMMAND ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0 OR printed MATCHES "warning (D9|LNK)")
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
endfunction()

# Build the copy of the project in dir, and return the files that it makes.
function(build dir out)
  if(NOT EXISTS "${dir}")
    file(COPY "${CMAKE_CURRENT_LIST_DIR}/" DESTINATION "${dir}")
    run("${CMAKE_COMMAND}" -S "${dir}" -B "${dir}/${name}" "-Drepo=${repo}"
      "-DCMAKE_BUILD_TYPE=${config}")
  endif()
  run("${CMAKE_COMMAND}" --build "${dir}/${name}" --config ${config} --clean-first)
  file(READ "${dir}/${name}/files-${config}.txt" files)
  set(${out} "${files}" PARENT_SCOPE)
endfunction()

set(name build)
build("${work}/first" files)
list(GET files 0 program)
execute_process(COMMAND "${program}" OUTPUT_VARIABLE printed RESULT_VARIABLE result)
string(REPLACE "\\" "/" printed "${printed}")
# CMake 3.20 includes files of the build tree by relative paths, which are the same everywhere.
if(NOT printed MATCHES "^(./)?library.cpp\n((./)?_build/)?generated/generated.h\n$")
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
build("${work}/first" files)
compare("A clean rebuild" ${files})
set(name output)
build("${work}/second/place" files)
compare("Another folder" ${files})

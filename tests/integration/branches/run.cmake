# Switch between two versions of a project in one build directory. After each build, the files are
# those of the version that is there.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")

function(run)
  execute_process(COMMAND ${ARGN} RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

foreach(version first second first first second first)
  # Some filesystems and Make tell times apart by the second.
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}" "-Drepo=${repo}" -Dversion=${version}
    -DCMAKE_BUILD_TYPE=Release)
  run("${CMAKE_COMMAND}" --build "${work}" --config Release)
  foreach(name one.txt folder/a.txt named/a.txt whole/a.txt extended/a.txt inner/deep/a.txt)
    file(READ "${work}/${name}" text)
    if(NOT text STREQUAL version)
      message(SEND_ERROR "${name} says '${text}' in the ${version} version")
    endif()
  endforeach()
  file(READ "${work}/runs.txt" runs)
  if(NOT runs STREQUAL "first")
    message(SEND_ERROR "The tool of a rule without a change has run again: ${runs}")
  endif()
endforeach()

# The last version comes to rest, also when CMake runs again. MSBuild does not notice what is in a
# folder for temporary files, where this can be.
file(STRINGS "${work}/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:")
foreach(step build configure)
  if(step STREQUAL "configure")
    execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
    run("${CMAKE_COMMAND}" "${work}")
  endif()
  run("${CMAKE_COMMAND}" --build "${work}" --config Release)
  if(printed MATCHES "Generating" AND NOT "${generator} ${work}" MATCHES "Visual Studio.*/AppData/")
    message(SEND_ERROR "A build without a change makes something (${step}): ${printed}")
  endif()
endforeach()

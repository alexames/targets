# Use Targets from a checkout with add_subdirectory() and FetchContent, from several directories
# that load it by themselves, and from an installation.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")

function(run)
  execute_process(COMMAND ${ARGV} RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    list(JOIN ARGV " " command)
    message(FATAL_ERROR "${command}\n${output}")
  endif()
endfunction()

run("${CMAKE_COMMAND}" -S "${repo}" -B "${work}/targets" -DTARGETS_BUILD_EXAMPLES=OFF
  -DTARGETS_BUILD_TESTS=OFF)
run("${CMAKE_COMMAND}" --install "${work}/targets" --config Release --prefix "${work}/prefix")
include("${repo}/cmake/TargetsVersion.cmake")
# A project gets this version or a later one with the same major number.
string(REGEX MATCH "^([0-9]+)[.]([0-9]+)" version "${TARGETS_VERSION}")
math(EXPR major "${CMAKE_MATCH_1}+1")
math(EXPR minor "${CMAKE_MATCH_2}+1")
set(refused "${CMAKE_MATCH_1}.${minor}\\;${major}.0")
set(version "${CMAKE_MATCH_1}.0")

file(COPY "${repo}/cmake" "${repo}/tools" "${repo}/CMakeLists.txt" DESTINATION "${work}/copy")
foreach(mode subdirectory fetch siblings installed)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/${mode}" -Dmode=${mode}
    "-Drepo=${repo}" "-DCMAKE_PREFIX_PATH=${work}/prefix" -Dversion=${version} "-Drefused=${refused}"
    "-Dfirst=${repo}" "-Dsecond=${repo}")
endforeach()

foreach(direct ON OFF)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/nested_${direct}" -Dmode=nested
    "-Drepo=${repo}" "-Dfirst=${repo}" "-Dsecond=${work}/copy" -Ddirect=${direct})
endforeach()

# Two versions in one build do not work.
file(COPY "${work}/copy/" DESTINATION "${work}/later")
file(WRITE "${work}/later/cmake/TargetsVersion.cmake" "set(TARGETS_VERSION 99.0.0)\n")
file(WRITE "${work}/older/cmake/Targets.cmake" "set(TARGETS_INCLUDED TRUE)
function(_targets_install_target)
endfunction()
function(cpp_library keyword name)
  add_library(\"\${name}\" INTERFACE)
  target_compile_definitions(\"\${name}\" INTERFACE CHOSEN)
endfunction()\n")
foreach(pair "${repo}|${work}/later" "${repo}|${work}/older" "${work}/older|${repo}")
  string(REPLACE "|" ";" pair "${pair}")
  list(GET pair 0 first)
  list(GET pair 1 second)
  foreach(mode "siblings;OFF" "nested;OFF" "nested;ON")
    list(POP_BACK mode direct)
    if(mode STREQUAL "nested" AND second MATCHES "older")
      continue()  # It does not look at what is there already.
    endif()
    file(REMOVE_RECURSE "${work}/mixed")
    execute_process(COMMAND "${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}/mixed"
      -Dmode=${mode} "-Drepo=${repo}" "-Dfirst=${first}" "-Dsecond=${second}" -Ddirect=${direct}
      RESULT_VARIABLE result OUTPUT_QUIET ERROR_VARIABLE printed)
    string(REGEX REPLACE "[ \n]+" " " printed "${printed}")
    if(result EQUAL 0 OR NOT printed MATCHES "loads two versions of Targets: [^ ]+ from [^,]+, and ([^ ]+ from|an older one)")
      message(FATAL_ERROR
        "${first} and ${second} in one build, ${mode} ${direct}: ${result}\n${printed}")
    endif()
    if(second MATCHES "later" AND NOT printed MATCHES "99[.]0[.]0 from ${second}/cmake[.]")
      message(FATAL_ERROR "The message does not name ${second}: ${printed}")
    endif()
  endforeach()
endforeach()

# The project installs its own files, and none of Targets.
run("${CMAKE_COMMAND}" --install "${work}/subdirectory" --config Release --prefix "${work}/out")
file(GLOB_RECURSE files RELATIVE "${work}/out" "${work}/out/*")
if(NOT files STREQUAL "mine.txt")
  message(FATAL_ERROR "Expected only mine.txt, but installed ${files}")
endif()

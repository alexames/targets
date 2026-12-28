cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
set(source "${work}/source")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/" "${CMAKE_CURRENT_LIST_DIR}/../genrule/include.py"
  DESTINATION "${source}")
set(names 0 off N TOOL INPUTS ENVIRONMENT)
foreach(name IN LISTS names)
  file(WRITE "${source}/${name}" "${name}")
endforeach()
file(WRITE "${source}/other/in.txt" "in")
file(WRITE "${source}/pages.txt" "")
file(WRITE "${source}/found.txt" "include part.txt\n")
file(WRITE "${source}/part.txt" "part")

function(run)
  execute_process(COMMAND ${ARGN} RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

# Build, and check which files the build system wants to make. It can want more than one needs, but
# then the next build has to be quiet.
function(build expected)
  # Some filesystems and Make tell times apart by the second.
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
  run("${CMAKE_COMMAND}" --build "${build}" ${ARGN})
  string(REGEX MATCHALL "Generating [^ \r\n]+" made "${printed}")
  list(TRANSFORM made REPLACE "^Generating " "")
  list(SORT made)
  if(NOT expected STREQUAL "any" AND NOT "${made}" STREQUAL "${expected}")
    message(SEND_ERROR "${build} ${ARGN}: made '${made}', expected '${expected}'")
  endif()
  # MSBuild does not notice the results in a folder for temporary files, where this one can be.
  if(NOT "${made}" STREQUAL "" AND NOT generator MATCHES "Visual Studio")
    run("${CMAKE_COMMAND}" --build "${build}" ${ARGN})
    if(printed MATCHES "Generating")
      message(SEND_ERROR "${build} ${ARGN}: no change, but the build made something: ${printed}")
    endif()
  endif()
endfunction()

function(expect path content)
  file(READ "${build}/${path}" actual)
  if(NOT actual STREQUAL content)
    message(SEND_ERROR "${build}/${path} is '${actual}', expected '${content}'")
  endif()
endfunction()

set(build "${work}/build")
run("${CMAKE_COMMAND}" -S "${source}" -B "${build}" "-Drepo=${repo}" -DCMAKE_BUILD_TYPE=Release)
file(STRINGS "${build}/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:")
build("by_script.txt;made.py" --config Release --target ByScript)
expect(by_script.txt "a script")
build(any --config Release --parallel)
expect(by_program.txt "a program")
foreach(name IN ITEMS 0 off N TOOL)
  expect("names/${name} ${name}.txt" "${name}")
endforeach()
file(READ "${build}/main-Release" program)
run("${program}")
if(NOT printed STREQUAL "0oNTIE")
  message(SEND_ERROR "The program printed '${printed}'")
endif()
expect(values.txt [=[
's/[/(/'
'a]'
'C:\\folder\\'
'cc -c $< -o x'
'a > b'
'last'
'[\\'
'C:/Program Files (x86)'
'$<'
]=])
expect(in_folder.txt "in")
expect(listed.txt "")
expect(found.txt "part\n")

# The folder stays empty, gets a file and loses it.
foreach(words IN ITEMS " " "one" " ")
  file(WRITE "${source}/pages.txt" "${words}")
  build(any --config Release)
  string(STRIP "${words}" words)
  expect(listed.txt "${words}")
endforeach()
# The tool reads a file no longer. That one changes, and goes away.
file(WRITE "${source}/found.txt" "nothing\n")
build(any --config Release)
expect(found.txt "nothing\n")
file(WRITE "${source}/part.txt" "other")
build(any --config Release)
if(NOT generator MATCHES "Makefiles")  # CMake 3.28 keeps that file in the rules for Make.
  file(REMOVE "${source}/part.txt")
  build(any --config Release)
endif()
expect(found.txt "nothing\n")

# What a configuration has written last can be in the way of another one.
function(switch)
  foreach(config Debug Release Debug Release)
    run("${CMAKE_COMMAND}" --build "${build}" --config ${config})
    foreach(path ${config}/mixed.txt mixed/file.txt shared.txt shared/file.txt)
      expect(${path} ${config})
    endforeach()
  endforeach()
endfunction()
file(STRINGS "${build}/CMakeCache.txt" several REGEX "^CMAKE_CONFIGURATION_TYPES:")
if(several)
  switch()
endif()
if(NOT generator MATCHES "Ninja")
  return()
endif()
set(build "${work}/several")
run("${CMAKE_COMMAND}" -S "${source}" -B "${build}" "-Drepo=${repo}" -G "Ninja Multi-Config")
build(any --config Release)
switch()
set(build "${work}/cross")
run("${CMAKE_COMMAND}" -S "${source}" -B "${build}" "-Drepo=${repo}" -Dcross=ON
  -G "Ninja Multi-Config" -DCMAKE_CROSS_CONFIGS=all -DCMAKE_DEFAULT_CONFIGS=all)
build(both.txt)  # All of them
build(any --config Release --target Both:Debug)
expect(both.txt always)
expect(both/file.txt always)

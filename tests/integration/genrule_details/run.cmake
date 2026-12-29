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
file(WRITE "${source}/library.cpp" "int library() { return 1; }\n")

function(write_tool word)
  if(CMAKE_HOST_WIN32)
    file(WRITE "${source}/tool.cmd" "@echo ${word}> %1\n")
  else()
    file(WRITE "${source}/tool.sh" "#!/bin/sh\necho ${word} > \"$1\"\n")
    file(CHMOD "${source}/tool.sh" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  endif()
endfunction()
write_tool(first)

function(run)
  execute_process(COMMAND ${ARGN} RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

# Some filesystems and Make tell times apart by the second.
function(pause)
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
endfunction()

# Build, and check which files the build system wants to make. It can want more than one needs, but
# then the next build has to be quiet. MSBuild does not notice what is in a folder for temporary
# files, where this one can be, so it makes everything again there.
function(build expected)
  pause()
  run("${CMAKE_COMMAND}" --build "${build}" ${ARGN})
  string(REGEX MATCHALL "Generating [^ \r\n]+" made "${printed}")
  list(TRANSFORM made REPLACE "^Generating " "")
  list(SORT made)
  pause()  # What follows can change an input.
  if("${generator} ${work}" MATCHES "Visual Studio.*/AppData/")
    return()
  endif()
  if(NOT expected STREQUAL "any" AND NOT "${made}" STREQUAL "${expected}")
    message(SEND_ERROR "${build} ${ARGN}: made '${made}', expected '${expected}'")
  endif()
  if(NOT "${made}" STREQUAL "")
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
run("${CMAKE_COMMAND}" -S "${source}" -B "${build}" "-Drepo=${repo}" -DCMAKE_BUILD_TYPE=Release
  -Dword=first)
file(STRINGS "${build}/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:")
build("by_script.txt;made.py" --config Release --target ByScript)
expect(by_script.txt "a script")
build("from_build.txt;report.txt" --config Release --target FromBuild)
expect(from_build.txt "")
build("description.txt;from_property.h" --config Release --target FromProperty)
expect(from_property.h "in")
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
expect(filtered.txt "'a.h'\n'b.h'\n'<b>'\n'a.c'\n'[]'\n")
expect(from_library.txt off)
expect(from_glob.txt right)
expect(in_folder.txt "in")
expect(listed.txt "")
expect(found.txt "part\n")

file(WRITE "${source}/0" "O")
set(changed _embed_binary/Embedded/_0.cpp _embed_binary/EmbeddedAgain/_0_0_txt.cpp again/0 names/0)
build("${changed}" --config Release)

expect(worded.txt "'first'\n'first'\n")
run("${CMAKE_COMMAND}" -Dword=second "${build}")
build("from_glob.txt;worded.txt" --config Release)  # CMake wrote the input of the first one again.
expect(worded.txt "'second'\n'second'\n")
expect(by_path.txt "first\n")
write_tool(second)
build(by_path.txt --config Release)
expect(by_path.txt "second\n")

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
foreach(change changes goes_away)
  if(change STREQUAL "changes")
    file(WRITE "${source}/part.txt" "other")
  else()
    file(REMOVE "${source}/part.txt")
  endif()
  if(generator MATCHES "Makefiles")
    # CMake 3.28 keeps that file in the rules for Make, which starts the command in every build then.
    pause()
    run("${CMAKE_COMMAND}" --build "${build}" --config Release)
    pause()
  else()
    build(any --config Release)
  endif()
  expect(found.txt "nothing\n")
endforeach()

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
build("both.txt;folder")  # All of them
build(any --config Release --target Both:Debug)
expect(both.txt always)
expect(both/file.txt always)

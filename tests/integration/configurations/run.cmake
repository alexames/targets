# Several configurations, or several build trees, can put a program and its data into one folder. After
# each build, the data is that of this build.
cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
set(source "${work}/source")
set(bin "${work}/bin")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/" DESTINATION "${source}")

function(run)
  execute_process(COMMAND ${ARGN} WORKING_DIRECTORY "${source}" RESULT_VARIABLE result
    OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

# The files of an archive can all have one time. These have one size, too.
set(level_Debug easy)
set(level_Release hard)
foreach(config Debug Release)
  file(WRITE "${source}/${config}/level.txt" "${level_${config}}")
endforeach()
run("${CMAKE_COMMAND}" -E tar cf levels.tar "--mtime=2020-01-01 00:00:00 UTC" Debug Release)
file(REMOVE_RECURSE "${source}/Debug" "${source}/Release")
run("${CMAKE_COMMAND}" -E tar xf levels.tar)

function(build tree config)
  # Some filesystems and Make tell times apart by the second.
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
  run("${CMAKE_COMMAND}" --build "${work}/${tree}" --config ${config})
  foreach(pair "level.txt=${level_${config}}" "maps/name.txt=${config}" "tree.txt=${tree}")
    string(REGEX MATCH "^[^=]*" name "${pair}")
    file(READ "${folder}/${name}" text)
    if(NOT "${name}=${text}" STREQUAL "${pair}")
      message(SEND_ERROR "After building ${config} in ${tree}, ${name} says ${text}")
    endif()
  endforeach()
  set(printed "${printed}" PARENT_SCOPE)
  check_own(${tree} ${config})
endfunction()

# Look at the program whose files are different in each configuration.
set(own_Debug "Debug Debug debugging")
set(own_Release "Release Release table")
set(joined_Debug "severalhardeasythere")
set(joined_Release "hard")
function(check_own tree config)
  set(place "${work}/${tree}/own/${config}")
  run("${place}/Own")
  if(NOT printed STREQUAL "${own_${config}}")
    message(SEND_ERROR "${place}/Own printed '${printed}'")
  endif()
  file(REMOVE_RECURSE "${work}/package")
  run("${CMAKE_COMMAND}" --install "${work}/${tree}" --config ${config} --prefix "${work}/package")
  set(shared "${work}/package/share/Configurations")
  foreach(path "${place}/more/notes" "${work}/package/bin/more/notes" "${shared}/more/notes"
      "${shared}/a.txt" "${shared}/b.txt" "${shared}/alone.txt")
    if((config STREQUAL "Debug" AND NOT EXISTS "${path}") OR (config STREQUAL "Release" AND EXISTS "${path}"))
      message(SEND_ERROR "${tree} treats ${path} as if ${config} were another configuration.")
    endif()
  endforeach()
  file(READ "${shared}/joined/${config}.txt" text)
  if(NOT text STREQUAL "${joined_${config}}")
    message(SEND_ERROR "joined/${config}.txt of ${tree} says ${text}")
  endif()
endfunction()

# One build tree
set(folder "${work}/one/bin")
foreach(config Debug Release Debug Release)
  run("${CMAKE_COMMAND}" -S . -B "${work}/one" "-Drepo=${repo}" "-Dbin=${folder}" -Dtree=one
    -DCMAKE_BUILD_TYPE=${config})
  build(one ${config})
endforeach()
file(STRINGS "${work}/one/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:")
if(NOT generator MATCHES "Visual Studio|Xcode|Multi-Config")
  build(one Release)
  if(printed MATCHES "Copying|Generating")
    message(SEND_ERROR "A build without a change does not come to rest: ${printed}")
  endif()
endif()

# Two build trees
set(folder "${work}/bin")
foreach(pair "first;Debug" "second;Release")
  list(GET pair 0 tree)
  list(GET pair 1 config)
  run("${CMAKE_COMMAND}" -S . -B "${work}/${tree}" "-Drepo=${repo}" "-Dbin=${folder}" -Dtree=${tree}
    -DCMAKE_BUILD_TYPE=${config})
endforeach()
foreach(again 1 2)
  build(first Debug)
  build(second Release)
endforeach()

# All configurations in one build
if(generator MATCHES "Ninja")
  run("${CMAKE_COMMAND}" -S . -B "${work}/cross" "-Drepo=${repo}" "-Dbin=${work}/cross/bin/$<CONFIG>"
    -G "Ninja Multi-Config" -DCMAKE_CROSS_CONFIGS=all -DCMAKE_DEFAULT_CONFIGS=all
    "-DCMAKE_CONFIGURATION_TYPES=Debug\;Release")
  run("${CMAKE_COMMAND}" --build "${work}/cross")
  foreach(config Debug Release)
    check_own(cross ${config})
  endforeach()
endif()

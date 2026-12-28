# Install the project in each of its ways, compare the files with what belongs there, run the
# programs from another place and build a project that uses the package.
cmake_minimum_required(VERSION 3.20)
set(root "${work}")
set(build "${root}/build")
file(REMOVE_RECURSE "${root}")

function(run)
  execute_process(COMMAND ${ARGV} RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    list(JOIN ARGV " " command)
    message(FATAL_ERROR "${command}\n${output}")
  endif()
endfunction()

# The names that a platform gives to what a target builds.
if(CMAKE_HOST_WIN32)
  set(app bin/App.exe)
  set(viewer bin/Viewer.exe)
  set(packer tools/Packer.exe tools/gluer.exe)
  set(core lib/Core.lib)
  set(math bin/Math.dll lib/Math.lib)
  set(secret bin/Secret.dll)
  set(plugin lib/plugins/Plugin.dll)
  # A program looks for DLLs in its own folder.
  set(tool_libraries tools/Math.dll tools/Secret.dll tools/glue.dll bin/glue.dll)
  set(system share/extra/system.txt)
else()
  set(suffix .so)
  if(CMAKE_HOST_APPLE)
    set(suffix .dylib)
  endif()
  set(app bin/App)
  set(viewer bin/Viewer)
  set(packer tools/Packer tools/gluer)
  set(core lib/libCore.a)
  set(math lib/libMath${suffix})
  set(secret lib/libSecret${suffix})
  set(plugin lib/plugins/libPlugin${suffix})
  set(tool_libraries lib/libglue${suffix})
  set(system share/unix/system.txt)
endif()
if(CMAKE_VERSION VERSION_LESS 3.21)
  # Without a search for the libraries of other projects, the system has to find them.
  list(FILTER tool_libraries EXCLUDE REGEX glue)
  set(ENV{LD_LIBRARY_PATH} "${root}/glued/lib")
endif()
set(basic ${app} bin/greeting.txt bin/sines.txt bin/tables/de.txt bin/tables/en.txt
  ${core} ${math} ${secret} include/core/core.h include/core/count.h include/math/math.h
  include/math_export.h include/traits/traits.h lib/cmake/Engine/EngineConfig.cmake
  lib/cmake/Engine/EngineConfigVersion.cmake lib/cmake/Engine/EngineTargets-release.cmake
  lib/cmake/Engine/EngineTargets.cmake)
set(runtime ${app} ${viewer} ${packer} ${secret} ${plugin} ${tool_libraries} ${system}
  bin/greeting.txt bin/run.sh bin/sines.txt bin/tables/de.txt bin/tables/en.txt
  share/Engine/LICENSE share/Engine/README share/Engine/news.txt
  share/extra/assets/a.png share/extra/assets/deep/b.png
  share/extra/notes/traits.txt share/extra/pages/deep/page.txt share/extra/pages/index.txt
  share/extra/tables/de.txt share/extra/tables/en.txt
  share/template/deep/part.txt share/template/main.txt)

function(expect title prefix)
  file(GLOB_RECURSE found LIST_DIRECTORIES FALSE RELATIVE "${prefix}" "${prefix}/*")
  set(wanted ${ARGN})
  list(REMOVE_DUPLICATES wanted)
  # Which parts the runtime library of a compiler has depends on its version.
  set(compiler ${found})
  list(FILTER compiler INCLUDE REGEX "/(msvcp|vcruntime|concrt|vcomp)[0-9][^/]*[.]dll$")
  if(compiler)
    list(REMOVE_ITEM found ${compiler})
  endif()
  set(compiler "${compiler}" PARENT_SCOPE)
  set(missing ${wanted})
  list(REMOVE_ITEM missing ${found})
  set(surplus ${found})
  list(REMOVE_ITEM surplus ${wanted})
  if(missing OR surplus)
    message(FATAL_ERROR "${title}: missing: ${missing}\nnot expected: ${surplus}")
  endif()
endfunction()

run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}/external/glue" -B "${root}/glue"
  -DCMAKE_BUILD_TYPE=Release)
run("${CMAKE_COMMAND}" --build "${root}/glue" --config Release)
run("${CMAKE_COMMAND}" --install "${root}/glue" --config Release --prefix "${root}/glued")

set(packages "${root}/glued" "${CMAKE_CURRENT_LIST_DIR}/external")
function(install mode version)
  set(CMAKE_PREFIX_PATH ${packages} "${CMAKE_CURRENT_LIST_DIR}/private")
  list(JOIN CMAKE_PREFIX_PATH "\\;" paths)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${build}" "-Drepo=${repo}"
    -Dmode=${mode} -Dversion=${version} -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_LIBDIR=lib
    "-DCMAKE_PREFIX_PATH=${paths}")
  run("${CMAKE_COMMAND}" --build "${build}" --config Release)
  run("${CMAKE_COMMAND}" --install "${build}" --config Release --prefix "${root}/${mode}")
endfunction()

# Build and run a project that finds the package below prefix. It knows nothing of the package
# that only a private part of a shared library uses.
function(consume prefix wanted)
  set(paths ${packages} "${prefix}")
  list(JOIN paths "\\;" paths)
  list(JOIN ARGN "\\;" refused)
  run("${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}/consumer" -B "${root}/consumer"
    -UEngine_DIR "-DCMAKE_PREFIX_PATH=${paths}" "-Dwanted=${wanted}" "-Drefused=${refused}"
    -DCMAKE_BUILD_TYPE=Release)
  run("${CMAKE_COMMAND}" --build "${root}/consumer" --config Release)
  file(READ "${root}/consumer/program-Release" program)
  # find_package() looks at PATH, too, so the next call must not see this one.
  set(path "$ENV{PATH}")
  if(CMAKE_HOST_WIN32)
    set(ENV{PATH} "${prefix}/bin;${path}")
  endif()
  run("${program}")
  set(ENV{PATH} "${path}")
endfunction()

function(start prefix program)
  get_filename_component(folder "${prefix}/${program}" DIRECTORY)
  execute_process(COMMAND "${prefix}/${program}" WORKING_DIRECTORY "${folder}" RESULT_VARIABLE result)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${prefix}/${program} does not run where it is installed: ${result}")
  endif()
endfunction()

# INSTALL gives the same files as a targets_package() call with these targets.
install(simple 0.5.1)
expect("simple" "${root}/simple" ${basic})
install(short 0.5.1)
expect("short" "${root}/short" ${basic})
foreach(file EngineConfig EngineConfigVersion EngineTargets EngineTargets-release)
  file(READ "${root}/simple/lib/cmake/Engine/${file}.cmake" one)
  file(READ "${root}/short/lib/cmake/Engine/${file}.cmake" other)
  # INSTALL keeps the names of an older version, too.
  string(REGEX REPLACE "if[(]NOT TARGET [^\n]+\n  add_library[(][^\n]+ ALIAS [^\n]+\nendif[(][)]\n" ""
    other "${other}")
  if(NOT one STREQUAL other)
    message(FATAL_ERROR "${file}.cmake differs:\n${one}\n${other}")
  endif()
endforeach()
file(RENAME "${root}/short" "${root}/moved")
start("${root}/moved" ${app})
consume("${root}/moved" 0.5.0 0.4 0.6 1.0)

install(full 1.3.0)
expect("full" "${root}/full" ${basic} ${runtime} share/extra/notes/api.txt)
run("${CMAKE_COMMAND}" --install "${build}" --config Release --prefix "${root}/runtime"
  --component Runtime)
if(CMAKE_HOST_WIN32)
  list(APPEND runtime bin/Math.dll)
else()
  list(APPEND runtime ${math})
endif()
expect("runtime" "${root}/runtime" ${runtime})
# Windows comes without the runtime library of MSVC, so RUNTIME_DEPENDENCIES AUTO adds it.
file(STRINGS "${build}/CMakeCache.txt" msvc REGEX "^CMAKE_LINKER:.*[/\\]link[.]exe$")
if(msvc AND NOT compiler MATCHES "bin/vcruntime")
  message(FATAL_ERROR "The package has no runtime library: ${compiler}")
endif()
file(RENAME "${root}/runtime" "${root}/moved-runtime")
foreach(program IN LISTS app viewer packer)
  start("${root}/moved-runtime" ${program})
endforeach()
consume("${root}/full" 1.2 0.5 1.4 2.0)

run("${CMAKE_CPACK_COMMAND}" -C Release -B "${root}/archive" --config "${build}/CPackConfig.cmake")
file(GLOB archive "${root}/archive/Engine-1.3.0-*.zip")
file(ARCHIVE_EXTRACT INPUT "${archive}" DESTINATION "${root}/unpacked")
expect("archive" "${root}/unpacked" ${basic} ${runtime} share/extra/notes/api.txt)

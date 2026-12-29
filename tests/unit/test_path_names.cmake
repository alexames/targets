# Unit tests for the names that REPRODUCIBLE gives to the paths in objects and programs. A file must
# have one name, wherever the source and the build tree are, and however a compiler cache spells its
# path.
# Run via: cmake -Dwork=<empty folder> -P test_path_names.cmake
cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/core/project.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/core/toolchain_hygiene.cmake")

set(root "")
if(CMAKE_HOST_WIN32)
  set(root "C:")
endif()

# Check the names in a layout. The compiler runs in WORK, and each FILES entry is <path>=<name>.
# A cache makes the paths below BASE relative to WORK.
function(check)
  cmake_parse_arguments(PARSE_ARGV 0 c "" "SOURCE;BUILD;WORK;BASE" "FILES")
  set(CMAKE_SOURCE_DIR "${c_SOURCE}")
  set(CMAKE_BINARY_DIR "${c_BUILD}")
  if(NOT c_WORK)
    set(c_WORK "${c_BUILD}")
  endif()
  _targets_path_names(names "${c_WORK}")
  foreach(file IN LISTS c_FILES)
    string(REGEX MATCH "^(.*)=(.*)$" match "${file}")
    set(path "${CMAKE_MATCH_1}")
    set(expected "${CMAKE_MATCH_2}")
    set(spellings "${path}")
    cmake_path(IS_PREFIX c_BASE "${path}" cached)
    if(cached)
      file(RELATIVE_PATH relative "${c_WORK}" "${path}")
      list(APPEND spellings "${relative}")
      if(NOT relative MATCHES "^[.][.]/|:" AND NOT expected MATCHES "^[.]/")
        list(APPEND spellings "./${relative}")
      endif()
    endif()
    foreach(spelling IN LISTS spellings)
      _targets_name_path(name "${spelling}" "${names}")
      if(NOT name STREQUAL expected)
        message(SEND_ERROR "${c_SOURCE} built in ${c_BUILD}: ${spelling} gets the name ${name}, "
          "not ${expected}. The names are ${names}")
      endif()
    endforeach()
    # GCC replaces the beginning of the new name again for the line numbers.
    if(expected MATCHES "^[.]/(.*)$")
      set(short "${CMAKE_MATCH_1}")
      _targets_name_path(name "${expected}" "${names}")
      if(NOT name STREQUAL short)
        message(SEND_ERROR "${c_SOURCE} built in ${c_BUILD}: ${expected} becomes ${name}. The names "
          "are ${names}")
      endif()
    endif()
  endforeach()
endfunction()

set(w "${root}/w")
check(SOURCE ${w}/p BUILD ${w}/p/build BASE ${w}/p FILES
  ${w}/p/main.cpp=./main.cpp ${w}/p/src/a.cpp=./src/a.cpp ${w}/p/build/main.cpp=main.cpp
  ${w}/p/build/gen/a.h=gen/a.h ${w}/p/build_info.h=./build_info.h ${w}/p/builder/a.h=./builder/a.h
  ${w}/p-deps/a.h=${w}/p-deps/a.h ${w}/ext/a.h=${w}/ext/a.h)
check(SOURCE ${w}/p BUILD ${w}/p/out/x/debug BASE ${w}/p FILES
  ${w}/p/src/a.cpp=./src/a.cpp ${w}/p/out/x/debug/gen/a.h=gen/a.h ${w}/p/out/a.h=./out/a.h
  ${w}/p/out/x/a.h=./out/x/a.h ${w}/p/out/x/debugger/a.h=./out/x/debugger/a.h)
# A directory beside the source tree, whose name can begin like that of the other.
foreach(pair p=p-build p-src=p p=build)
  string(REPLACE "=" ";" pair "${pair}")
  list(GET pair 0 source)
  list(GET pair 1 build)
  check(SOURCE ${w}/${source} BUILD ${w}/${build} BASE ${w} FILES
    ${w}/${source}/src/a.cpp=./src/a.cpp ${w}/${build}/gen/a.h=gen/a.h
    ${w}/${source}-deps/a.h=../${source}-deps/a.h ${w}/ext/a.h=../ext/a.h ${root}/x/a.h=${root}/x/a.h)
endforeach()
check(SOURCE ${w}/q/p BUILD ${w}/r/s/b BASE ${w} FILES
  ${w}/q/p/src/a.cpp=./src/a.cpp ${w}/r/s/b/gen/a.h=gen/a.h ${w}/r/s/a.h=../a.h
  ${w}/r/a.h=../../a.h ${w}/q/a.h=../../../q/a.h ${w}/q/p-deps/a.h=../../../q/p-deps/a.h)
# Sources in the build tree, and a build in the source tree.
check(SOURCE ${w}/b/src BUILD ${w}/b BASE ${w}/b FILES
  ${w}/b/src/a.cpp=./a.cpp ${w}/b/src/src/a.cpp=./src/a.cpp ${w}/b/gen/a.h=gen/a.h
  ${w}/b/src-deps/a.h=src-deps/a.h)
check(SOURCE ${w}/p BUILD ${w}/p BASE ${w}/p FILES ${w}/p/src/a.cpp=src/a.cpp ${w}/p/a.h=a.h)
# The compilers of Makefiles run in the directory of the target.
check(SOURCE ${w}/p BUILD ${w}/p/build WORK ${w}/p/build/src/core BASE ${w}/p FILES
  ${w}/p/src/core/a.cpp=./src/core/a.cpp ${w}/p/build/src/core/a.h=a.h ${w}/p/build/a.h=../../a.h
  ${w}/p/build/src/gen/a.h=../gen/a.h ${w}/p/build_info.h=./build_info.h)
# The project can choose the directory for the cache.
set(_targets_${w}/p/build_CACHE_BASE_DIR ${w})
check(SOURCE ${w}/p BUILD ${w}/p/build BASE ${w} FILES
  ${w}/p/src/a.cpp=./src/a.cpp ${w}/p/build/gen/a.h=gen/a.h ${w}/ext/a.h=../../ext/a.h
  ${w}/p-deps/a.h=../../p-deps/a.h)
unset(_targets_${w}/p/build_CACHE_BASE_DIR)
if(CMAKE_HOST_WIN32)
  check(SOURCE Q:/ BUILD Q:/b BASE Q:/ FILES Q:/a.cpp=./a.cpp Q:/src/a.cpp=./src/a.cpp Q:/b/a.h=a.h)
  check(SOURCE Q:/ BUILD C:/w/b BASE Q:/ FILES Q:/src/a.cpp=./src/a.cpp C:/w/b/gen/a.h=gen/a.h)
  check(SOURCE C:/w/p BUILD B:/ BASE C:/w/p FILES C:/w/p/src/a.cpp=./src/a.cpp B:/gen/a.h=gen/a.h)
endif()

# Check the names that a compiler gives with all options. The paths in ODD need one of their own: the
# build directory without a slash is the beginning of names beside it, too, and a directory can have
# more than one spelling.
function(check_options compiler)
  cmake_parse_arguments(PARSE_ARGV 1 c "" "SOURCE;BUILD" "ODD;FILES")
  set(CMAKE_SOURCE_DIR "${c_SOURCE}")
  set(CMAKE_BINARY_DIR "${c_BUILD}")
  _targets_path_maps(maps ${compiler} "${c_BUILD}" "${c_ODD}")
  if(compiler STREQUAL "MSVC")
    list(TRANSFORM maps REPLACE "\\\\\\\\" "/")
    list(TRANSFORM maps REPLACE "^SHELL:\"-pathmap:(.*)\"$" "\\1")
  else()
    list(TRANSFORM maps REPLACE "^-ffile-prefix-map=" "")
    list(REVERSE maps)
  endif()
  foreach(file IN LISTS c_FILES)
    string(REGEX MATCH "^(.*)=(.*)$" match "${file}")
    set(path "${CMAKE_MATCH_1}")
    set(expected "${CMAKE_MATCH_2}")
    set(name "${path}")
    foreach(map IN LISTS maps)
      string(REGEX MATCH "^(.*)=(.*)$" match "${map}")
      string(LENGTH "${CMAKE_MATCH_1}" length)
      string(FIND "${path}" "${CMAKE_MATCH_1}" index)
      if(index EQUAL 0)
        string(SUBSTRING "${path}" ${length} -1 name)
        string(PREPEND name "${CMAKE_MATCH_2}")
        break()
      endif()
    endforeach()
    if(NOT name STREQUAL expected)
      message(SEND_ERROR "${compiler} gives ${path} the name ${name}, not ${expected}: ${maps}")
    endif()
  endforeach()
endfunction()
foreach(compiler GNU Clang MSVC)
  check_options(${compiler} SOURCE "${w}/p (1)" BUILD "${w}/p (1)/build"
    ODD "${w}/p (1)/build_info.h" "${w}/p (1)/builder" "${w}/p (1)/src/../one/"
      "${w}/p (1)/build/./gen/" "${w}/p (1)/../ext/"
    FILES "${w}/p (1)/build_info.h=./build_info.h" "${w}/p (1)/builder/a.cpp=./builder/a.cpp"
      "${w}/p (1)/src/../one/a.h=./one/a.h" "${w}/p (1)/src/a.cpp=./src/a.cpp"
      "${w}/p (1)/build/gen/a.h=gen/a.h" "${w}/p (1)/build/./gen/a.h=gen/a.h")
  check_options(${compiler} SOURCE "${w}/p-src" BUILD "${w}/p"
    ODD "${w}/p-src" "${w}/p-deps" "${w}/p-src/a/../b/"
    FILES "${w}/p-src/a.cpp=./a.cpp" "${w}/p-deps/a.h=../p-deps/a.h" "${w}/p-src/a/../b/a.h=./b/a.h"
      "${w}/p/gen/a.h=gen/a.h")
endforeach()
# GCC and Clang name the directory where they run, and the GNU assembler that of the file.
foreach(compiler GNU Clang)
  check_options(${compiler} SOURCE ${w}/p BUILD ${w}/p/build FILES ${w}/p/build=.)
endforeach()
check_options(GNU SOURCE ${w}/p-src BUILD ${w}/p ODD ${w}/p-src FILES ${w}/p-src=. ${w}/p=.)

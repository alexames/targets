# Which package has a target, and how the config of another package finds it
cmake_minimum_required(VERSION 3.20)
project(TestPackageNames LANGUAGES NONE)
include("${CMAKE_CURRENT_LIST_DIR}/../../../cmake/core/package_config.cmake")

function(expect actual wanted)
  if(NOT "${actual}" STREQUAL "${wanted}")
    message(SEND_ERROR "Got [${actual}] instead of [${wanted}]")
  endif()
endfunction()

# Of two calls for a package, the one with the component has the target.
set(calls "Kit 5 CONFIG COMPONENTS Core Widgets" "Kit 5 CONFIG COMPONENTS Network"
  "glfw3 3.4 CONFIG" "unofficial-sqlite3 CONFIG" "OpenCV COMPONENTS core" "fmt CONFIG" "fmtlog CONFIG")
_targets_index_calls(index ${calls})
foreach(pair "Kit::Network=1" "Kit::Widgets=0" "Kit::Other=0" "Kit::Net=0" "glfw=2"
    "unofficial::sqlite3::sqlite3=3" "opencv_core=4" "fmt::fmt=5" "fmtlog::fmtlog=6" "other::fmt=5"
    "nothing::here=")
  string(REPLACE "=" ";" pair "${pair}")
  list(GET pair 0 label)
  list(GET pair 1 number)
  set(wanted "")
  if(NOT number STREQUAL "")
    list(GET calls ${number} wanted)
  endif()
  _targets_match_package(call "${label}" "${index}")
  expect("${call}" "${wanted}")
endforeach()
_targets_match_package(call Kit::Core "")
expect("${call}" "")
# The end of a name can be that of another package.
foreach(pair "other::fmt=" "Kit::fmt=0" "unofficial::sqlite3::sqlite3=3" "opencv_core=4")
  string(REPLACE "=" ";" pair "${pair}")
  list(POP_FRONT pair label)
  set(wanted "")
  if(NOT "${pair}" STREQUAL "")
    list(GET calls ${pair} wanted)
  endif()
  _targets_match_package(call "${label}" "${index}" FIRST)
  expect("${call}" "${wanted}")
endforeach()
_targets_match_package(call opencv_fmt "${index}" LAST)
expect("${call}" "")
# The calls for one package, and not for another one whose name begins like it
_targets_index_calls(index "SDL2 CONFIG" "SDL2_image 2 CONFIG" "Kit CONFIG COMPONENTS Core Widgets"
  "Kit CONFIG COMPONENTS Network" "sdl2 MODULE")
foreach(pair "SDL2 SDL2=SDL2 CONFIG" "SDL2_image SDL2_image=SDL2_image 2 CONFIG" "sdl2 SDL2=sdl2 MODULE"
    "Kit Network=Kit CONFIG COMPONENTS Network" "Kit Net=Kit CONFIG COMPONENTS Core Widgets" "SDL2_ttf SDL2_ttf=")
  string(REGEX MATCH "^([^ ]+) ([^=]+)=(.*)$" pair "${pair}")
  _targets_find_call(call "${CMAKE_MATCH_1}" "${CMAKE_MATCH_2}" "${index}")
  expect("${call}" "${CMAKE_MATCH_3}")
endforeach()

# Two packages can have names that differ only in small and capital letters.
set_property(GLOBAL PROPERTY PACKAGES_FOUND expat EXPAT Pressed squeeze ZLIB zstd OwnThing Kits)
set(expat_CONFIG /lib/cmake/expat/expat-config.cmake)
set(Pressed_CONFIG /lib/cmake/Pressed/PRESSEDConfig.cmake)
set(squeeze_CONFIG /lib/cmake/squeeze-ng/squeeze-ng-config.cmake)
set(zstd_CONFIG /lib/cps/zstd.cps)
set(Kits_CONFIG /lib/cmake/Kits/kits-config.cmake)
set(Kits_Extra_FOUND TRUE)
set(here "${CMAKE_CURRENT_SOURCE_DIR}")
foreach(pair "expat=expat CONFIG" "EXPAT=EXPAT" "ZLIB=ZLIB" "Pressed=Pressed NAMES PRESSED CONFIG"
    "squeeze=squeeze NAMES squeeze-ng CONFIG" "zstd=zstd CONFIG" "Kits=Kits CONFIG" "OwnThing=OwnThing")
  string(REGEX MATCH "^([^=]+)=(.*)$" pair "${pair}")
  _targets_find_arguments(spec "${CMAKE_MATCH_1}" "${here}")
  expect("${spec}" "${CMAKE_MATCH_2}")
endforeach()
foreach(pair "Kits::Extra=Extra" "Kits::Other=" "Python3::Module=Development.Module")
  string(REGEX MATCH "^([^=]+)=(.*)$" pair "${pair}")
  _targets_find_component(component Kits "${CMAKE_MATCH_1}" "${here}")
  expect("${component}" "${CMAKE_MATCH_2}")
endforeach()

# The name of a target tells its package, unless another call has brought it.
foreach(case "expat::expat||expat" "EXPAT::EXPAT||EXPAT" "squeeze::squeeze||squeeze" "zstd::libzstd||zstd"
    "Kits::kits||Kits" "Kits::zlib||Kits" "unknown::zlib||ZLIB" "unknown::unknown||" "PkgConfig::expat||"
    # The package of the call has the target, by its first or its last name.
    "Kits::zlib|Kits 5 CONFIG|Kits" "Kits::zlib|ZLIB|ZLIB" "Kits::Tools|KitsTools CONFIG|KitsTools"
    # This one found the other one before. It has a component of that name, or it has not.
    "Kits::Extra|Gadget CONFIG|Kits" "Kits::Other|Gadget CONFIG|Gadget" "PkgConfig::expat|Gadget|Gadget"
    # The call has found this one by itself.
    "zstd::libzstd|Gadget CONFIG|zstd" "unknown::zstd|Gadget CONFIG|zstd" "Kits::zstd|Gadget CONFIG|zstd")
  string(REPLACE "|" ";" case "${case}")
  list(GET case 0 label)
  list(GET case 1 call)
  list(GET case 2 wanted)
  _targets_guess_package(found "${label}" "${here}" "${call}" "" zstd Gadget)
  expect("${found}" "${wanted}")
endforeach()
# The call has found this one with a Find module that it has brought, or that the project had before.
foreach(pair "Gadget=" "OwnThing=OwnThing")
  string(REGEX MATCH "^([^=]+)=(.*)$" pair "${pair}")
  set(wanted "${CMAKE_MATCH_1}")
  _targets_guess_package(found OwnThing::own "${here}" "Gadget CONFIG" "${CMAKE_MATCH_2}" OwnThing Gadget)
  expect("${found}" "${wanted}")
endforeach()
# Only a Find module of the project knows OwnThing.
foreach(pair "OwnThing=TRUE" "ZLIB=FALSE" "zstd=FALSE")
  string(REPLACE "=" ";" pair "${pair}")
  list(POP_FRONT pair name)
  _targets_has_own_module(own ${name} "${here}")
  expect("${own}" "${pair}")
endforeach()
message(STATUS "PACKAGE_NAMES_OK")

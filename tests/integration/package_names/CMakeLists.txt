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

# Two packages can have names that differ only in small and capital letters.
set_property(GLOBAL PROPERTY PACKAGES_FOUND expat EXPAT Pressed squeeze ZLIB zstd OwnThing Kits)
set(expat_CONFIG /lib/cmake/expat/expat-config.cmake)
set(Pressed_CONFIG /lib/cmake/Pressed/PRESSEDConfig.cmake)
set(squeeze_CONFIG /lib/cmake/squeeze-ng/squeeze-ng-config.cmake)
set(zstd_CONFIG /lib/cps/zstd.cps)
set(Kits_CONFIG /lib/cmake/Kits/kits-config.cmake)
set(Kits_Extra_FOUND TRUE)
set(here "${CMAKE_CURRENT_SOURCE_DIR}")
foreach(pair "expat::expat=expat CONFIG" "EXPAT::EXPAT=EXPAT" "ZLIB::ZLIB=ZLIB"
    "Pressed::pressed=Pressed NAMES PRESSED CONFIG" "squeeze::squeeze=squeeze NAMES squeeze-ng CONFIG"
    "zstd::libzstd=zstd CONFIG" "Kits::kits=Kits CONFIG" "OwnThing::OwnThing=OwnThing"
    "Kits::Extra=Kits CONFIG COMPONENTS Extra" "Kits::Other=Kits CONFIG" "Kits::zlib=Kits CONFIG"
    "PkgConfig::expat=" "unknown::unknown=" "unknown::zlib=")
  string(FIND "${pair}" "=" position)
  string(SUBSTRING "${pair}" 0 ${position} label)
  math(EXPR position "${position}+1")
  string(SUBSTRING "${pair}" ${position} -1 wanted)
  _targets_guess_package(spec "${label}" "${here}" FIRST)
  expect("${spec}" "${wanted}")
endforeach()
_targets_guess_package(spec unknown::zlib "${here}" LAST)
expect("${spec}" ZLIB)
# Only a Find module of the project knows OwnThing.
foreach(pair "OwnThing=TRUE" "ZLIB=FALSE" "zstd=FALSE")
  string(REPLACE "=" ";" pair "${pair}")
  list(POP_FRONT pair name)
  _targets_has_own_module(own ${name} "${here}")
  expect("${own}" "${pair}")
endforeach()
message(STATUS "PACKAGE_NAMES_OK")

# Configure-mode tests for the opt-in toolchain hygiene knobs.
#
# WARNINGS / WERROR / SANITIZERS / LTO are all OFF by default: a target only gets these
# flags when it explicitly opts in, and the flags are translated per compiler with
# CXX_COMPILER_ID generator expressions. These tests inspect COMPILE_OPTIONS / LINK_OPTIONS
# and the INTERPROCEDURAL_OPTIMIZATION property to prove that opting in lands the expected,
# compiler-gated entries and that the default target gets none of them.
#
# Most scenarios need no C++ toolchain -- the flags are stored as literal generator-
# expression strings regardless of the active compiler -- so the project enables no
# languages and each scenario halts (via a sentinel FATAL_ERROR matched by
# PASS_REGULAR_EXPRESSION) before generation. The LTO scenario is the exception: it enables
# CXX because check_ipo_supported() probes the compiler.

cmake_minimum_required(VERSION 3.20)

if(SCENARIO STREQUAL "lto")
  project(TestCppTargetHygiene LANGUAGES CXX)
else()
  project(TestCppTargetHygiene LANGUAGES NONE)
endif()

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../../cmake")
# The rules do not depend on this policy, which a project for an old CMake does not have.
cmake_policy(SET CMP0069 OLD)
include(Targets)
cmake_policy(SET CMP0069 NEW)

# A real translation unit in the build tree; SOURCE_DIR points there to keep
# source_group(TREE) happy. It is never compiled for the LANGUAGES NONE scenarios (they halt
# before generation).
set(_src "${CMAKE_CURRENT_BINARY_DIR}/hygiene.cpp")
file(WRITE "${_src}" "int hygiene_symbol() { return 0; }\n")

# Fetch a target's COMPILE_OPTIONS / LINK_OPTIONS as a (possibly empty) list.
macro(_get_opts _out _tgt _prop)
  get_target_property(${_out} ${_tgt} ${_prop})
  if(NOT ${_out})
    set(${_out} "")
  endif()
endmacro()

if(SCENARIO STREQUAL "default")
  # No knobs: none of the hygiene flags/properties must appear.
  cpp_library(TARGET HygieneDefault SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  _get_opts(_copts HygieneDefault COMPILE_OPTIONS)
  _get_opts(_lopts HygieneDefault LINK_OPTIONS)
  foreach(_needle "/W4" "/W0" "-Wall" "-w" "/WX" "-Werror" "-fsanitize" "/fsanitize")
    if("${_copts}" MATCHES "${_needle}" OR "${_lopts}" MATCHES "${_needle}")
      message(FATAL_ERROR "default: unexpected hygiene flag '${_needle}' in copts='${_copts}' lopts='${_lopts}'")
    endif()
  endforeach()
  get_target_property(_ipo HygieneDefault INTERPROCEDURAL_OPTIMIZATION)
  if(_ipo)
    message(FATAL_ERROR "default: INTERPROCEDURAL_OPTIMIZATION set without opt-in: ${_ipo}")
  endif()
  message(FATAL_ERROR "DEFAULT_OK: no hygiene flags injected by default")

elseif(SCENARIO STREQUAL "warnings_strict")
  cpp_library(TARGET HygieneWarn WARNINGS strict SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  _get_opts(_copts HygieneWarn COMPILE_OPTIONS)
  foreach(_expected
      "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>:/W4>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Wall>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Wextra>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Wpedantic>")
    if(NOT "${_expected}" IN_LIST _copts)
      message(FATAL_ERROR "warnings_strict: expected '${_expected}' in COMPILE_OPTIONS: ${_copts}")
    endif()
  endforeach()
  message(FATAL_ERROR "WARNINGS_STRICT_OK: strict warning flags gated per compiler")

elseif(SCENARIO STREQUAL "warnings_off")
  cpp_library(TARGET HygieneWarnOff WARNINGS off SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  _get_opts(_copts HygieneWarnOff COMPILE_OPTIONS)
  foreach(_expected
      "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>:/W0>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-w>")
    if(NOT "${_expected}" IN_LIST _copts)
      message(FATAL_ERROR "warnings_off: expected '${_expected}' in COMPILE_OPTIONS: ${_copts}")
    endif()
  endforeach()
  message(FATAL_ERROR "WARNINGS_OFF_OK: off silences warnings per compiler")

elseif(SCENARIO STREQUAL "warnings_invalid")
  # An unknown level must fail fast with a clear message.
  cpp_library(TARGET HygieneBad WARNINGS loud SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  message(FATAL_ERROR "warnings_invalid: expected a FATAL_ERROR for an invalid WARNINGS level")

elseif(SCENARIO STREQUAL "werror")
  cpp_library(TARGET HygieneWerror WERROR SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  _get_opts(_copts HygieneWerror COMPILE_OPTIONS)
  foreach(_expected
      "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>:/WX>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Werror>")
    if(NOT "${_expected}" IN_LIST _copts)
      message(FATAL_ERROR "werror: expected '${_expected}' in COMPILE_OPTIONS: ${_copts}")
    endif()
  endforeach()
  message(FATAL_ERROR "WERROR_OK: warnings-as-errors gated per compiler")

elseif(SCENARIO STREQUAL "sanitizers")
  cpp_library(TARGET HygieneSan SANITIZERS address undefined
    SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  _get_opts(_copts HygieneSan COMPILE_OPTIONS)
  _get_opts(_lopts HygieneSan LINK_OPTIONS)
  # GCC/Clang: same -fsanitize flag on compile AND link. An assembler has no such option.
  set(_gnu "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-fsanitize=address,undefined>")
  if(NOT "${_gnu}" IN_LIST _copts)
    message(FATAL_ERROR "sanitizers: expected '${_gnu}' in COMPILE_OPTIONS: ${_copts}")
  endif()
  set(_gnu "$<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-fsanitize=address,undefined>")
  if(NOT "${_gnu}" IN_LIST _lopts)
    message(FATAL_ERROR "sanitizers: expected '${_gnu}' in LINK_OPTIONS: ${_lopts}")
  endif()
  # What links the library needs the runtime, too.
  _get_opts(_lopts HygieneSan INTERFACE_LINK_OPTIONS)
  if(NOT "${_gnu}" IN_LIST _lopts)
    message(FATAL_ERROR "sanitizers: expected '${_gnu}' in INTERFACE_LINK_OPTIONS: ${_lopts}")
  endif()
  # MSVC: only the address sanitizer, compile-only, and gated to non-Debug configs (Debug's
  # /RTC1 is incompatible with /fsanitize=address).
  if(NOT "$<$<AND:$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>,$<NOT:$<CONFIG:Debug>>>:/fsanitize=address>" IN_LIST _copts)
    message(FATAL_ERROR "sanitizers: expected non-Debug-gated MSVC /fsanitize=address in COMPILE_OPTIONS: ${_copts}")
  endif()
  message(FATAL_ERROR "SANITIZERS_OK: sanitizers on compile+link (GCC/Clang) and MSVC ASan")

elseif(SCENARIO STREQUAL "lto")
  # LTO uses check_ipo_supported(); assert the property is ON when IPO is supported and
  # absent (skipped) when it is not, so the test is robust on any toolchain.
  include(CheckIPOSupported)
  check_ipo_supported(RESULT _ipo_ok OUTPUT _ipo_err LANGUAGES CXX)
  cpp_library(TARGET HygieneLto LTO SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  get_target_property(_ipo HygieneLto INTERPROCEDURAL_OPTIMIZATION)
  if(_ipo_ok)
    if(NOT _ipo)
      message(FATAL_ERROR "lto: IPO is supported but INTERPROCEDURAL_OPTIMIZATION was not set")
    endif()
  else()
    if(_ipo)
      message(FATAL_ERROR "lto: INTERPROCEDURAL_OPTIMIZATION set despite unsupported IPO")
    endif()
  endif()
  message(FATAL_ERROR "LTO_OK: interprocedural optimization gated on check_ipo_supported")

elseif(SCENARIO STREQUAL "header_only")
  # A header-only library compiles the placeholder translation unit, so the knobs describe a
  # compile step it really has and must land on it like they do on any other library.
  file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/hygiene.h" "#pragma once\nint hdr_only();\n")
  cpp_library(TARGET HygieneHeaderOnly
    SOURCES PUBLIC "${CMAKE_CURRENT_BINARY_DIR}/hygiene.h"
    HEADER_DIR "${CMAKE_CURRENT_BINARY_DIR}"
    WARNINGS strict
    WERROR)
  _get_opts(_copts HygieneHeaderOnly COMPILE_OPTIONS)
  foreach(_expected
      "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>:/W4>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Wall>"
      "$<$<AND:$<CXX_COMPILER_ID:MSVC>,$<COMPILE_LANGUAGE:C,CXX>>:/WX>"
      "$<$<AND:$<CXX_COMPILER_ID:GNU,Clang,AppleClang>,$<COMPILE_LANGUAGE:C,CXX,OBJC,OBJCXX>>:-Werror>")
    if(NOT "${_expected}" IN_LIST _copts)
      message(FATAL_ERROR "header_only: expected '${_expected}' in COMPILE_OPTIONS: ${_copts}")
    endif()
  endforeach()
  message(FATAL_ERROR "HYGIENE_HEADER_ONLY_OK: the knobs reach a header-only library")

elseif(SCENARIO STREQUAL "clang_cl")
  # clang-cl calls itself Clang and takes the options of cl. Its -Wall means every warning.
  set(MSVC TRUE)
  set(CMAKE_CXX_COMPILER_ID Clang)
  cpp_library(TARGET Strict WARNINGS strict WERROR SANITIZERS address
    SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  cpp_library(TARGET Quiet WARNINGS off SANITIZERS undefined
    SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}" SOURCES PRIVATE "${_src}")
  set(found "")
  foreach(target Strict Quiet)
    foreach(property COMPILE_OPTIONS LINK_OPTIONS)
      _get_opts(options ${target} ${property})
      list(FILTER options EXCLUDE REGEX "^[$]<0:")
      list(APPEND found ${options})
    endforeach()
  endforeach()
  list(TRANSFORM found REPLACE "^[$]<[$]<COMPILE_LANGUAGE:C,CXX>:(.*)>$" "\\1")
  if(NOT "${found}" STREQUAL "/W4;/WX;/W0")
    message(FATAL_ERROR "ACCEPTED: ${found}")
  endif()
  message(FATAL_ERROR "That was one warning")

else()
  message(FATAL_ERROR "test harness: unknown or unset SCENARIO '${SCENARIO}'")
endif()

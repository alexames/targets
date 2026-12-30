# Details of the C++ rules. run.cmake builds, tests and installs this.
cmake_minimum_required(VERSION 3.20)
project(Details LANGUAGES C CXX)
if(CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_CONFIGURATION_TYPES Debug Release)
endif()
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT . HEADER_DIR . TESTING TEST_FRAMEWORK none)

# DATA can depend on the configuration, and name what other targets build. Where a condition leaves
# nothing, there is nothing to copy. A file can have a name that is almost a keyword.
add_subdirectory(hidden)
cpp_library(TARGET Plugin SHARED SOURCES PRIVATE plugin.cpp)
cpp_binary(TARGET Helper SOURCES empty_main.cpp)
cpp_binary(TARGET Host INSTALL SOURCES empty_main.cpp DEPENDENCIES Found
  DATA $<$<CONFIG:Debug>:data/$<LOWER_CASE:$<CONFIG>>.txt> $<IF:$<CONFIG:Debug>,,data/release.txt> SOURCE
    $<TARGET_FILE:Details::Plugin> $<TARGET_FILE:Helper> $<$<CONFIG:Debug>:$<TARGET_FILE:Plugin>>
    $<$<TARGET_EXISTS:Nowhere>:$<TARGET_FILE:Nowhere>>
  PROPERTIES RUNTIME_OUTPUT_DIRECTORY "$<1:${PROJECT_BINARY_DIR}/host>")
targets_resources(TARGET Host DESTINATION more FILES $<IF:$<CONFIG:Debug>,data/debug.txt,data/more.txt>
  DIRECTORIES $<$<NOT:$<CONFIG:Debug>>:data/folder>)
# Two helper targets of a program must not run the same command at the same time.
function(check_order)
  if(NOT TARGET targets_audit AND ARGC LESS 5)
    cmake_language(DEFER CALL check_order ${ARGN} again)
    return()
  endif()
  get_property(waits_for TARGET _check_inputs_Host PROPERTY MANUALLY_ADDED_DEPENDENCIES)
  if(NOT "_targets_resources_Host_1" IN_LIST waits_for)
    message(SEND_ERROR "The checks of Host wait only for ${waits_for}")
  endif()
endfunction()
cmake_language(DEFER CALL check_order)

# A condition can ask for the compiler, also around a full path.
cpp_library(TARGET Compiler SOURCES PUBLIC compiler.h PRIVATE
  $<$<CXX_COMPILER_ID:MSVC>:${CMAKE_CURRENT_SOURCE_DIR}/compiler_msvc.cpp>
  $<$<NOT:$<CXX_COMPILER_ID:MSVC>>:compiler_other.cpp>
  $<$<CXX_COMPILER_ID:Nobody>:${CMAKE_CURRENT_SOURCE_DIR}/missing.cpp>)
cpp_test(TARGET CompilerTest SOURCES compiler_test.cpp DEPENDENCIES Compiler
  DEFINITIONS "EXPECTED=$<CXX_COMPILER_ID:MSVC>")

# A program gets its arguments as they are, and works in a folder of the project.
cpp_test(TARGET Arguments SOURCES arguments.cpp WORKING_DIRECTORY data
  ARGS COMMAND "" "a;b" NAME LITERAL WINDOWS LABELS details SANITIZER LITERAL)

# Each test has its own folder for files of the same name.
foreach(word one two)
  cpp_test(TARGET Reads_${word} SOURCES reads.cpp DATA ${word}/word.txt ARGS ${word} LABELS 0)
endforeach()
cpp_test(TARGET Labels SOURCES empty_main.cpp LABELS "fast;small")
foreach(pair "Reads_one=0" "Labels=fast;small")
  string(REGEX MATCH "^[^=]*" test "${pair}")
  get_property(labels TEST ${test} PROPERTY LABELS)
  if(NOT "${test}=${labels}" STREQUAL "${pair}")
    message(SEND_ERROR "${test} has the labels '${labels}'")
  endif()
endforeach()

# Sources can include all that a rule makes, except for libraries, names without an extension, and other
# kinds of files under BYPRODUCTS.
genrule(TARGET Made TOOL cmake OUTPUTS made.h made.def made.txt made.lib libmade.so libmade.so.1.2 NOTES
  BYPRODUCTS more.h made.log ARGUMENTS -E touch <OUTPUTS> more.h made.log)
cpp_library(TARGET Offers SOURCES PUBLIC Made PRIVATE part.cpp)
get_property(headers TARGET Offers PROPERTY TARGETS_PUBLIC_HEADERS)
list(TRANSFORM headers REPLACE "^.*/" "")
if(NOT headers STREQUAL "made.h;made.def;made.txt;more.h")
  message(SEND_ERROR "Offers has the headers ${headers}")
endif()

# A project can write its own install rules for a library with the folder of its headers.
cpp_library(TARGET Exported HEADER_DIR include SOURCES PUBLIC exported/exported.h
  INCLUDES PUBLIC include/ $<INSTALL_INTERFACE:include;include/exported>)
install(TARGETS Exported EXPORT OwnTargets)
install(EXPORT OwnTargets DESTINATION lib/cmake/Own)

# One expression can have several folders, or be a part of one.
cpp_library(TARGET Kinds SOURCES PUBLIC kinds/$<CONFIG>/kind.h PRIVATE part.cpp
  INCLUDES PUBLIC data kinds/$<CONFIG> data "$<$<CONFIG:Debug>:data;include;marked>"
    "$<$<NOT:$<CONFIG:Debug>>:${CMAKE_CURRENT_SOURCE_DIR}/data;include/more>")
cpp_test(TARGET Folders SOURCES folders.cpp DEPENDENCIES Exported Kinds INCLUDES $<1:data>
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include/exported;${CMAKE_CURRENT_SOURCE_DIR}/data>")

# ml64 knows few of the options that cl gets.
if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC" AND CMAKE_CXX_COMPILER_ARCHITECTURE_ID STREQUAL "x64")
  enable_language(ASM_MASM)
  set(more "")
  if(NOT CMAKE_ASM_MASM_CREATE_STATIC_LIBRARY MATCHES "/out:")
    set(more part.cpp)  # CMake 3.20 cannot make a library of assembler files alone.
  endif()
  cpp_library(TARGET Assembler WARNINGS strict WERROR SOURCES PRIVATE assembler.asm ${more})
endif()

# The settings of one target win over those of the project. A program takes them without keywords.
function(expect target property expected)
  get_property(actual TARGET ${target} PROPERTY ${property})
  if(NOT "${actual}" STREQUAL "${expected}")
    message(SEND_ERROR "${target}: ${property} is '${actual}', not '${expected}'")
  endif()
endfunction()
cpp_binary(TARGET Settings SOURCES empty_main.cpp part.cpp COMMAND_ARGUMENTS "--first second"
  COPTS $<0:-no-such-option> LINKOPTS $<0:-no-such-option> COMPILE_FEATURES cxx_std_20 WERROR LTO
  UNITY_BUILD UNITY_BUILD_BATCH_SIZE 4 NAMESPACE_ROOT ..)
expect(Settings VS_DEBUGGER_COMMAND_ARGUMENTS "--first second")
expect(Arguments VS_DEBUGGER_WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/data")
expect(Settings COMPILE_FEATURES cxx_std_20)
expect(Settings LINK_OPTIONS $<0:-no-such-option>)
expect(Settings UNITY_BUILD ON)
expect(Settings UNITY_BUILD_BATCH_SIZE 4)
get_filename_component(folder "${CMAKE_CURRENT_SOURCE_DIR}" NAME)
get_property(options TARGET Settings PROPERTY COMPILE_OPTIONS)
if(NOT options MATCHES "/WX" OR NOT TARGET Details::${folder}::Settings)
  message(SEND_ERROR "Settings has the options ${options}, or another label")
endif()
set(TARGETS_DEFAULT_WERROR ON)
set(TARGETS_DEFAULT_LTO ON)
set(TARGETS_DEFAULT_POSITION_INDEPENDENT_CODE ON)
set(TARGETS_DEFAULT_WARNINGS strict)
# These values are false in a condition of CMake.
cpp_binary(TARGET Opposite SOURCES empty_main.cpp NO_WERROR NO_LTO NO_PIC DEFINITIONS N DATA off
  COMMAND_ARGUMENTS 0)
expect(Opposite COMPILE_DEFINITIONS N)
expect(Opposite VS_DEBUGGER_COMMAND_ARGUMENTS 0)
if(NOT TARGET _targets_resources_Opposite_1)
  message(SEND_ERROR "Opposite has no DATA")
endif()
expect(Opposite POSITION_INDEPENDENT_CODE OFF)
expect(Opposite INTERPROCEDURAL_OPTIMIZATION OFF)
get_property(options TARGET Opposite PROPERTY COMPILE_OPTIONS)
if(options MATCHES "/WX" OR NOT options MATCHES "/W4")
  message(SEND_ERROR "Opposite has the options ${options}")
endif()
add_subdirectory(plain)  # Such a target has the debug format of CMake for its directory.
expect(Plain COMPILE_OPTIONS "")
foreach(key WERROR LTO POSITION_INDEPENDENT_CODE WARNINGS)
  unset(TARGETS_DEFAULT_${key})
endforeach()
set(here "${CMAKE_CURRENT_SOURCE_DIR}")
expect(Kinds INTERFACE_INCLUDE_DIRECTORIES "$<BUILD_INTERFACE:${here}>;${here}/data;${here}/kinds/$<CONFIG>;\
$<$<CONFIG:Debug>:${here}/data>;$<$<CONFIG:Debug>:${here}/include>;$<$<CONFIG:Debug>:${here}/marked>;\
$<$<NOT:$<CONFIG:Debug>>:${here}/data>;$<$<NOT:$<CONFIG:Debug>>:${here}/include/more>")

# What a target uses, and does not hand on
cpp_library(TARGET User SOURCES PRIVATE part.cpp DEPENDENCIES PUBLIC Exported PRIVATE Compiler
  UNITY_BUILD UNITY_BUILD_BATCH_SIZE 4 NAMESPACE_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/..")
expect(User UNITY_BUILD_BATCH_SIZE 4)
if(NOT TARGET Details::${folder}::User)
  message(SEND_ERROR "NAMESPACE_ROOT of a library is ignored")
endif()
foreach(pair "PUBLIC;Exported" "PRIVATE;Compiler" ";Exported;Compiler")
  list(POP_FRONT pair visibility)
  targets_get_dependencies(TARGET User VISIBILITY "${visibility}" OUTPUT found)
  if(NOT found STREQUAL pair)
    message(SEND_ERROR "The ${visibility} dependencies of User are ${found}")
  endif()
endforeach()

# A directory outside of NAMESPACE_ROOT adds nothing to the label, so any name will do.
add_subdirectory("unit tests")
expect(Outside FOLDER Details)
if(NOT TARGET Details::Outside)
  message(SEND_ERROR "Outside has another label")
endif()

# Targets can have odd names, too, also that of the project, and a later call can declare them.
add_library(EXPORTS INTERFACE)
cpp_library(TARGET N SOURCES PRIVATE part.cpp DEPENDENCIES PRIVATE EXPORTS Details)
cpp_library(TARGET Details SOURCES PRIVATE part.cpp)
# Labels in one expression
cpp_library(TARGET Both SOURCES PRIVATE part.cpp
  DEPENDENCIES PRIVATE "$<$<CONFIG:Debug>:Details::Exported;Details::Compiler>")

# Third-party targets in a folder of an IDE
add_library(Foreign INTERFACE)
add_library(Foreign::Foreign ALIAS Foreign)
set_folder_for_targets(FOLDER "Third party/Libraries" TARGETS EMSCRIPTEN Nowhere DEFAULT Foreign::Foreign)
expect(Foreign FOLDER "Third party/Libraries")

# Tests that are no program of a cpp_test()
genrule(TARGET Written TOOL cmake OUTPUTS written.txt ARGUMENTS -E touch <OUTPUT>)
targets_test(NAME set_up COMMAND "${CMAKE_COMMAND}" -E touch "in data.txt" WORKING_DIRECTORY .
  FIXTURES_SETUP Data LABELS details TIMEOUT 60)
targets_test(NAME use COMMAND "${CMAKE_COMMAND}" -E compare_files "in data.txt" written.txt
  WORKING_DIRECTORY . FIXTURES_REQUIRED Data DEPENDENCIES Written RESOURCE_LOCK data)
targets_test(NAME clean_up COMMAND "${CMAKE_COMMAND}" -E rm "in data.txt" WORKING_DIRECTORY .
  FIXTURES_CLEANUP Data)
targets_test(NAME fails COMMAND "${CMAKE_COMMAND}" -E false EXPECTED_FAILURE RUN_SERIAL
  DEPENDENCIES Details::nested::Nested)  # The test in there does not have to fail.
# These wait for a directory that the project adds later by itself.
targets_test(NAME waits COMMAND "${CMAKE_COMMAND}" -E true
  DEPENDENCIES Details::later::Later Details::later::LaterRule Details::Exported)
set(TARGETS_LEGACY_KEYWORDS OFF)
targets_codegen(TARGET Waits TOOL "${CMAKE_COMMAND}" OUTPUTS waits.txt
  ARGUMENTS -E touch "${CMAKE_CURRENT_BINARY_DIR}/waits.txt" DEPENDENCIES Details::later::Later)
unset(TARGETS_LEGACY_KEYWORDS)
add_subdirectory(later)
targets_test(NAME skipped COMMAND "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_SOURCE_DIR}/missing.cmake"
  SKIP_RETURN_CODE 1)
targets_test(NAME environment COMMAND "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_SOURCE_DIR}/check.cmake"
  CONFIGURATIONS "" COMMAND_EXPAND_LISTS
  ENVIRONMENT "FROM=the rule" WINDOWS "SYSTEM=Windows" LINUX "SYSTEM=Linux" MACOS "SYSTEM=Darwin")

# Only the directories with a file of that name
find_targets(DIRECTORY marked NAME module.txt)
if(NOT TARGET Marked OR TARGET Unmarked)
  message(SEND_ERROR "find_targets(NAME) added other directories")
endif()

# Everything below is a build tree, plain CMake, or a rule. targets_import_all() has to know them.
add_subdirectory(embedded)
targets_import_all()
targets_get_targets(OUTPUT items)
if(NOT "Imported" IN_LIST items OR NOT TARGET NativeInner OR NOT TARGET Embedded::Part::Part)
  message(SEND_ERROR "targets_import_all() found only ${items}")
endif()

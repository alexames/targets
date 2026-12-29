cmake_minimum_required(VERSION 3.20)
project(Policy LANGUAGES C CXX)
include("${CMAKE_CURRENT_LIST_DIR}/../../../cmake/Targets.cmake")
set(root "${CMAKE_CURRENT_BINARY_DIR}/tree")
# The driver counts configures, because an edited header must not cause one.
file(APPEND "${CMAKE_CURRENT_BINARY_DIR}/configures" "x")

function(put name)
  string(REPLACE "|" "\n" text "${ARGN}")
  file(CONFIGURE OUTPUT "${root}/${name}" CONTENT "${text}\n" @ONLY)
endfunction()

put(api/leaf.h "#pragma once")
put(private.h "#pragma once")
put(rogue.h "#pragma once")
put(api/middle.h "#include <leaf.h>")
put(api/leak.h "#include \"../private.h\"")
put(api/undeclared.h "#pragma once")
put(ok.cpp "#include <middle.h>")
put(bad.cpp "#include <leaf.h>")
put(rogue.cpp "#include \"rogue.h\"")
put(escape.cpp "#include \"private.h\"")
put(macro.cpp "#define HEADER \"rogue.h\"|#include HEADER")
put(command.cpp "#include HEADER")
put(neighbor.cpp "#include <undeclared.h>")
set(dirs SOURCE_DIR "${root}" HEADER_DIR "${root}/api")
cpp_library(TARGET Leaf ${dirs} SOURCES PUBLIC leaf.h PRIVATE private.h)
cpp_library(TARGET Middle ${dirs} SOURCES PUBLIC middle.h DEPENDENCIES PUBLIC Policy::Leaf)
cpp_library(TARGET Good ${dirs} SOURCES PRIVATE ok.cpp DEPENDENCIES PRIVATE Middle)
cpp_library(TARGET Transitive ${dirs} SOURCES PRIVATE bad.cpp DEPENDENCIES PRIVATE Middle)
cpp_library(TARGET Rogue ${dirs} SOURCES PRIVATE rogue.cpp)
cpp_library(TARGET Macro ${dirs} SOURCES PRIVATE macro.cpp)
cpp_library(TARGET Escape ${dirs} SOURCES PRIVATE escape.cpp DEPENDENCIES PRIVATE Leaf)
cpp_library(TARGET PublicLeak ${dirs} SOURCES PUBLIC leak.h PRIVATE private.h)
cpp_library(TARGET WrongScope ${dirs} SOURCES PUBLIC middle.h DEPENDENCIES PRIVATE Leaf)
# Leaf puts its header directory on this target's include path, with a header it never declared.
cpp_library(TARGET Neighbor ${dirs} SOURCES PRIVATE neighbor.cpp DEPENDENCIES PRIVATE Leaf)
# Only the compiler sees a name that arrives on its command line.
cpp_library(TARGET Command ${dirs} SOURCES PRIVATE command.cpp DEFINITIONS PRIVATE "HEADER=\"rogue.h\"")
put(command.c "#include HEADER")
cpp_library(TARGET CommandOfC ${dirs} SOURCES PRIVATE command.c DEFINITIONS PRIVATE "HEADER=\"rogue.h\"")
# A native link is a declaration as well, and a target may be named before it exists.
cpp_library(TARGET Native ${dirs} SOURCES PRIVATE bad.cpp DEPENDENCIES PRIVATE Later)
target_link_libraries(Native PRIVATE Leaf)
cpp_library(TARGET Later ${dirs} SOURCES PUBLIC middle.h DEPENDENCIES PUBLIC Leaf)

# Each header has to be one file, whether an include finds it beside the includer or on the path.
put(dual/one.h "#pragma once|struct One {};")
put(dual/two.h "#pragma once|#include <one.h>")
put(dual/use.cpp "#include \"one.h\"|#include \"two.h\"")
cpp_library(TARGET Dual SOURCE_DIR "${root}/dual" HEADER_DIR "${root}/dual"
  SOURCES PUBLIC one.h two.h PRIVATE use.cpp)

put(pch.h "#pragma once|#include <vector>")
put(pch.cpp "std::vector<int> precompiled;")
put(pch_rogue.h "#pragma once|#include \"rogue.h\"")
put(pch_rogue.cpp "int precompiled_rogue;")
cpp_library(TARGET Precompiled ${dirs} SOURCES PRIVATE pch.cpp PRECOMPILE_HEADERS "${root}/pch.h" <string>)
cpp_library(TARGET PrecompiledRogue ${dirs} SOURCES PRIVATE pch_rogue.cpp
  PRECOMPILE_HEADERS "${root}/pch_rogue.h")
# One condition can have several headers. The C file gets none of them.
put(pch_more.h "#pragma once|struct More {};")
put(pch_more.cpp "std::string more; More most;")
put(pch.c "int no_class;")
cpp_library(TARGET PrecompiledIf ${dirs} SOURCES PRIVATE pch_more.cpp pch.c
  PRECOMPILE_HEADERS "$<$<COMPILE_LANGUAGE:CXX>:${root}/pch.h;<string$<ANGLE-R>;${root}/pch_more.h>")

# Headers and dependencies of another platform or configuration are declared, but no compile here may
# use them.
put(platform/here.h "#pragma once")
put(platform/elsewhere.h "#pragma once")
put(platform/never.h "#define NEVER_HERE")
put(platform/for_${CMAKE_CXX_COMPILER_ID}.h "#define NEVER_FOR_COMPILER")
put(platform/native.h "#define NEVER_NATIVE")
put(platform/seldom.h "#define NEVER_SELDOM")
put(api/offer.h "#pragma once")
put(api/offered.h "#define NEVER_OFFERED")
string(CONCAT never "#include \"elsewhere.h\"|#include \"never.h\"|#include \"for_${CMAKE_CXX_COMPILER_ID}.h\"|"
  "#include \"native.h\"|#include \"seldom.h\"|#include <offered.h>|#include <leaf.h>")
put(platform/use.cpp "#include <offer.h>|#ifdef NEVER|${never}|#else|#include \"here.h\"|#endif")
put(platform/compile.cpp "#include ELSEWHERE|#include HEADER_OF_NEVER")
_targets_get_current_platform(here)
set(elsewhere LINUX)
if(here STREQUAL "LINUX")
  set(elsewhere WINDOWS)
endif()
set(sources ${here} here.h "$<$<CONFIG:Never>:never.h;for_$<CXX_COMPILER_ID>.h>" ${elsewhere} elsewhere.h
  $<TARGET_OBJECTS:OnlyThere> $<TARGET_PROPERTY:OnlyThere,SOURCE_DIR>/only.h)
cpp_library(TARGET Offer ${dirs} SOURCES PUBLIC offer.h)
target_sources(Offer PUBLIC "$<$<CONFIG:Never>:${root}/api/offered.h>")
cpp_library(TARGET Platform SOURCE_DIR "${root}/platform" SOURCES PRIVATE use.cpp ${sources}
  DEPENDENCIES PRIVATE Offer ${elsewhere} Leaf)
target_sources(Platform PRIVATE "$<$<CONFIG:Never>:${root}/platform/native.h>")
target_sources(Platform PRIVATE "$<$<CONFIG:Seldom>:${root}/platform/seldom.h;${root}/platform/native.h>")
cpp_library(TARGET PlatformCompiled SOURCE_DIR "${root}/platform" SOURCES PRIVATE compile.cpp ${sources}
  DEFINITIONS PRIVATE "ELSEWHERE=\"elsewhere.h\"" "HEADER_OF_NEVER=\"never.h\"")

# Libraries that no rule created: one from plain CMake, one that a package installed here.
put(third_party/zip/zip.h "#pragma once")
add_library(zip INTERFACE)
target_include_directories(zip INTERFACE "${root}/third_party/zip")
add_library(archive INTERFACE)
target_link_libraries(archive INTERFACE zip)
put(packages/include/packaged.h "#pragma once")
add_library(packaged INTERFACE IMPORTED)
set_target_properties(packaged PROPERTIES INTERFACE_INCLUDE_DIRECTORIES "${root}/packages/include")
put(plain.cpp "#include <zip.h>|#include \"third_party/zip/zip.h\"|#include <packaged.h>")
put(plain_missing.cpp "#include \"third_party/zip/zip.h\"")
put(api/plain_public.h "#include \"../third_party/zip/zip.h\"")
cpp_library(TARGET Plain ${dirs} SOURCES PRIVATE plain.cpp DEPENDENCIES PRIVATE archive packaged)
cpp_binary(TARGET PlainMissing ${dirs} SOURCES plain_missing.cpp)
cpp_library(TARGET PlainScope ${dirs} SOURCES PUBLIC plain_public.h DEPENDENCIES PRIVATE zip)

# The include directories of Hoarder come first, with files that it does not declare.
put(hoarder/hoarder.h "#pragma once")
put(hoarder/config.h "#pragma once")
put(hoarder/version "")
put(settings/config.h "#pragma once")
put(shadow.cpp "#include <hoarder.h>|#include <config.h>")
put(standard.cpp "#include <hoarder.h>|#include <version>")
cpp_library(TARGET Hoarder HEADER_DIR "${root}/hoarder" SOURCES PUBLIC hoarder.h)
cpp_library(TARGET Settings HEADER_DIR "${root}/settings" SOURCES PUBLIC config.h)
cpp_library(TARGET Shadow ${dirs} SOURCES PRIVATE shadow.cpp DEPENDENCIES PRIVATE Hoarder Settings)
cpp_library(TARGET Standard ${dirs} SOURCES PRIVATE standard.cpp DEPENDENCIES PRIVATE Hoarder)

# Two libraries with the same header, of which each platform has one.
put(backend/here/backend.h "#pragma once")
put(backend/elsewhere/backend.h "#error the wrong one")
put(backend.cpp "#include <backend.h>")
cpp_library(TARGET BackendHere HEADER_DIR "${root}/backend/here" SOURCES PUBLIC backend.h)
cpp_library(TARGET BackendElsewhere HEADER_DIR "${root}/backend/elsewhere" SOURCES PUBLIC backend.h)
cpp_library(TARGET ByKeyword ${dirs} SOURCES PRIVATE backend.cpp
  DEPENDENCIES PRIVATE ${elsewhere} BackendElsewhere ${here} BackendHere)
cpp_library(TARGET ByExpression ${dirs} SOURCES PRIVATE backend.cpp
  DEPENDENCIES PRIVATE "$<IF:$<PLATFORM_ID:${CMAKE_SYSTEM_NAME}>,BackendHere,BackendElsewhere>")
cpp_library(TARGET Ambiguous ${dirs} SOURCES PRIVATE backend.cpp
  DEPENDENCIES PRIVATE BackendHere BackendElsewhere)
# The same with folders of one library, in which a condition chooses.
put(chosen/yes/chosen.h "#pragma once")
put(chosen/no/chosen.h "#error the wrong one")
put(chosen.cpp "#include <chosen.h>")
cpp_library(TARGET Chosen HEADER_DIR "${root}/chosen" SOURCES PUBLIC yes/chosen.h no/chosen.h
  INCLUDES PUBLIC "$<$<CONFIG:Debug>:${root}/chosen/no>" "$<$<NOT:$<CONFIG:Debug>>:${root}/chosen/yes>")
cpp_library(TARGET ByFolder ${dirs} SOURCES PRIVATE chosen.cpp DEPENDENCIES PRIVATE Chosen)

# A plain library shares its folder with a rule, or its header with one that has no part in this.
put(shared/old.h "#pragma once")
put(shared/new.h "#pragma once")
put(shared/time.h "#include_next <time.h>")
put(shared.cpp "#include <old.h>|#include <new.h>")
put(clock.cpp "#include <time.h>|time_t now() { return time(nullptr); }")
add_library(old INTERFACE)
target_include_directories(old INTERFACE "${root}/shared")
cpp_library(TARGET New SOURCE_DIR "${root}" HEADER_DIR "${root}/shared" SOURCES PUBLIC new.h time.h PRIVATE shared.cpp
  INCLUDES PRIVATE "${root}/shared" DEPENDENCIES PRIVATE old)
cpp_library(TARGET Clock ${dirs} SOURCES PRIVATE clock.cpp)
cpp_library(TARGET OldMissing ${dirs} SOURCES PRIVATE shared.cpp INCLUDES PRIVATE "${root}/shared"
  DEPENDENCIES PRIVATE New)

# The folders in a generator expression count, whoever wrote it.
put(several/one/one.h "#pragma once")
put(several/two/two.h "#pragma once")
put(several.cpp "#include <one.h>|#include <two.h>|#include \"several/two/two.h\"")
put(one.cpp "#include <one.h>")
add_library(several INTERFACE)
target_include_directories(several INTERFACE "$<BUILD_INTERFACE:${root}/several/one;${root}/several/two>")
cpp_library(TARGET Several ${dirs} SOURCES PRIVATE several.cpp DEPENDENCIES PRIVATE several)
put(together.cpp "#include <leaf.h>|#include <middle.h>|#include <one.h>")
cpp_library(TARGET Together ${dirs} SOURCES PRIVATE together.cpp
  DEPENDENCIES PRIVATE "$<$<NOT:$<CONFIG:Debug>>:Leaf;Middle;several>")
cpp_library(TARGET ByInclude ${dirs} SOURCES PRIVATE one.cpp INCLUDES PRIVATE "$<1:${root}/several/one>")
cpp_library(TARGET ByOption ${dirs} SOURCES PRIVATE one.cpp COPTS PRIVATE "-I${root}/several/one")

# A program has no consumers, and native commands declare files, too.
put(program.h "#include <leaf.h>")
put(program.cpp "#include \"program.h\"|int main() {}")
put(native.cpp "#include <native.h>|#include <leaf.h>")
put(native/native.h "#pragma once")
put(raw.cpp "const char* text = R\"(|#include <leaf.h>|)\";|char quote = '\"'; /*|#include <leaf.h>|*/ char other = '\"';")
set(CMAKE_WARN_DEPRECATED OFF)
cpp_binary(TARGET Program SOURCE_DIR "${root}" HEADER_DIR "${root}" SOURCES program.cpp HEADERS program.h
  DEPENDENCIES Leaf)
unset(CMAKE_WARN_DEPRECATED)
cpp_library(TARGET NativeSources ${dirs} SOURCES PRIVATE ok.cpp DEPENDENCIES PRIVATE Middle Leaf)
target_sources(NativeSources PRIVATE "${root}/native.cpp" "${root}/native/native.h")
target_include_directories(NativeSources PRIVATE "${root}/native")
cpp_library(TARGET Raw ${dirs} SOURCES PRIVATE raw.cpp)
set(newer "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.23)
  put(set/set.h "#pragma once")
  put(set.cpp "#include <set.h>")
  cpp_library(TARGET Set ${dirs} SOURCES PRIVATE set.cpp)
  target_sources(Set PUBLIC FILE_SET HEADERS BASE_DIRS "${root}/set" FILES "${root}/set/set.h")
  cpp_library(TARGET SetUser ${dirs} SOURCES PRIVATE set.cpp DEPENDENCIES PRIVATE Set)
  set(newer SetUser)
endif()

# Projects below this one: one without the checks, and one with a package and a generator.
add_subdirectory(unchecked)
add_subdirectory(package)
put(unchecked.cpp "#include <unchecked/declared.h>|#include <unchecked/undeclared.h>")
cpp_library(TARGET UsesUnchecked ${dirs} SOURCES PRIVATE unchecked.cpp DEPENDENCIES PRIVATE Unchecked)
cpp_library(TARGET UncheckedMissing ${dirs} SOURCES PRIVATE unchecked.cpp
  INCLUDES PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/unchecked/include")
put(made.cpp "#include <made.h>")
set(made "${CMAKE_CURRENT_BINARY_DIR}/package/made/made.h")
set_source_files_properties("${made}" PROPERTIES GENERATED TRUE)
cpp_library(TARGET Made SOURCE_DIR "${root}" SOURCES PRIVATE made.cpp "${made}"
  INCLUDES PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/package/made")
add_dependencies(Made make_header)

# What a header is to its users can change in the declaration of another target.
put(moving/moved.h "#pragma once")
put(moving/other.h "#pragma once")
put(moved.cpp "#include <moved.h>")
cpp_library(TARGET MovedLabel ${dirs} SOURCES PRIVATE moved.cpp DEPENDENCIES PRIVATE Later::Moving)
cpp_library(TARGET MovedExpression ${dirs} SOURCES PRIVATE moved.cpp DEPENDENCIES PRIVATE $<1:Moving>)
cpp_library(TARGET MovedNative ${dirs} SOURCES PRIVATE moved.cpp)
target_link_libraries(MovedNative PRIVATE Moving)
add_subdirectory(later)

targets_get_file_owner(FILE "${root}/api/leaf.h" OUTPUT owner)
if(NOT owner STREQUAL "Leaf")
  message(FATAL_ERROR "Unexpected owner ${owner}")
endif()

# GCC reports headers without an include guard at the end of the trace that the checks request.
put(guards/none.h "int unguarded();")
put(guards/use.cpp "#include \"none.h\"|#warning visible")
cpp_library(TARGET Guards SOURCE_DIR "${root}/guards" SOURCES PRIVATE none.h use.cpp)

# A rule can come from a call that the project itself puts off, also in a call of that kind.
function(put_off_again)
  cmake_language(DEFER CALL add_late_rule)
endfunction()
function(add_late_rule)
  cpp_library(TARGET Late ${dirs} SOURCES PRIVATE bad.cpp DEPENDENCIES PRIVATE Leaf)
  add_dependencies(Passing Late)
endfunction()
cmake_language(DEFER CALL put_off_again)

add_custom_target(Passing)
add_dependencies(Passing Good Native Dual Precompiled PrecompiledIf Platform Plain ByKeyword ByExpression ByFolder
  New Clock Several Together Program NativeSources Raw ${newer} UsesUnchecked Package Made MovedLabel MovedExpression
  MovedNative)
add_custom_target(Failing)
add_dependencies(Failing Transitive Rogue Macro Escape PublicLeak WrongScope Neighbor
  PlainMissing PlainScope Shadow Standard Ambiguous OldMissing ByInclude ByOption UncheckedMissing)
add_custom_target(FailingCompile)
add_dependencies(FailingCompile Command CommandOfC PlatformCompiled PrecompiledRogue)
foreach(item Failing FailingCompile)
  get_target_property(parts ${item} MANUALLY_ADDED_DEPENDENCIES)
  file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/${item}.txt" "${parts}")
endforeach()

# No target of the rules may land outside the folders of an IDE.
enable_testing()
put(data.txt "data")
targets_resources(TARGET Good FILES "${root}/data.txt")
targets_test(NAME helper COMMAND "${CMAKE_COMMAND}" -E true DEPENDENCIES Good)
function(check_folders)
  # The checks wait for the rules in deferred calls.
  if(NOT TARGET targets_audit AND ARGC LESS 5)
    cmake_language(DEFER CALL check_folders ${ARGN} again)
    return()
  endif()
  get_property(items DIRECTORY PROPERTY BUILDSYSTEM_TARGETS)
  foreach(item IN LISTS items)
    get_property(folder TARGET "${item}" PROPERTY FOLDER)
    if(NOT folder AND NOT item MATCHES "^(zip|archive|old|several|Passing|Failing|FailingCompile)$")
      message(FATAL_ERROR "${item} has no FOLDER")
    endif()
  endforeach()
  if(NOT "targets_audit" IN_LIST items OR NOT "_check_inputs_Good" IN_LIST items)
    message(FATAL_ERROR "The folder check ran too early")
  endif()
endfunction()
cmake_language(DEFER CALL check_folders)
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/compiler" CONTENT "${CMAKE_CXX_COMPILER_ID}" @ONLY)

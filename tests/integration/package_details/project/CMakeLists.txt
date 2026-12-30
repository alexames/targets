# Details of packages. Each directory is a project of its own. run.cmake writes the sources: for a
# library X, X.cpp and include/X.h with a function of that name.
cmake_minimum_required(VERSION 3.20)
project(Details VERSION 3.1 LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
targets_configure(SOURCE_ROOT .)
set(places SOURCE_DIR "${CMAKE_SOURCE_DIR}" HEADER_DIR "${CMAKE_SOURCE_DIR}/include")

# After the first build, the folder exists. It still comes from the rule.
genrule(TARGET Pages TOOL make_pages.cmake INPUTS book.txt OUTPUT_DIRECTORIES pages
  ARGUMENTS "-Dfrom=<INPUT>" "-Dto=<OUTPUT_DIRECTORY>")
# An expression inside a name can have a slash, and a condition can be around a folder.
set(this "$<CONFIG:RelWithDebInfo>")
genrule(TARGET Limits TOOL "${CMAKE_COMMAND}" OUTPUTS "$<${this}:tuned/>limits.txt" "data/$<IF:${this},low/some,high/all>.txt"
  ARGUMENTS -E touch <OUTPUTS>)
genrule(TARGET Sheets TOOL make_pages.cmake INPUTS book.txt OUTPUT_DIRECTORIES "$<${this}:sheets>"
  ARGUMENTS "-Dfrom=<INPUT>" "-Dto=<OUTPUT_DIRECTORY>")
cpp_binary(TARGET Reader SOURCES main.cpp DATA links/file.txt links/folder Limits PROPERTIES INSTALL_RPATH "")

# Two rules make one file, each for other configurations. CMake refuses that if a build has several.
get_property(multi GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(multi)
  genrule(TARGET ForAll TOOL "${CMAKE_COMMAND}" OUTPUTS notes.txt ARGUMENTS -E touch <OUTPUT>)
else()
  genrule(TARGET ForDebug TOOL "${CMAKE_COMMAND}" OUTPUTS "$<$<CONFIG:Debug>:notes.txt>" ARGUMENTS -E touch <OUTPUT>)
  genrule(TARGET ForOthers TOOL "${CMAKE_COMMAND}" OUTPUTS "$<$<NOT:$<CONFIG:Debug>>:notes.txt>"
    ARGUMENTS -E touch <OUTPUT>)
endif()

# Two calls describe one package.
set(archives ARCHIVES ZIP)
if(mode STREQUAL "distribution")
  set(archives "")
  # Only a build with MSVC has files for Symbols.
  targets_distribution(NAME Everything VERSION 7.0 COMPONENTS Runtime Tools Symbols GENERATORS TGZ
    VENDOR "The Vendor" CONTACT "The \"Contact\"" DESCRIPTION "What it is; and more"
    LICENSE LICENSE README README)
endif()
targets_package(NAME Details BINARIES Reader FILES notes.txt Limits LICENSE LICENSE README README)
targets_package(NAME Details DIRECTORIES "${CMAKE_CURRENT_BINARY_DIR}/pages" sheets "~drafts" ${archives})
targets_package_files(PACKAGE Details COMPONENT Tools DESTINATION extra
  DIRECTORIES docs PROGRAMS script.sh EXCLUDE "*.tmp")
get_target_property(rpath Reader INSTALL_RPATH)
if(NOT rpath STREQUAL "")
  message(SEND_ERROR "Reader wants no INSTALL_RPATH, but has ${rpath}")
endif()

# Emscripten builds a script and a file with the code, and CMake knows only the script.
function(package_script)
  set(EMSCRIPTEN TRUE)
  cpp_binary(TARGET Script SOURCES main.cpp)
  add_custom_command(TARGET Script POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E touch "$<TARGET_FILE_DIR:Script>/Script.wasm" VERBATIM)
  # Nobody looks for programs with find_package(), so the version can be any text.
  targets_package(NAME Scripts BINARIES INTO ./scripts/ Script VERSION v1.2-3-gabc)
endfunction()
package_script()

foreach(part headers two needs finding later parts names embedding left_out cycle own)
  add_subdirectory(${part})
endforeach()

# get_property() lets a cache variable show through if there is no such property, so the modules read
# properties with _targets_property(). Build with the names of all their variables in the cache.
cmake_minimum_required(VERSION 3.20)
file(GLOB_RECURSE files "${repo}/cmake/*.cmake")
set(junk "")
foreach(file IN LISTS files)
  # Any word in capital letters can become an operator of if(). In CMake 4.5, RULE did.
  file(STRINGS "${file}" lines REGEX "^[ ]*((if|elseif|while)[(]|AND |OR )")
  foreach(line IN LISTS lines)
    string(REGEX MATCHALL "(^[ ]*[a-z]+[(]+|[ (]NOT |[ (]AND |[ (]OR |^[ ]*AND |^[ ]*OR )[A-Z]+[ )]"
      words "${line}")
    list(TRANSFORM words REPLACE "^.*[ (]([A-Z]+)[ )]$" "\\1")
    list(REMOVE_ITEM words NOT TARGET TEST POLICY COMMAND DEFINED EXISTS ARGN ARGV TRUE FALSE
      ANDROID APPLE EMSCRIPTEN MSVC UNIX)
    if(words)
      message(FATAL_ERROR "${file} needs quotes around \"\${${words}}\" in: ${line}")
    endif()
  endforeach()
  file(STRINGS "${file}" lines REGEX "^[ ]*(get_property|_targets_property|set|foreach)[(]")
  foreach(line IN LISTS lines)
    if(line MATCHES "^[ ]*get_property" AND NOT file MATCHES "/properties[.]cmake$")
      message(FATAL_ERROR "${file} reads a property without _targets_property(): ${line}")
    elseif(line MATCHES "[(]([a-z][a-z0-9_]*)[ )]")
      list(APPEND junk "-D${CMAKE_MATCH_1}=junk")
    endif()
  endforeach()
endforeach()
list(REMOVE_DUPLICATES junk)
list(FILTER junk EXCLUDE REGEX "^-Drepo=")

file(REMOVE_RECURSE "${work}")
foreach(arguments
    "-S;${CMAKE_CURRENT_LIST_DIR};-B;${work};-Drepo=${repo};-DCMAKE_BUILD_TYPE=Release;${junk}"
    "--build;${work};--config;Release;--parallel"
    "--install;${work};--config;Release;--prefix;${work}/installed")
  execute_process(COMMAND "${CMAKE_COMMAND}" ${arguments}
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE output)
  if(NOT result EQUAL 0 OR output MATCHES "junk")
    message(FATAL_ERROR "${output}")
  endif()
endforeach()
file(GLOB_RECURSE installed RELATIVE "${work}/installed" "${work}/installed/*")
list(FILTER installed INCLUDE REGEX "junk")
if(installed)
  message(FATAL_ERROR "The package has ${installed}")
endif()

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/python.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/inputs.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/output_paths.cmake")

# With this, CMake translates the paths in a dependency file for the generator.
cmake_policy(SET CMP0116 NEW)

function(_targets_relative_destination path)
  string(REPLACE "\\" "/" path "${path}")
  if(IS_ABSOLUTE "${path}" OR path MATCHES "(^|/)[.][.](/|$)" OR path MATCHES "[$]<")
    message(FATAL_ERROR "Expected relative installation destination, got '${path}'")
  endif()
endfunction()

# Stop if two different files get the same place. key says which set of places path belongs to.
# ARGN can add advice.
function(_targets_claim key path source)
  string(SHA256 slot "${key}/${path}")
  _targets_property(previous GLOBAL PROPERTY "_targets_path_${slot}")
  if(previous AND NOT previous STREQUAL source)
    message(FATAL_ERROR
      "${context} has two files for ${path}: ${previous} and ${source}. Give one of them another "
      "name or folder. ${ARGN}")
  endif()
  set_property(GLOBAL PROPERTY "_targets_path_${slot}" "${source}")
endfunction()

# Remember that the calling targets_resources() copies src, one of the FILES or DIRECTORIES
# that kind names, to dest below the directory of item.
macro(_targets_add_resource kind src dest)
  set(path "${r_DESTINATION}/${dest}")
  cmake_path(NORMAL_PATH path)
  _targets_claim("data/${item}" "${path}" "${src}")
  math(EXPR count "${count}+1")
  set_target_properties("${item}" PROPERTIES TARGETS_RESOURCE_COUNT "${count}"
    TARGETS_RESOURCE_${count} "${src}" TARGETS_DEST_${count} "${path}" TARGETS_KIND_${count} ${kind})
  set_property(TARGET "${item}" APPEND PROPERTY TARGETS_RUNTIME_RESOURCES "${src}")
  if("${kind}" STREQUAL "FILES")
    list(APPEND files "${src}")
    string(APPEND list "file\t${src}\t$<TARGET_FILE_DIR:${item}>/${path}\n")
  else()
    list(APPEND folders "${src}")
    string(APPEND list "directory\t${src}\t$<TARGET_FILE_DIR:${item}>/${path}\n")
  endif()
endmacro()

# Remove the copies of targets, or of targets_resources() calls, that the project had when CMake
# ran the last time and no longer has.
function(_targets_forget_resources)
  _targets_glob_path(root "${CMAKE_BINARY_DIR}")
  file(GLOB lists "${root}/_targets/resources-*/*.txt")
  _targets_property(stages GLOBAL PROPERTY _targets_stages)
  set(stale "")
  foreach(list IN LISTS lists)
    get_filename_component(stage "${list}" NAME_WLE)
    if(NOT stage IN_LIST stages)
      list(APPEND stale "${list}")
    endif()
  endforeach()
  if(stale)
    _targets_python(python)
    execute_process(COMMAND "${python}" -I -S -B
      "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/stage_files.py" --forget ${stale})
  endif()
endfunction()

# Copy files and directories beside the program or library that TARGET builds, now and whenever
# they change. A directory keeps its name and its structure, and what a genrule() makes keeps
# the path that the rule gives it. A copy that is no longer listed is removed.
#
# One command copies everything that a call lists. Its dependency file names each source, each
# directory and each copy, so with Ninja it runs when a file is edited, added or removed on
# either side. Elsewhere it runs in every build and compares sizes and times: Visual Studio
# always does that, and so do directories with Make, which never forgets a file that is gone, and
# on Windows, which does not keep the time of a directory up to date where Ninja reads it.
function(targets_resources)
  cmake_parse_arguments(PARSE_ARGV 0 r "" "TARGET;DESTINATION" "FILES;DIRECTORIES")
  _targets_check(targets_resources r FILES DIRECTORIES)
  if(NOT r_TARGET OR NOT (r_FILES OR r_DIRECTORIES))
    message(FATAL_ERROR "targets_resources requires TARGET and FILES or DIRECTORIES")
  endif()
  if(NOT TARGET "${r_TARGET}")
    _targets_property(skipped GLOBAL PROPERTY "_targets_skipped_${r_TARGET}")
    if(skipped)
      return()
    endif()
    message(FATAL_ERROR "targets_resources: there is no target ${r_TARGET} so far. Declare it first.")
  endif()
  _targets_pick_platforms(r FILES DIRECTORIES)
  if("${r_FILES}${r_DIRECTORIES}" STREQUAL "")
    return()
  endif()
  if(NOT r_DESTINATION)
    set(r_DESTINATION ".")
  endif()
  _targets_relative_destination("${r_DESTINATION}")
  get_target_property(item "${r_TARGET}" NAME)
  set(context "targets_resources: ${item}")
  _targets_property(count TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT)
  if(NOT count)
    set(count 0)
  endif()
  math(EXPR first "${count}+1")
  foreach(name list files folders stamps generators)
    set(${name} "")
  endforeach()
  foreach(kind FILES DIRECTORIES)
    foreach(entry IN LISTS r_${kind})
      _targets_find_generator(generator "${item}" "${entry}" "${CMAKE_CURRENT_SOURCE_DIR}")
      if(generator)
        list(APPEND generators "${generator}")
        _targets_property(base TARGET "${generator}" PROPERTY BINARY_DIR)
        _targets_property(stamp TARGET "${generator}" PROPERTY TARGETS_GENERATED_STAMPS)
        list(APPEND stamps ${stamp})
        foreach(made FILES DIRECTORIES)
          _targets_property(paths TARGET "${generator}" PROPERTY TARGETS_GENERATED_${made})
          foreach(src IN LISTS paths)
            file(RELATIVE_PATH name "${base}" "${src}")
            if(name MATCHES "^[.][.]")
              get_filename_component(name "${src}" NAME)
            endif()
            _targets_add_resource(${made} "${src}" "${name}")
          endforeach()
        endforeach()
        continue()
      endif()
      get_filename_component(src "${entry}" ABSOLUTE)
      get_filename_component(name "${src}" NAME)
      if(kind STREQUAL "DIRECTORIES" AND NOT IS_DIRECTORY "${src}")
        message(FATAL_ERROR "targets_resources: directory missing: ${src}")
      elseif(kind STREQUAL "FILES" AND IS_DIRECTORY "${src}")
        message(FATAL_ERROR
          "${context} lists the folder ${src} under FILES. It belongs under DIRECTORIES.")
      endif()
      _targets_find_makers(makers "${src}")
      list(APPEND generators ${makers})
      _targets_add_resource(${kind} "${src}" "${name}")
    endforeach()
  endforeach()
  _targets_install_later_data("${item}" ${first})

  # The name does not depend on the entries, so that a build finds the copies of the last one.
  _targets_property(call TARGET "${item}" PROPERTY TARGETS_RESOURCE_CALLS)
  if(NOT call)
    set(call 0)
  endif()
  math(EXPR call "${call}+1")
  set_property(TARGET "${item}" PROPERTY TARGETS_RESOURCE_CALLS "${call}")
  set(stage "_targets_resources_${item}_${call}")
  set_property(GLOBAL APPEND PROPERTY _targets_stages "${stage}")
  # CMP0112 NEW lets the stage target refer to the output directory without a cycle.
  # In one folder, so that a target can see what others list for the same place.
  set(base "${CMAKE_BINARY_DIR}/_targets/resources-$<CONFIG>/${stage}")
  file(GENERATE OUTPUT "${base}.txt" CONTENT "$<TARGET_FILE_DIR:${item}>\n${list}")
  _targets_python(python)
  set(script "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/stage_files.py")
  set(command COMMAND "${python}" -I -S -B "${script}"
    "${base}.txt" "${base}.staged" "${base}.d")
  set(stamped "Ninja|Makefiles")
  if(folders AND CMAKE_HOST_WIN32)
    set(stamped "^$")
  elseif(folders)
    set(stamped "Ninja")
  endif()
  if(CMAKE_GENERATOR MATCHES "${stamped}")
    _targets_depfile(depfile "${base}.d")
    add_custom_command(OUTPUT "${base}.staged" ${command}
      DEPENDS "${script}" "${base}.txt" ${files} ${stamps}
      DEPFILE "${depfile}"
      COMMENT "Copying the data of ${item}"
      VERBATIM)
    add_custom_target("${stage}" DEPENDS "${base}.staged")
  else()
    # Visual Studio would print this in every build.
    set(comment "")
    if(NOT CMAKE_GENERATOR MATCHES "Visual Studio")
      set(comment COMMENT "Checking the data of ${item}")
    endif()
    add_custom_target("${stage}" ${command} DEPENDS ${files} ${stamps} ${comment} VERBATIM)
  endif()
  if(generators)
    add_dependencies("${stage}" ${generators})
  endif()
  _targets_helper("${stage}")
  add_dependencies("${item}" "${stage}")
endfunction()

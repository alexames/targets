include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/python.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/inputs.cmake")

# With this, CMake translates the paths in a dependency file for the generator.
cmake_policy(SET CMP0116 NEW)

function(_targets_relative_destination path)
  string(REPLACE "\\" "/" path "${path}")
  if(IS_ABSOLUTE "${path}" OR path MATCHES "(^|/)[.][.](/|$)" OR path MATCHES "[$]<")
    message(FATAL_ERROR "Expected relative installation destination, got '${path}'")
  endif()
endfunction()

function(_targets_claim key path source)
  string(SHA256 slot "${key}/${path}")
  get_property(previous GLOBAL PROPERTY "_targets_path_${slot}")
  if(previous AND NOT previous STREQUAL source)
    message(FATAL_ERROR "Conflicting files at ${path}: ${previous} and ${source}")
  endif()
  set_property(GLOBAL PROPERTY "_targets_path_${slot}" "${source}")
endfunction()

# Copy files and directories beside the program or library that TARGET builds, now and whenever
# they change. A directory keeps its name and its structure.
#
# One command copies everything that a call lists. Its dependency file names each source, each
# directory and each copy, so with Ninja it runs when a file is edited, added or removed on
# either side. Elsewhere it runs in every build and compares sizes and times: Visual Studio
# always does that, and so do directories with Make, which never forgets a file that is gone, and
# on Windows, which does not keep the time of a directory up to date where Ninja reads it.
function(targets_resources)
  cmake_parse_arguments(PARSE_ARGV 0 r "" "TARGET;DESTINATION" "FILES;DIRECTORIES")
  _targets_check(targets_resources r)
  if(NOT TARGET "${r_TARGET}" OR NOT (r_FILES OR r_DIRECTORIES))
    message(FATAL_ERROR "targets_resources requires TARGET and FILES or DIRECTORIES")
  endif()
  if(NOT r_DESTINATION)
    set(r_DESTINATION ".")
  endif()
  _targets_relative_destination("${r_DESTINATION}")
  get_target_property(item "${r_TARGET}" NAME)
  get_property(count TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT)
  if(NOT count)
    set(count 0)
  endif()
  set(list "")
  set(files "")
  foreach(entry IN LISTS r_FILES r_DIRECTORIES)
    get_filename_component(src "${entry}" ABSOLUTE)
    get_filename_component(name "${src}" NAME)
    set(dest "${r_DESTINATION}/${name}")
    cmake_path(NORMAL_PATH dest)
    _targets_claim("data/${item}" "${dest}" "${src}")
    math(EXPR count "${count}+1")
    set_property(TARGET "${item}" PROPERTY TARGETS_RESOURCE_${count} "${src}")
    set_property(TARGET "${item}" PROPERTY TARGETS_DEST_${count} "${dest}")
    set_property(TARGET "${item}" APPEND PROPERTY TARGETS_RUNTIME_RESOURCES "${src}")
    set(kind file)
    if(entry IN_LIST r_DIRECTORIES)
      set(kind directory)
      if(NOT IS_DIRECTORY "${src}")
        message(FATAL_ERROR "targets_resources: directory missing: ${src}")
      endif()
    else()
      list(APPEND files "${src}")
    endif()
    string(APPEND list "${kind}\t${src}\t$<TARGET_FILE_DIR:${item}>/${dest}\n")
  endforeach()
  set_property(TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT "${count}")

  # CMP0112 NEW lets the stage target refer to the output directory without a cycle.
  set(stage "_targets_resources_${item}_${count}")
  # In one folder, so that a target can see what others list for the same place.
  set(base "${CMAKE_BINARY_DIR}/_targets/resources-$<CONFIG>/${stage}")
  file(GENERATE OUTPUT "${base}.txt" CONTENT "${list}")
  _targets_python(python)
  set(script "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/stage_files.py")
  set(command COMMAND "${python}" -I -S -B "${script}"
    "${base}.txt" "${base}.staged" "${base}.d")
  set(generators "Ninja|Makefiles")
  if(r_DIRECTORIES AND CMAKE_HOST_WIN32)
    set(generators "^$")
  elseif(r_DIRECTORIES)
    set(generators "Ninja")
  endif()
  if(CMAKE_GENERATOR MATCHES "${generators}")
    add_custom_command(OUTPUT "${base}.staged" ${command}
      DEPENDS "${script}" "${base}.txt" ${files}
      DEPFILE "${base}.d"
      COMMENT "Copying the data of ${item}"
      VERBATIM)
    add_custom_target("${stage}" DEPENDS "${base}.staged")
  else()
    add_custom_target("${stage}" ${command} DEPENDS ${files} VERBATIM)
  endif()
  _targets_helper("${stage}")
  add_dependencies("${item}" "${stage}")
endfunction()

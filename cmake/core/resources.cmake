include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/python.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/inputs.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/output_paths.cmake")

# With this, CMake translates the paths in a dependency file for the generator.
cmake_policy(SET CMP0116 NEW)

# Stop if a folder is not below the one that a package or a target has for its files. The calling
# rule has set context.
function(_targets_relative_destination path)
  string(REPLACE "\\" "/" path "${path}")
  if(IS_ABSOLUTE "${path}" OR path MATCHES "(^|/)[.][.](/|$)" OR path MATCHES "[$]<")
    message(FATAL_ERROR
      "${context} has the destination '${path}'. It has to be a relative path, without '..' and "
      "without generator expressions.")
  endif()
endfunction()

# Stop if two different files get the same place. key says which set of places path belongs to.
# ARGN can add advice.
function(_targets_claim key path source)
  string(SHA256 slot "${key}/${path}")
  _targets_property(previous GLOBAL PROPERTY "_targets_path_${slot}")
  if(previous AND NOT previous STREQUAL source)
    string(CONCAT advice ${ARGN})
    message(FATAL_ERROR
      "${context} has two files for ${path}: ${previous} and ${source}. Give one of them another "
      "name or folder. ${advice}")
  endif()
  set_property(GLOBAL PROPERTY "_targets_path_${slot}" "${source}")
endfunction()

# Remember that the calling function copies src to dest below the directory of item. kind is FILES or
# DIRECTORIES. For a generator expression, a star ends dest, because the value names the copies.
macro(_targets_add_resource kind src dest)
  set(path "${destination}/${dest}")
  cmake_path(NORMAL_PATH path)
  math(EXPR count "${count}+1")
  set_target_properties("${item}" PROPERTIES TARGETS_RESOURCE_COUNT "${count}"
    TARGETS_RESOURCE_${count} "${src}" TARGETS_DEST_${count} "${path}" TARGETS_KIND_${count} ${kind})
  set_property(TARGET "${item}" APPEND PROPERTY TARGETS_RUNTIME_RESOURCES "${src}")
  if("${kind}" STREQUAL "FILES")
    set(word file)
    list(APPEND files "${src}")
  else()
    set(word directory)
    list(APPEND folders "${src}")
  endif()
  if("${dest}" MATCHES "[*]$" AND "${src}" MATCHES "[$]<")
    set(word any)
    string(REGEX REPLACE "/?[*]$" "" path "${path}")
  else()
    _targets_claim("data/${item}" "${path}" "${src}")
  endif()
  string(APPEND list "${word}\t${src}\t$<TARGET_FILE_DIR:${item}>/${path}\n")
endmacro()

# Remove the copies of targets, or of targets_resources() calls, that the project had when CMake
# ran the last time and no longer has.
function(_targets_forget_resources)
  _targets_glob_path(root "${CMAKE_BINARY_DIR}")
  file(GLOB lists "${root}/_targets/resources*/*.txt")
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

# Let programs and plugins that others have as data find their libraries in the build directory. With
# REPRODUCIBLE, a program looks for them relative to its own folder, which is another one for a copy.
function(_targets_settle_copied_programs)
  _targets_property(names GLOBAL PROPERTY _targets_copied_programs)
  foreach(name IN LISTS names)
    if(TARGET "${name}")
      get_target_property(name "${name}" NAME)
      get_target_property(imported "${name}" IMPORTED)
      if(NOT imported)
        set_property(TARGET "${name}" PROPERTY BUILD_RPATH_USE_ORIGIN OFF)
      endif()
    endif()
  endforeach()
endfunction()

# Copy files and directories beside the program or library that TARGET builds, now and whenever
# they change. A directory keeps its name and its structure, and what a genrule() makes keeps
# the path that the rule gives it. A copy that is no longer listed is removed.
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
  if(NOT r_DESTINATION)
    set(r_DESTINATION ".")
  endif()
  get_target_property(item "${r_TARGET}" NAME)
  set(context "targets_resources: '${item}'")
  _targets_relative_destination("${r_DESTINATION}")
  _targets_copy_resources("${r_DESTINATION}" "${r_FILES}" "${r_DIRECTORIES}")
endfunction()

# Copy the entries of the lists given_FILES and given_DIRECTORIES to a folder below the directory
# of the target item. The caller sets item, and context, which opens every message.
#
# One command copies everything that a call lists. Its dependency file names each source, each
# directory and each copy, so with Ninja it runs when a file is edited, added or removed on
# either side. Elsewhere it runs in every build and compares sizes and times: Visual Studio
# always does that, and so do directories with Make, which never forgets a file that is gone, and
# on Windows, which does not keep the time of a directory up to date where Ninja reads it. The
# script also asks for that where another build or configuration can replace the copies.
function(_targets_copy_resources destination given_FILES given_DIRECTORIES)
  if("${given_FILES}${given_DIRECTORIES}" STREQUAL "")
    return()
  endif()
  get_target_property(type "${item}" TYPE)
  if(NOT type MATCHES "^(EXECUTABLE|(STATIC|SHARED|MODULE)_LIBRARY)$")
    message(FATAL_ERROR
      "${context} cannot have data. Its type is ${type}, so the build makes no program or library "
      "that the data could be beside. Give it to the program that reads it.")
  endif()
  _targets_property(count TARGET "${item}" PROPERTY TARGETS_RESOURCE_COUNT)
  if(NOT count)
    set(count 0)
  endif()
  math(EXPR first "${count}+1")
  foreach(name list files folders stamps generators rules later programs)
    set(${name} "")
  endforeach()
  foreach(kind FILES DIRECTORIES)
    set(entries "")
    _targets_separate(given_${kind} FILES)
    foreach(entry IN LISTS given_${kind})
      _targets_find_generator(generator "${item}" "${entry}" "${CMAKE_CURRENT_SOURCE_DIR}")
      if(NOT generator)
        list(APPEND entries "${entry}")
        continue()
      endif()
      list(APPEND generators "${generator}")
      _targets_property(stamp TARGET "${generator}" PROPERTY TARGETS_GENERATED_STAMPS)
      list(APPEND stamps ${stamp})
      foreach(made FILES DIRECTORIES)
        _targets_made_entries(paths "${generator}" ${made})
        foreach(src name IN ZIP_LISTS paths paths_names)
          _targets_add_resource(${made} "${src}" "${name}")
        endforeach()
      endforeach()
    endforeach()
    _targets_absolute_files(entries "${CMAKE_CURRENT_SOURCE_DIR}" ${entries})
    foreach(src IN LISTS entries)
      if(src MATCHES "[$]<")
        # The build has the value, which can be empty or a list. A folder keeps its name, so a slash
        # behind it means nothing here. In install(DIRECTORY), it would.
        string(REGEX REPLACE "([^,:/])/+(>*)$" "\\1\\2" src "${src}")
        _targets_import_expression_targets("${item}" "${src}")
        _targets_expression_targets(names "${src}")
        _targets_find_makers(makers "${src}")
        list(REMOVE_ITEM names "" "${item}")
        list(APPEND generators ${names})
        list(APPEND rules ${makers})
        if(names_later)
          list(APPEND later "${src}")
        endif()
        if(src MATCHES "[$]<TARGET_FILE:" AND NOT src MATCHES "[$]<TARGET_FILE:[^<>]+>[^,>]")
          list(APPEND programs "${src}")
          string(REGEX MATCHALL "[$]<TARGET_FILE:[^<>]+" copied "${src}")
          list(TRANSFORM copied REPLACE "^[$]<TARGET_FILE:" "")
          set_property(GLOBAL APPEND PROPERTY _targets_copied_programs ${copied})
        endif()
        _targets_can_be_folder(folder "${src}")
        if(folder)
          _targets_add_resource(DIRECTORIES "${src}" "*")
        else()
          _targets_add_resource(FILES "${src}" "*")
        endif()
        continue()
      endif()
      get_filename_component(src "${src}" ABSOLUTE)
      get_filename_component(name "${src}" NAME)
      _targets_is_folder(folder "${src}")
      _targets_find_makers(makers "${src}")
      if(kind STREQUAL "DIRECTORIES" AND NOT (folder AND (makers OR EXISTS "${src}")))
        message(FATAL_ERROR "${context} lists the folder ${src}, which does not exist.")
      elseif(kind STREQUAL "FILES" AND folder)
        message(FATAL_ERROR
          "${context} lists the folder ${src} under FILES. It belongs under DIRECTORIES.")
      endif()
      if(NOT makers AND NOT EXISTS "${src}")
        cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${src}" NORMALIZE generated)
        get_source_file_property(made "${src}" GENERATED)
        if(NOT generated AND NOT made)
          message(FATAL_ERROR
            "${context} lists the file ${src} as data, which does not exist, and no rule before this "
            "one makes it.")
        endif()
      endif()
      list(APPEND rules ${makers})
      _targets_add_resource(${kind} "${src}" "${name}")
    endforeach()
  endforeach()
  list(REMOVE_DUPLICATES rules)
  list(APPEND generators ${rules})
  foreach(rule IN LISTS rules)
    # The build does not know the files in a folder that a rule makes. The stamp tells when they change.
    _targets_property(made TARGET "${rule}" PROPERTY TARGETS_GENERATED_DIRECTORIES)
    if(NOT "${made}" STREQUAL "")
      _targets_property(stamp TARGET "${rule}" PROPERTY TARGETS_GENERATED_STAMPS)
      list(APPEND stamps ${stamp})
    endif()
  endforeach()
  _targets_install_later_data("${item}" ${first})

  # The name does not depend on the entries, so that a build finds the copies of the last one.
  _targets_property(call TARGET "${item}" PROPERTY TARGETS_RESOURCE_CALLS)
  if(NOT call)
    set(call 0)
  else()
    # One command can make files of both. Two targets that are built at the same time would run it
    # twice, so they have to follow each other. For the include checks, _targets_input_map() does it.
    list(APPEND generators "_targets_resources_${item}_${call}")
  endif()
  math(EXPR call "${call}+1")
  set_property(TARGET "${item}" PROPERTY TARGETS_RESOURCE_CALLS "${call}")
  set(stage "_targets_resources_${item}_${call}")
  set_property(GLOBAL APPEND PROPERTY _targets_stages "${stage}")
  # In one folder, so that a target can see what others list for the same place.
  _targets_config_suffix(suffix)
  set(base "${CMAKE_BINARY_DIR}/_targets/resources${suffix}/${stage}")
  file(GENERATE OUTPUT "${base}.txt" CONTENT "$<TARGET_FILE_DIR:${item}>\n${list}")
  _targets_python(python)
  set(script "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/stage_files.py")
  _targets_depfile(depfile "${base}.d")
  set(output "${base}.staged")
  if(CMAKE_GENERATOR MATCHES "Makefiles")
    # Older versions of CMake keep every file that a dependency file has ever named for an output, and
    # Make runs the command in each build once such a file is gone. So another list has another output.
    string(MD5 hash "${CMAKE_BUILD_TYPE}${list}")
    string(SUBSTRING "${hash}" 0 8 hash)
    set(output "${base}-${hash}.staged")
  endif()
  set(command COMMAND "${python}" -I -S -B "${script}" "${base}.txt" "${output}" "${depfile}")
  _targets_setting(stage_runtime_dlls STAGE_RUNTIME_DLLS ON)
  if(programs AND WIN32 AND stage_runtime_dlls AND CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
    # A copy looks for its DLLs in its own folder. They stay when the data changes, because the
    # program of that folder can need them, too. If this command named that folder, it would wait for
    # the target in projects with a minimum version before 3.19, and the target waits for it.
    set(kind "$<TARGET_PROPERTY:\\1,TYPE>")
    set(loaded "$<OR:$<STREQUAL:${kind},EXECUTABLE>,$<STREQUAL:${kind},SHARED_LIBRARY>")
    string(APPEND loaded ",$<STREQUAL:${kind},MODULE_LIBRARY>>")
    set(ours "$<NOT:$<BOOL:$<TARGET_PROPERTY:\\1,IMPORTED>>>")
    list(TRANSFORM programs REPLACE "[$]<TARGET_FILE:([^<>]+)>"
      "$<$<AND:${ours},${loaded}>:$<TARGET_RUNTIME_DLLS:\\1>>")
    list(APPEND command COMMAND "${python}" -I -S -B "${script}"
      --beside "${base}.txt" "./${destination}" ${programs} COMMAND_EXPAND_LISTS)
  endif()
  set(stamped "Ninja|Makefiles")
  _targets_takes_depfile(takes_depfile)
  if(NOT takes_depfile OR (folders AND CMAKE_HOST_WIN32))
    set(stamped "^$")
  elseif(folders)
    set(stamped "Ninja")
  endif()
  if(CMAKE_GENERATOR MATCHES "${stamped}")
    add_custom_command(OUTPUT "${output}" ${command}
      DEPENDS "${script}" "${base}.txt" ${files} ${stamps}
      DEPFILE "${depfile}"
      COMMENT "Copying the data of ${item}"
      VERBATIM)
    add_custom_target("${stage}" DEPENDS "${output}")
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
  if(later)
    _targets_at_end_of("${CMAKE_SOURCE_DIR}" _targets_order_after "${stage}" ${later})
  endif()
  _targets_helper("${stage}")
  add_dependencies("${item}" "${stage}")
endfunction()

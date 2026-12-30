# What flatbuffer_cpp_library() and protobuf_cpp_library() share: finding the schemas that a
# compiler has to see, and naming the generated files after them.

include_guard(GLOBAL)

# Sort the schemas FILES by their directory below ROOT. This sets DIRECTORIES_VAR to those
# directories, files_<directory> to the schemas of each, and OUTSIDE_VAR to those that are
# somewhere else. Schemas that a rule makes are in the build tree, where ROOT has a counterpart.
# ROOTS_VAR is set to ROOT, and to the counterpart if it has any of them.
function(_targets_sort_schemas ROOT FILES DIRECTORIES_VAR OUTSIDE_VAR ROOTS_VAR)
  set(roots "${ROOT}")
  cmake_path(IS_PREFIX PROJECT_SOURCE_DIR "${ROOT}" NORMALIZE inside)
  if(inside)
    file(RELATIVE_PATH relative "${PROJECT_SOURCE_DIR}" "${ROOT}")
    get_filename_component(generated "${relative}" ABSOLUTE BASE_DIR "${PROJECT_BINARY_DIR}")
    # It comes first, because the build tree can be inside of the source tree.
    list(PREPEND roots "${generated}")
  endif()
  set(directories "")
  set(outside "")
  set(used "${ROOT}")
  foreach(file IN LISTS FILES)
    get_filename_component(folder "${file}" DIRECTORY)
    set(directory "")
    foreach(root IN LISTS roots)
      cmake_path(IS_PREFIX root "${folder}" NORMALIZE inside)
      if(inside)
        file(RELATIVE_PATH directory "${root}" "${folder}")
        if(directory STREQUAL "")
          set(directory ".")
        endif()
        list(APPEND used "${root}")
        break()
      endif()
    endforeach()
    if(directory STREQUAL "")
      list(APPEND outside "${file}")
      continue()
    endif()
    if(NOT directory IN_LIST directories)
      list(APPEND directories "${directory}")
      set(files "")
    else()
      set(files "${files_${directory}}")
    endif()
    list(APPEND files "${file}")
    set(files_${directory} "${files}")
    set(files_${directory} "${files}" PARENT_SCOPE)
  endforeach()
  list(REMOVE_DUPLICATES used)
  set(${DIRECTORIES_VAR} "${directories}" PARENT_SCOPE)
  set(${OUTSIDE_VAR} "${outside}" PARENT_SCOPE)
  set(${ROOTS_VAR} "${used}" PARENT_SCOPE)
endfunction()

# The compilers run in CMAKE_BINARY_DIR. There, all paths into the source tree start alike, and
# protoc takes a schema only if its path starts like that of a folder that it searches.

# Set OUT_VAR to the names that the schema PATH imports or includes.
function(_targets_schema_imports OUT_VAR PATH)
  file(READ "${PATH}" text)
  # No name of a schema has an escaped character. The others would split or join elements of a list.
  string(REGEX REPLACE "\\\\[^\n]" "" text "${text}")
  foreach(character "\\" ";" "[" "]")
    string(REPLACE "${character}" "," text "${text}")
  endforeach()
  # A string can have what looks like a comment, and the other way round, so list all words, strings,
  # comments and signs in their order. The patterns repeat a set of characters rather than a group,
  # which would use up the stack of CMake in a long comment.
  string(REGEX MATCHALL
    "[A-Za-z0-9_]+|\"[^\"\n]*\"|'[^'\n]*'|//[^\n]*|/[*][^*]*[*]+([^/*][^*]*[*]+)*/|[^ \t\r\n]"
    words "${text}")
  list(FILTER words EXCLUDE REGEX "^(//|/[*]|(public|weak|option)$)")
  string(REGEX MATCHALL "(^|;)(import|include);[\"'][^;]*" names "${words}")
  list(FILTER names INCLUDE REGEX "^[\"']")
  string(REGEX REPLACE "[\"']" "" names "${names}")
  set(${OUT_VAR} "${names}" PARENT_SCOPE)
endfunction()

# Set OUT_VAR to the schemas that a compiler may read for FILES: those, all that the dependencies
# are made from, and what they import from IMPORT_DIRS. It runs in a folder with nothing else, so
# an undeclared import cannot go unnoticed. ARGN lists the directories that it searches. Looking
# for the imports here as well says which declaration is missing, and does so before the build.
# OUTSIDE lists those of the FILES whose code no schema from another directory can include.
function(_targets_schema_inputs OUT_VAR CONTEXT FILES DEPENDENCIES IMPORT_DIRS OUTSIDE)
  set(allowed "${FILES}")
  set(closure "${FILES}")
  foreach(dep IN LISTS DEPENDENCIES)
    if(TARGET "${dep}")
      _targets_property(direct TARGET "${dep}" PROPERTY TARGETS_SCHEMAS)
      _targets_property(all TARGET "${dep}" PROPERTY TARGETS_SCHEMA_INPUTS)
      list(APPEND allowed ${direct})
      list(APPEND closure ${all})
      if(direct AND NOT "${OUTSIDE}" STREQUAL "")
        list(REMOVE_ITEM OUTSIDE ${direct})
      endif()
    endif()
  endforeach()
  list(REMOVE_DUPLICATES closure)

  # A link can give a file two names.
  set(real "")
  foreach(path IN LISTS allowed)
    if(EXISTS "${path}")
      file(REAL_PATH "${path}" path)
      list(APPEND real "${path}")
    endif()
  endforeach()
  set(pending "${FILES}")
  while(pending)
    list(POP_FRONT pending path)
    # What the build makes can be out of date now, or missing.
    _targets_find_makers(maker "${path}")
    get_source_file_property(generated "${path}" GENERATED)
    if(maker OR generated OR NOT EXISTS "${path}")
      foreach(root IN LISTS IMPORT_DIRS)
        # It can import any of these.
        _targets_glob_path(pattern "${root}")
        get_filename_component(extension "${path}" LAST_EXT)
        file(GLOB_RECURSE files CONFIGURE_DEPENDS "${pattern}/*${extension}")
        list(FILTER files EXCLUDE REGEX "/_targets/run/")  # An interrupted build leaves copies.
        list(APPEND closure ${files})
      endforeach()
      list(REMOVE_DUPLICATES closure)
      continue()
    endif()
    if(IMPORT_DIRS)
      # Which files the compiler needs from there depends on the text of the schemas.
      set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${path}")
    endif()
    # A command that CMake does not know of can have made this one. The compiler reports a problem.
    cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${path}" NORMALIZE uncertain)
    _targets_schema_imports(names "${path}")
    foreach(name IN LISTS names)
      set(roots "${ARGN}")
      get_filename_component(parent "${path}" DIRECTORY)
      if(path MATCHES "[.]fbs$")
        list(PREPEND roots "${parent}")
      endif()
      set(found "")
      foreach(root IN LISTS roots)
        get_filename_component(candidate "${root}/${name}" ABSOLUTE)
        if(candidate IN_LIST allowed)
          set(found "${candidate}")
          break()
        elseif(EXISTS "${candidate}")
          file(REAL_PATH "${candidate}" found)
          if(NOT found IN_LIST real AND root IN_LIST IMPORT_DIRS)
            if(NOT candidate IN_LIST closure)
              list(APPEND closure "${candidate}")
              list(APPEND pending "${candidate}")
            endif()
          elseif(NOT found IN_LIST real AND NOT uncertain)
            set(advice "Declare it, or list the target that does under DEPENDENCIES.")
            targets_get_file_owner(FILE "${candidate}" OUTPUT owners)
            if(owners)
              string(REPLACE ";" " or " owners "${owners}")
              set(advice "Add ${owners} to DEPENDENCIES.")
            endif()
            message(FATAL_ERROR "${CONTEXT}: ${path} imports the undeclared schema ${candidate}. ${advice}")
          endif()
          break()
        endif()
      endforeach()
      if(found STREQUAL "")
        if(NOT uncertain AND NOT name MATCHES "^google/protobuf/")  # protoc brings these.
          string(REPLACE ";" ", " roots "${roots}")
          message(FATAL_ERROR "${CONTEXT}: ${path} imports ${name}, which is in none of ${roots}.")
        endif()
        continue()
      endif()
      get_filename_component(folder "${found}" DIRECTORY)
      if(found IN_LIST OUTSIDE AND NOT folder STREQUAL parent)
        message(FATAL_ERROR
          "${CONTEXT}: ${path} includes ${found}, which is outside of SCHEMA_ROOT_DIR. Choose one "
          "that holds both, or make a library of its own from ${found}.")
      endif()
    endforeach()
  endwhile()
  set(${OUT_VAR} "${closure}" PARENT_SCOPE)
endfunction()

# Run a compiler for the schemas in FILES, and set made_files to what it makes: for each schema, its
# path in PLACES with each of the ENDINGS. ARGN is the rest of a genrule() call, and the schemas
# follow its last argument. Each run starts with copies of everything that it may read, so one takes
# many schemas, but no more than fit into a command on Windows.
function(_targets_compile_schemas CONTEXT ITEM FILES PLACES ENDINGS)
  set(all "")
  while(NOT "${FILES}" STREQUAL "")
    set(outputs "")
    list(SUBLIST PLACES 0 50 places)
    foreach(place IN LISTS places)
      foreach(ending IN LISTS ENDINGS)
        list(APPEND outputs "${place}${ending}")
      endforeach()
    endforeach()
    list(SUBLIST FILES 0 50 files)
    _targets_generate("${CONTEXT}" "${ITEM}" OUTPUTS ${outputs} ${ARGN} ${files})
    list(APPEND all ${made_files})
    foreach(list FILES PLACES)
      list(LENGTH ${list} count)
      if(count GREATER 50)
        list(SUBLIST ${list} 50 -1 ${list})
      else()
        set(${list} "")
      endif()
    endforeach()
  endwhile()
  set(made_files "${all}" PARENT_SCOPE)
endfunction()

# Record the schemas FILES of the library ITEM for the libraries that depend on it. INPUTS is
# what _targets_schema_inputs() reported.
function(_targets_publish_schemas ITEM FILES INPUTS)
  set_target_properties("${ITEM}" PROPERTIES
    TARGETS_SCHEMAS "${FILES}"
    TARGETS_SCHEMA_INPUTS "${INPUTS}")
  _targets_record_files("${ITEM}" ${FILES})
endfunction()

# Show the files in ARGN with the library ITEM in an IDE, as a tree below ROOT called GROUP.
function(_targets_show_files ITEM GROUP ROOT)
  target_sources("${ITEM}" PRIVATE ${ARGN})
  # source_group(TREE) fails for a file that is not below its root.
  _targets_partition_files_by_root("${ROOT}" inside outside ${ARGN})
  if(inside)
    source_group(TREE "${ROOT}" PREFIX "${GROUP}" FILES ${inside})
  endif()
  if(outside)
    source_group("${GROUP}" FILES ${outside})
  endif()
endfunction()

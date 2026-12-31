# Resolve a namespaced dependency label to the subdirectory that declares it, and
# add_subdirectory() that directory on demand, with circular-import detection.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/../core/expressions.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/output_paths.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/properties.cmake")

# Report in out_var the root that maps a namespaced label to a subdirectory: the source tree
# for _targets_source_root, the matching binary tree for _targets_binary_root.
#
# Both are recomputed on every call rather than cached, so each project in a multi-project
# tree resolves its imports against its OWN Source directory -- a value frozen at
# module-include time would be the first project's, and a Targets project embedded via
# add_subdirectory/FetchContent would then look for its subdirectories in the wrong tree.
# An explicit TARGETS_SOURCE_DIR / TARGETS_BINARY_DIR set by the consumer still wins;
# otherwise each derives from the *enclosing* project.
function(_targets_source_root out_var)
  if(DEFINED _targets_${PROJECT_BINARY_DIR}_SOURCE_ROOT)
    set(${out_var} "${_targets_${PROJECT_BINARY_DIR}_SOURCE_ROOT}" PARENT_SCOPE)
  elseif(TARGETS_SOURCE_DIR)
    set(${out_var} "${TARGETS_SOURCE_DIR}" PARENT_SCOPE)
  else()
    set(${out_var} "${PROJECT_SOURCE_DIR}/Source" PARENT_SCOPE)
  endif()
endfunction()

function(_targets_binary_root out_var)
  if(DEFINED _targets_${PROJECT_BINARY_DIR}_BINARY_ROOT)
    set(${out_var} "${_targets_${PROJECT_BINARY_DIR}_BINARY_ROOT}" PARENT_SCOPE)
  elseif(TARGETS_BINARY_DIR)
    set(${out_var} "${TARGETS_BINARY_DIR}" PARENT_SCOPE)
  else()
    set(${out_var} "${PROJECT_BINARY_DIR}/Source" PARENT_SCOPE)
  endif()
endfunction()

# add_subdirectory() the source root's subdirectory, once per configure. target names the
# target whose dependency triggered the import, for diagnostics.
#
# A directory already on the import stack means a cycle, and is a FATAL_ERROR that prints the
# chain. A directory that is merely already imported is skipped. A self-reference -- the
# subdirectory currently on top of the stack, which is how two targets in one CMakeLists reach
# each other -- is neither.
#
# FATAL_ERROR when the resolved directory does not exist; a directory with no CMakeLists.txt
# is a WARNING and imports nothing.
function(_targets_import_subdirectory_real target subdirectory)
  _targets_property(imported_stack GLOBAL PROPERTY "TARGETS_IMPORTED_SUBDIRECTORY_STACK_${PROJECT_BINARY_DIR}")

  list(LENGTH imported_stack imported_stack_length)
  set(top "")
  if(imported_stack_length)
    list(GET imported_stack -1 top)
  endif()

  if("${subdirectory}" STREQUAL "${top}")
    # A target naming a sibling declared in the same CMakeLists is not a cycle.
  else()
    list(FIND imported_stack "${subdirectory}" index)
    if(NOT index EQUAL -1)
      message(STATUS "========================================")
      message(STATUS "Circular dependency detected!")
      message(STATUS "========================================")
      message(STATUS "Import chain:")
      set(prefix "   ")
      foreach(directory ${imported_stack})
        if("${directory}" STREQUAL "${subdirectory}")
          set(prefix " .->")
        endif()
        message(STATUS " ${prefix} ${directory}/CMakeLists.txt")
        if("${directory}" STREQUAL "${subdirectory}")
          set(prefix " |  ")
        endif()
      endforeach()
      message(STATUS " '-> ${subdirectory}/CMakeLists.txt")
      message(STATUS "========================================")
      message(FATAL_ERROR "Targets: Circular dependency detected while importing ${subdirectory} for target ${target}")
      return()
    endif()

    list(APPEND imported_stack "${subdirectory}")
    set_property(GLOBAL PROPERTY "TARGETS_IMPORTED_SUBDIRECTORY_STACK_${PROJECT_BINARY_DIR}" ${imported_stack})
  endif()

  _targets_property(imported_list GLOBAL PROPERTY "TARGETS_IMPORTED_SUBDIRECTORY_LIST_${PROJECT_BINARY_DIR}")
  list(FIND imported_list "${subdirectory}" index)

  if(index EQUAL -1)
    list(APPEND imported_list "${subdirectory}")
    set_property(GLOBAL PROPERTY "TARGETS_IMPORTED_SUBDIRECTORY_LIST_${PROJECT_BINARY_DIR}" "${imported_list}")

    _targets_source_root(source_root)
    _targets_binary_root(binary_root)
    set(source_dir "${source_root}/${subdirectory}")
    _targets_build_path(binary_dir "${binary_root}/${subdirectory}" "import_subdirectory")

    if(NOT EXISTS "${source_dir}")
      message(FATAL_ERROR "Targets: import_subdirectory: Target ${target}: Directory does not exist: ${source_dir}")
      return()
    endif()

    if(NOT EXISTS "${source_dir}/CMakeLists.txt")
      message(WARNING "Targets: import_subdirectory: Target ${target}: No CMakeLists.txt in ${source_dir}")
    else()
      add_subdirectory("${source_dir}" "${binary_dir}")
    endif()
  endif()

  if(NOT "${subdirectory}" STREQUAL "${top}")
    list(REMOVE_ITEM imported_stack "${subdirectory}")
    set_property(GLOBAL PROPERTY "TARGETS_IMPORTED_SUBDIRECTORY_STACK_${PROJECT_BINARY_DIR}" ${imported_stack})
  endif()
endfunction()

# Import one subdirectory of the enclosing project's source root, given relative to it.
#
# Imports at most once per configure however many times it is called, and is a FATAL_ERROR on
# a directory that does not exist or that a cycle leads back to.
function(import_subdirectory subdirectory)
  _targets_import_subdirectory_real("<root>" "${subdirectory}")
endfunction()

# Remember that the calling directory names a target of another one, whether or not that has to be
# imported still. Both are relative to the source root. What is outside of it, such as the top-level
# directory, has no label and cannot be imported.
function(_targets_note_import target dependency)
  string(FIND "${dependency}" "${PROJECT_NAME}::" start)
  if(NOT start EQUAL 0)
    return()
  endif()
  string(REPLACE "::" ";" imported "${dependency}")
  list(POP_FRONT imported)
  list(POP_BACK imported)
  list(JOIN imported "/" imported)
  _targets_source_root(root)
  file(RELATIVE_PATH importer "${root}" "${CMAKE_CURRENT_SOURCE_DIR}")
  if("${imported}" STREQUAL "" OR "${importer}" STREQUAL "" OR importer MATCHES "^[.][.](/|$)"
      OR IS_ABSOLUTE "${importer}" OR importer STREQUAL imported)
    return()
  endif()

  set(key "_targets_imports_${PROJECT_BINARY_DIR}")
  _targets_property(importers GLOBAL PROPERTY "${key}")
  if("${importers}" STREQUAL "")
    cmake_language(DEFER DIRECTORY "${PROJECT_SOURCE_DIR}" CALL _targets_check_imports)
  endif()
  if(NOT importer IN_LIST importers)
    set_property(GLOBAL APPEND PROPERTY "${key}" "${importer}")
  endif()
  _targets_property(known GLOBAL PROPERTY "${key}|${importer}")
  if(NOT imported IN_LIST known)
    set_property(GLOBAL APPEND PROPERTY "${key}|${importer}" "${imported}")
    set_property(GLOBAL PROPERTY "${key}|${importer}|${imported}" "${target} needs ${dependency}")
  endif()
endfunction()

# Stop if directories import each other, at the end of the project. While they are read, that only
# shows if one needs a target that the other has not declared yet, so it would depend on the order.
function(_targets_check_imports)
  set(key "_targets_imports_${PROJECT_BINARY_DIR}")
  _targets_property(pending GLOBAL PROPERTY "${key}")
  # Take away what imports nothing that is left. The rest is in a cycle, or leads to one.
  set(count -1)
  list(LENGTH pending left)
  while(NOT left EQUAL count)
    set(count ${left})
    foreach(importer IN LISTS pending)
      _targets_property(imports GLOBAL PROPERTY "${key}|${importer}")
      set(next_${importer} "")
      foreach(imported IN LISTS imports)
        if(imported IN_LIST pending)
          set(next_${importer} "${imported}")
          break()
        endif()
      endforeach()
      if("${next_${importer}}" STREQUAL "")
        list(REMOVE_ITEM pending "${importer}")
      endif()
    endforeach()
    list(LENGTH pending left)
  endwhile()
  if(left EQUAL 0)
    return()
  endif()

  list(GET pending 0 importer)
  set(path "")
  while(NOT importer IN_LIST path)
    list(APPEND path "${importer}")
    set(importer "${next_${importer}}")
  endwhile()
  list(FIND path "${importer}" start)
  list(SUBLIST path ${start} -1 path)
  set(lines "")
  foreach(importer IN LISTS path)
    set(imported "${next_${importer}}")
    _targets_property(reason GLOBAL PROPERTY "${key}|${importer}|${imported}")
    string(APPEND lines "  ${importer} imports ${imported}: ${reason}\n")
  endforeach()
  message(FATAL_ERROR
    "Targets: directories import each other in a circle:\n${lines}"
    "Move what they share into a directory that imports neither of them, or put them together.")
endfunction()

# Import the subdirectories that declare target's namespaced dependencies, so a target can be
# named before the CMakeLists that creates it has been processed. dependencies is one
# semicolon-separated list of labels, quoted at the call site.
#
# A label already resolving to a target is left alone. Otherwise its leading namespace must be
# the *enclosing* project (PROJECT_NAME) rather than the top-level one (CMAKE_PROJECT_NAME),
# which is what lets an embedded subproject's own labels ("SubProj::Core::Lib") match; the
# remaining namespace components are the path under the source root. A label rooted at
# anything else is left for CMake to resolve, since it names a target this project does not
# own.
#
# FATAL_ERROR when a matching label's subdirectory is imported and the target still does not
# exist.
function(import_dependencies target dependencies)
  _targets_whole_expressions(dependencies ${dependencies})
  foreach(dependency IN LISTS dependencies)
    if("${dependency}" MATCHES "[$]<")
      continue()
    elseif("${dependency}" MATCHES "^//([^:]+):([^:/]+)$")
      string(REPLACE "/" "::" folders "${CMAKE_MATCH_1}")
      message(FATAL_ERROR
        "Targets: '${target}' depends on ${dependency}, which is a label of Bazel. Here it is "
        "${PROJECT_NAME}::${folders}::${CMAKE_MATCH_2}, if ${CMAKE_MATCH_1} is a folder of SOURCE_ROOT.")
    endif()
    _targets_note_import("${target}" "${dependency}")
    _targets_property(label GLOBAL PROPERTY "_targets_label_${dependency}")
    if("${dependency}" MATCHES "::" AND NOT TARGET ${dependency} AND NOT label)
      # "MyProject::Core::Math" -> ["MyProject", "Core", "Math"], of which the middle
      # components are the path and the last is the target name.
      string(REPLACE "::" ";" namespace_list "${dependency}")

      list(GET namespace_list 0 root)

      if(root STREQUAL "${PROJECT_NAME}")
        list(POP_FRONT namespace_list)
        list(POP_BACK namespace_list name)

        string(REPLACE ";" "/" relative_dir "${namespace_list}")

        # A file that is being processed declares only what comes before this call. That goes for
        # the top-level one too, whose targets have no directory in their labels.
        _targets_source_root(directory)
        if(relative_dir)
          string(APPEND directory "/${relative_dir}")
        elseif(NOT EXISTS "${directory}/CMakeLists.txt")
          set(directory "${PROJECT_SOURCE_DIR}")
        endif()
        set(advice "Check the name, and any if() around the declaration.")
        if(directory STREQUAL CMAKE_CURRENT_SOURCE_DIR)
          set(advice "Declare it above ${target}, or correct the name.")
        elseif(directory STREQUAL PROJECT_SOURCE_DIR)
          set(advice "Declare it before the directories that use it, or correct the name.")
        else()
          _targets_import_subdirectory_real("${target}" "${relative_dir}")
        endif()

        _targets_property(label GLOBAL PROPERTY "_targets_label_${dependency}")
        if(NOT TARGET ${dependency} AND NOT label)
          message(FATAL_ERROR "Targets: '${target}' depends on ${dependency}, but "
            "${directory}/CMakeLists.txt declares no target ${name}. ${advice}")
        endif()
      endif()
    endif()
  endforeach()
endfunction()

# Remember the directories below dir that the build has so far, whoever added them.
function(_targets_note_directories dir)
  _targets_property(children DIRECTORY "${dir}" PROPERTY SUBDIRECTORIES)
  foreach(child IN LISTS children)
    # One that was there the last time can have more of them now.
    set_property(GLOBAL PROPERTY "_targets_added_${child}" TRUE)
    _targets_note_directories("${child}")
  endforeach()
endfunction()

# Import every subdirectory of dir that holds a CMakeLists.txt, recursively. dir is relative to
# the enclosing project's source root, or an absolute path below it.
#
# Build directories are skipped, and so are this library, if the project has a copy of it, and what
# a directory adds with add_subdirectory(). A directory that calls project() decides by itself what
# of it belongs to the build. Directories are visited in glob order, so a project whose targets
# depend on each other relies on import_dependencies() rather than on this ordering.
function(import_all dir)
  _targets_source_root(source_root)
  get_filename_component(dir "${dir}" ABSOLUTE BASE_DIR "${source_root}")
  if(NOT IS_DIRECTORY "${dir}")
    message(FATAL_ERROR
      "Targets: there is no folder ${dir} to import. Labels and imports start at ${source_root}, "
      "which targets_configure(SOURCE_ROOT <folder>) changes.")
  endif()
  _targets_note_directories("${CMAKE_SOURCE_DIR}")
  _targets_import_below("${dir}")
endfunction()

# This reads source_root of import_all().
function(_targets_import_below dir)
  get_filename_component(library "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../.." ABSOLUTE)
  _targets_glob_path(pattern "${dir}")
  file(GLOB children "${pattern}/*")
  foreach(child IN LISTS children)
    if(NOT IS_DIRECTORY "${child}" OR EXISTS "${child}/CMakeCache.txt"
       OR child STREQUAL CMAKE_BINARY_DIR OR child STREQUAL library)
      continue()
    endif()
    if(EXISTS "${child}/CMakeLists.txt")
      _targets_property(added GLOBAL PROPERTY "_targets_added_${child}")
      if(NOT added)
        file(RELATIVE_PATH relative_path "${source_root}" "${child}")
        import_subdirectory("${relative_path}")
        _targets_note_directories("${child}")
      endif()
      get_directory_property(project DIRECTORY "${child}" DEFINITION PROJECT_SOURCE_DIR)
      if(project STREQUAL child)
        continue()
      endif()
    endif()
    _targets_import_below("${child}")
  endforeach()
endfunction()

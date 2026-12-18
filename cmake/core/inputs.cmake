include_guard(GLOBAL)

# Partition by the declared paths, so removing a declaration cannot leave a
# discoverable header in a previously populated include tree.
function(_targets_header_view output target scope root)
  set(paths "")
  set(files "")
  foreach(path IN LISTS ARGN)
    if(path MATCHES "[$]<" OR path MATCHES "[.](cpp|cxx|cc|c|m|mm|cu)$")
      continue()
    endif()
    file(RELATIVE_PATH name "${root}" "${path}")
    if(IS_ABSOLUTE "${name}" OR name MATCHES "^[.][.](/|$)")
      continue()
    endif()
    list(APPEND paths "${name}")
    list(APPEND files "${path}")
  endforeach()
  string(SHA256 id "${paths}")
  string(SUBSTRING "${id}" 0 12 id)
  set(view "${CMAKE_CURRENT_BINARY_DIR}/_targets/${target}/${scope}-${id}")
  file(MAKE_DIRECTORY "${view}")
  set(generated "")
  foreach(path name IN ZIP_LISTS files paths)
    get_source_file_property(late "${path}" GENERATED)
    if(late OR NOT EXISTS "${path}")
      get_filename_component(folder "${view}/${name}" DIRECTORY)
      add_custom_command(OUTPUT "${view}/${name}"
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${folder}"
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${path}" "${view}/${name}"
        DEPENDS "${path}" VERBATIM)
      list(APPEND generated "${view}/${name}")
    else()
      configure_file("${path}" "${view}/${name}" COPYONLY)
    endif()
  endforeach()
  if(generated)
    add_custom_target("_headers_${target}_${scope}" DEPENDS ${generated})
    add_dependencies("${target}" "_headers_${target}_${scope}")
  endif()
  set_property(TARGET "${target}" PROPERTY TARGETS_${scope}_VIEW "${view}")
  set(${output} "${view}" PARENT_SCOPE)
endfunction()

function(targets_get_file_owner)
  cmake_parse_arguments(PARSE_ARGV 0 q "" "FILE;OUTPUT" "")
  _targets_check(targets_get_file_owner q)
  if(NOT q_FILE OR NOT q_OUTPUT)
    message(FATAL_ERROR "targets_get_file_owner requires FILE and OUTPUT")
  endif()
  cmake_path(ABSOLUTE_PATH q_FILE NORMALIZE OUTPUT_VARIABLE path)
  get_property(owners GLOBAL PROPERTY "_targets_owners_${path}")
  list(REMOVE_DUPLICATES owners)
  set(${q_OUTPUT} "${owners}" PARENT_SCOPE)
endfunction()

function(_targets_record_files target)
  foreach(path IN LISTS ARGN)
    if(path AND NOT path MATCHES "[$]<")
      cmake_path(ABSOLUTE_PATH path NORMALIZE)
      set_property(GLOBAL APPEND PROPERTY "_targets_owners_${path}" "${target}")
    endif()
  endforeach()
endfunction()

# Delay writing the ownership map until forward references and native target
# adjustments have been resolved. Every build configuration gets its own map.
function(_targets_input_map)
  find_program(TARGETS_PYTHON NAMES python3 python NO_CMAKE_FIND_ROOT_PATH REQUIRED)
  get_property(items GLOBAL PROPERTY _targets_checked_items)
  set(content "")
  foreach(item IN LISTS items)
    string(APPEND content "target=${item}\n")
    foreach(key SOURCE_DIR BINARY_DIR PROJECT_SOURCE_DIR PROJECT_BINARY_DIR TARGETS_ALIAS TARGETS_PUBLIC_HEADERS TARGETS_PRIVATE_FILES
        TARGETS_HEADER_ROOT TARGETS_SOURCE_ROOT TARGETS_PUBLIC_VIEW TARGETS_PRIVATE_VIEW
        TARGETS_EXPORT_HEADER TARGETS_GENERATED_FILES TARGETS_PUBLIC_DEPS TARGETS_PRIVATE_DEPS
        TARGETS_PUBLIC_ROOTS TARGETS_PRIVATE_ROOTS)
      get_property(value TARGET "${item}" PROPERTY "${key}")
      string(APPEND content "${key}=${value}\n")
    endforeach()
  endforeach()
  set(map "${CMAKE_BINARY_DIR}/_targets/inputs-$<CONFIG>.txt")
  file(GENERATE OUTPUT "${map}" CONTENT "${content}")
  add_custom_target(targets_audit
    COMMAND "${TARGETS_PYTHON}" -B "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/check_inputs.py" "${map}"
    VERBATIM)
endfunction()

function(_targets_input_record item)
  set_target_properties("${item}" PROPERTIES PROJECT_SOURCE_DIR "${PROJECT_SOURCE_DIR}"
    PROJECT_BINARY_DIR "${PROJECT_BINARY_DIR}")
  get_property(planned GLOBAL PROPERTY _targets_checked_items)
  if(NOT planned)
    cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _targets_input_map)
  endif()
  set_property(GLOBAL APPEND PROPERTY _targets_checked_items "${item}")
endfunction()

function(_targets_check_inputs item)
  _targets_input_record("${item}")
  get_property(headers TARGET "${item}" PROPERTY TARGETS_PUBLIC_HEADERS)
  get_property(private TARGET "${item}" PROPERTY TARGETS_PRIVATE_FILES)
  get_property(export TARGET "${item}" PROPERTY TARGETS_EXPORT_HEADER)
  _targets_record_files("${item}" ${headers} ${private} ${export})
  find_program(TARGETS_PYTHON NAMES python3 python NO_CMAKE_FIND_ROOT_PATH REQUIRED)
  set(checker "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tools/check_inputs.py")
  set(map "${CMAKE_BINARY_DIR}/_targets/inputs-$<CONFIG>.txt")
  set(stamp "${CMAKE_CURRENT_BINARY_DIR}/_targets/${item}/checked-$<CONFIG>")
  add_custom_command(OUTPUT "${stamp}"
    COMMAND "${TARGETS_PYTHON}" -B "${checker}" "${map}" "${item}"
    COMMAND "${CMAKE_COMMAND}" -E touch "${stamp}"
    DEPENDS "${checker}" "${map}" ${private} ${headers} VERBATIM)
  add_custom_target("_check_inputs_${item}" DEPENDS "${stamp}")
  add_dependencies("${item}" "_check_inputs_${item}")

  # Wrap (rather than replace) ccache and other compiler launchers. Ninja
  # already requests /showIncludes on MSVC and consumes the original output.
  get_target_property(kind "${item}" TYPE)
  if(NOT kind STREQUAL "INTERFACE_LIBRARY" AND CMAKE_GENERATOR MATCHES "Ninja|Makefiles")
    if(CMAKE_CXX_COMPILER_ID STREQUAL "MSVC" AND CMAKE_GENERATOR MATCHES "Ninja")
      set(trace "msvc:${CMAKE_CXX_CL_SHOWINCLUDES_PREFIX}")
    elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang" AND NOT MSVC)
      set(trace "gcc")
    else()
      return()
    endif()
    # Older CMake passes launcher generator expressions through literally.
    if(CMAKE_VERSION VERSION_LESS 3.25)
      if(CMAKE_CONFIGURATION_TYPES)
        return()
      endif()
      set(map "${CMAKE_BINARY_DIR}/_targets/inputs-${CMAKE_BUILD_TYPE}.txt")
    endif()
    get_property(previous TARGET "${item}" PROPERTY CXX_COMPILER_LAUNCHER)
    set_property(TARGET "${item}" PROPERTY CXX_COMPILER_LAUNCHER
      "${TARGETS_PYTHON}" -B "${checker}" "${map}" "${item}" "${trace}" ${previous})
  endif()
endfunction()

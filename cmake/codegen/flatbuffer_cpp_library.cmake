# flatbuffer_cpp_library(): compile .fbs schemas into a linkable C++ library.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/schema_inputs.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/cpp_target.cmake")

define_property(TARGET PROPERTY FLATBUFFERS_SCHEMA_DIR
  BRIEF_DOCS "Directories containing FlatBuffers schema files"
  FULL_DOCS "The root directories of the .fbs schema files of this target"
)
define_property(TARGET PROPERTY FLATBUFFERS_BINARY_SCHEMAS
  BRIEF_DOCS "Binary FlatBuffers schemas"
  FULL_DOCS "The .bfbs files that this target makes"
)

# Generate a C++ library from FlatBuffers schemas.
#
# Runs flatc over each .fbs to produce a <name>_generated.h and builds a STATIC library from
# them, with the generated-header directory on the library's PUBLIC include path: a consumer
# names the target under DEPENDENCIES and includes the headers, with nothing else to wire.
#
# Arguments:
#   TARGET: Name of the library target to create (required).
#   SCHEMAS: The .fbs files to compile (required), and rules that make some, such as a
#            genrule(). A relative entry resolves against the calling CMakeLists directory.
#   SCHEMA_ROOT_DIR: Root the generated output layout mirrors and a flatc include path
#                    (default: the source root of the project, or the calling directory if that
#                    is not below it). Also published to dependents as this target's
#                    FLATBUFFERS_SCHEMA_DIR.
#   INCLUDE_PREFIX: Path prepended to the generated headers' location, and passed to flatc as
#                   --include-prefix so cross-schema includes agree with it (default: none).
#   BINARY_SCHEMAS_DIR: Where the .bfbs binary schemas are written (default:
#                       PROJECT_BINARY_DIR/flatbuffers). Binary schemas are always generated,
#                       and FLATBUFFERS_BINARY_SCHEMAS on the target lists them.
#   DEPENDENCIES: Other flatbuffer_cpp_library targets. Linked PUBLIC, and their schema
#                 directories are added to flatc's -I path so cross-target includes resolve.
#   FLAGS: Flags passed to flatc, REPLACING the defaults below rather than adding to them.
#   BINARY_SCHEMA_FLAGS: Flags for the binary schemas, such as --bfbs-builtins.
#   VERBOSE: Accepted and unused.
#
# flatc runs in a folder of its own that holds only the declared schemas, so it can neither read
# nor leave behind anything that the build does not know of.
#
# FATAL_ERROR when TARGET or SCHEMAS is missing, an argument is unrecognized, a named schema
# does not exist, flatc cannot be located, or a DEPENDENCIES label rooted at this project names a
# subdirectory that does not declare it (see import_dependencies).
#
# Example:
#   flatbuffer_cpp_library(
#       TARGET GameSchemas
#       SCHEMAS
#           schemas/player.fbs
#           schemas/world.fbs
#       SCHEMA_ROOT_DIR "${CMAKE_CURRENT_SOURCE_DIR}"
#       INCLUDE_PREFIX "game/generated"
#       BINARY_SCHEMAS_DIR "${CMAKE_BINARY_DIR}/schemas"
#       DEPENDENCIES CommonSchemas
#       FLAGS --gen-mutable
#   )
function(flatbuffer_cpp_library)
  set(options VERBOSE)
  set(one_value_args TARGET SCHEMA_ROOT_DIR INCLUDE_PREFIX BINARY_SCHEMAS_DIR)
  set(multi_value_args SCHEMAS DEPENDENCIES FLAGS BINARY_SCHEMA_FLAGS)
  cmake_parse_arguments(PARSE_ARGV 0 args
    "${options}" "${one_value_args}" "${multi_value_args}")
  if(args_KEYWORDS_MISSING_VALUES)
    list(REMOVE_ITEM args_KEYWORDS_MISSING_VALUES ${multi_value_args})
  endif()
  _targets_check_args("flatbuffer_cpp_library"
    "${args_UNPARSED_ARGUMENTS}"
    "${args_KEYWORDS_MISSING_VALUES}"
    ${options} ${one_value_args} ${multi_value_args})
  _targets_pick_platforms(args ${multi_value_args})
  if("${args_TARGET}" STREQUAL "")
    message(FATAL_ERROR "flatbuffer_cpp_library: TARGET must be provided")
  endif()
  if(NOT args_SCHEMAS)
    message(FATAL_ERROR "flatbuffer_cpp_library: SCHEMAS must be provided")
  endif()
  set(context "flatbuffer_cpp_library: '${args_TARGET}'")

  # FindFlatBuffers names an already-installed flatc in a variable; vcpkg and FetchContent
  # provide a target instead, so a flatc built from source is built first.
  if(FLATBUFFERS_FLATC_EXECUTABLE)
    set(flatc "${FLATBUFFERS_FLATC_EXECUTABLE}")
  elseif(TARGET flatbuffers::flatc)
    set(flatc flatbuffers::flatc)
  elseif(TARGET flatc)
    set(flatc flatc)
  else()
    message(FATAL_ERROR
      "flatbuffer_cpp_library: flatc compiler not found. Please install FlatBuffers and call "
      "find_package(flatbuffers CONFIG), which some Linux distributions call FlatBuffers. Or set "
      "FLATBUFFERS_FLATC_EXECUTABLE to the path of flatc.")
  endif()

  if(NOT args_SCHEMA_ROOT_DIR)
    _targets_source_root(args_SCHEMA_ROOT_DIR)
    cmake_path(IS_PREFIX args_SCHEMA_ROOT_DIR "${CMAKE_CURRENT_LIST_DIR}" NORMALIZE inside)
    if(NOT inside)
      set(args_SCHEMA_ROOT_DIR "${CMAKE_CURRENT_LIST_DIR}")
    endif()
  endif()
  get_filename_component(root "${args_SCHEMA_ROOT_DIR}" ABSOLUTE)
  if(NOT args_BINARY_SCHEMAS_DIR)
    set(args_BINARY_SCHEMAS_DIR "${PROJECT_BINARY_DIR}/flatbuffers")
  endif()
  _targets_build_path(binary_root "${args_BINARY_SCHEMAS_DIR}"
    "flatbuffer_cpp_library BINARY_SCHEMAS_DIR")

  # A caller's FLAGS replace these rather than extending them, so the defaults are only
  # applied when the keyword is absent.
  if(NOT args_FLAGS)
    set(args_FLAGS
      "--scoped-enums"     # Use C++ enum class
      "--gen-object-api"   # Generate mutable object API
      "--keep-prefix")     # Preserve relative paths in includes
  endif()
  set(generated_root "${CMAKE_CURRENT_BINARY_DIR}/_flatbuffer_cpp_library/${args_TARGET}")
  set(header_root "${generated_root}")
  if(args_INCLUDE_PREFIX)
    _targets_relative_destination("${args_INCLUDE_PREFIX}")
    list(APPEND args_FLAGS "--include-prefix" "${args_INCLUDE_PREFIX}")
    cmake_path(APPEND header_root "${args_INCLUDE_PREFIX}")
  endif()

  import_dependencies("${args_TARGET}" "${args_DEPENDENCIES}")
  _targets_declared_files(schemas rules "${context}" SCHEMAS "${args_TARGET}" "[.]fbs$"
    ${args_SCHEMAS})

  # The generated tree mirrors each schema's location relative to the schema root, so two
  # schemas of the same name in different directories do not collide.
  _targets_sort_schemas("${root}" "${schemas}" directories outside own_roots)
  # A schema outside the root has no safe name below it. Give each such directory a slot, whose
  # name stays the same when a whole checkout or its build tree moves.
  foreach(schema IN LISTS outside)
    get_filename_component(folder "${schema}" DIRECTORY)
    cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${folder}" NORMALIZE generated)
    if(generated)
      file(RELATIVE_PATH key "${CMAKE_BINARY_DIR}" "${folder}")
      set(key "binary/${key}")
    else()
      file(RELATIVE_PATH key "${root}" "${folder}")
      set(key "source/${key}")
    endif()
    string(SHA256 slot "${key}")
    string(SUBSTRING "${slot}" 0 12 slot)
    set(directory "_external/${slot}")
    if(NOT directory IN_LIST directories)
      list(APPEND directories "${directory}")
      set(files_${directory} "")
    endif()
    list(APPEND files_${directory} "${schema}")
  endforeach()

  # The dependencies publish the directories that their schemas are named from, and those of
  # their own dependencies, whose schemas flatc reads as well.
  set(roots "")
  set(indirect "")
  foreach(dependency IN LISTS args_DEPENDENCIES)
    if(TARGET "${dependency}")
      _targets_property(published TARGET "${dependency}" PROPERTY FLATBUFFERS_SCHEMA_DIR)
      list(APPEND roots ${published})
      _targets_property(published TARGET "${dependency}" PROPERTY TARGETS_SCHEMA_ROOTS)
      list(APPEND indirect ${published})
    endif()
  endforeach()
  list(APPEND roots ${own_roots} ${indirect})
  list(REMOVE_DUPLICATES roots)
  _targets_schema_inputs(inputs "${context}" "${schemas}" "${args_DEPENDENCIES}" "" "${outside}"
    ${roots})
  if(args_INCLUDE_PREFIX AND "--keep-prefix" IN_LIST args_FLAGS)
    foreach(schema IN LISTS schemas)
      _targets_find_makers(maker "${schema}")
      set(names "")
      if(EXISTS "${schema}" AND NOT maker)
        _targets_schema_imports(names "${schema}")
      endif()
      get_filename_component(folder "${schema}" DIRECTORY)
      foreach(name IN LISTS names)
        # flatc looks beside the schema first.
        get_filename_component(path "${folder}/${name}" ABSOLUTE)
        get_filename_component(expected "${root}/${name}" ABSOLUTE)
        if(path STREQUAL expected OR NOT (path IN_LIST schemas OR name MATCHES "^[.][.]/"))
          continue()
        endif()
        file(RELATIVE_PATH path "${root}" "${path}")
        string(REGEX REPLACE "[.]fbs$" "_generated.h" header "${args_INCLUDE_PREFIX}/${name}")
        message(FATAL_ERROR
          "${context}: ${schema} includes ${name}, for which flatc writes #include \"${header}\" with "
          "this INCLUDE_PREFIX. There is no such file. Include ${path}, the path below SCHEMA_ROOT_DIR.")
      endforeach()
    endforeach()
  endif()
  _targets_option_inputs(named ${args_FLAGS} ${args_BINARY_SCHEMA_FLAGS})
  set(search "")
  foreach(directory IN LISTS roots)
    list(APPEND search -I "${directory}")
  endforeach()

  set(headers "")
  set(binaries "")
  foreach(directory IN LISTS directories)
    # flatc puts all results of a run into one folder.
    set(places "")
    set(binary_places "")
    get_filename_component(output "${directory}" ABSOLUTE BASE_DIR "${header_root}")
    get_filename_component(binary_output "${directory}" ABSOLUTE BASE_DIR "${binary_root}")
    foreach(schema IN LISTS files_${directory})
      get_filename_component(stem "${schema}" NAME_WLE)
      list(APPEND places "${output}/${stem}")
      list(APPEND binary_places "${binary_output}/${stem}")
    endforeach()
    _targets_compile_schemas("${context}" "${args_TARGET}" "${files_${directory}}" "${places}"
      _generated.h
      TOOL "${flatc}"
      WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
      INPUTS ${inputs} ${named} ${rules}
      ARGUMENTS -c -o "${output}" ${search} ${args_FLAGS})
    list(APPEND headers ${made_files})
    _targets_compile_schemas("${context}" "${args_TARGET}" "${files_${directory}}" "${binary_places}"
      .bfbs
      TOOL "${flatc}"
      WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
      INPUTS ${inputs} ${named} ${rules}
      ARGUMENTS -b --schema -o "${binary_output}" ${search} ${args_BINARY_SCHEMA_FLAGS})
    list(APPEND binaries ${made_files})
  endforeach()

  set(runtime "")
  if(TARGET flatbuffers::flatbuffers)
    set(runtime flatbuffers::flatbuffers)
  elseif(TARGET flatbuffers)
    set(runtime flatbuffers)
  endif()
  _targets_generated_library(flatbuffer_cpp_library "${args_TARGET}" "${generated_root}"
    NAMESPACE_ROOT "${root}"
    SOURCES PUBLIC ${headers}
    DEPENDENCIES PUBLIC ${runtime} ${args_DEPENDENCIES})

  # SCHEMA_ROOT_DIR decides about the alias. Add the one that other rules would give it, which
  # is the one that an import looks for.
  _targets_source_root(source_root)
  file(RELATIVE_PATH relative "${source_root}" "${CMAKE_CURRENT_LIST_DIR}")
  if(relative AND NOT relative MATCHES "^[.][.](/|$)" AND NOT IS_ABSOLUTE "${relative}")
    string(REPLACE "/" "::" label "${PROJECT_NAME}/${relative}/${args_TARGET}")
    if(NOT TARGET "${label}")
      add_library("${label}" ALIAS "${args_TARGET}")
    endif()
  endif()

  _targets_show_files("${args_TARGET}" "Schemas" "${root}" ${schemas})
  _targets_show_files("${args_TARGET}" "Binary Schemas" "${binary_root}" ${binaries})
  _targets_publish_schemas("${args_TARGET}" "${schemas}" "${inputs}")
  _targets_record_files("${args_TARGET}" ${binaries})
  set_target_properties("${args_TARGET}" PROPERTIES
    FLATBUFFERS_SCHEMA_DIR "${own_roots}"
    TARGETS_SCHEMA_ROOTS "${roots}"
    FLATBUFFERS_BINARY_SCHEMAS "${binaries}"
    TARGETS_GENERATED_FILES "${headers};${binaries}")
endfunction()

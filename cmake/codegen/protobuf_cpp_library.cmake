# protobuf_cpp_library() and grpc_cpp_library(): generate C++ sources from Protocol Buffers
# (.proto) files -- optionally with gRPC service stubs -- and wrap them in a linkable library.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/schema_inputs.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../core/cpp_target.cmake")

# Records the proto import root(s) a target exposes so a dependent protobuf_cpp_library can
# add them to protoc's -I search path when its own .proto files `import` this target's
# schemas (mirrors flatbuffer_cpp_library's FLATBUFFERS_SCHEMA_DIR).
define_property(TARGET PROPERTY PROTOBUF_IMPORT_DIRS
  BRIEF_DOCS "Proto import directories exposed by this target"
  FULL_DOCS "Directories added to protoc's -I search path for targets that import this target's .proto files"
)

# Generate a C++ library from Protocol Buffers schemas.
#
# Runs protoc to turn each .proto into <name>.pb.cc / <name>.pb.h and builds a STATIC
# library from the generated sources, wired with the generated-header include directory and
# a PUBLIC link to the protobuf runtime. grpc_cpp_library() additionally runs the gRPC C++
# plugin to emit <name>.grpc.pb.cc / <name>.grpc.pb.h and links gRPC::grpc++.
#
# Arguments:
#   TARGET: The name of the library target to generate (required).
#   PROTOS: The .proto files to generate code for (required), and rules that make some, such as
#           a genrule().
#   PROTO_ROOT_DIR: Root for resolving proto imports and the generated output layout;
#                   protoc's primary -I. Default: CMAKE_CURRENT_LIST_DIR.
#   IMPORT_DIRS: Additional directories added to protoc's -I search path, for schemas that no
#                library of this project declares.
#   NAMESPACE_ROOT: Root for the namespace alias / IDE folder, as in cpp_library().
#   DEPENDENCIES: Other proto library targets this one links and imports from. Linked PUBLIC.
#   FLAGS: Additional flags passed through to protoc (added to the ones this rule builds).
#
# The library is compiled as C++17 if the project uses an older standard: protobuf-generated code
# needs it. protoc runs in a folder of its own that holds only the declared schemas, so it can
# neither read nor leave behind anything that the build does not know of.
#
# FATAL_ERROR when TARGET or PROTOS is missing, an argument is unrecognized, a named proto does
# not exist or lies outside PROTO_ROOT_DIR, protoc cannot be located, a DEPENDENCIES label
# rooted at this project names a subdirectory that does not declare it (see
# import_dependencies), or -- for grpc_cpp_library() -- the gRPC C++ plugin cannot be
# located.
#
# Example:
#   protobuf_cpp_library(
#       TARGET MyProtos
#       PROTOS messages/person.proto
#       IMPORT_DIRS "${CMAKE_CURRENT_SOURCE_DIR}/vendor/proto"
#       DEPENDENCIES CommonProtos
#   )
#   grpc_cpp_library(
#       TARGET MyServices
#       PROTOS services/greeter.proto
#       DEPENDENCIES MyProtos
#   )
function(protobuf_cpp_library)
  _targets_protobuf_cpp_library(protobuf_cpp_library ${ARGN})
endfunction()

function(grpc_cpp_library)
  _targets_protobuf_cpp_library(grpc_cpp_library ${ARGN})
endfunction()

# Shared implementation of both rules. RULE names the one that the project calls; everything but
# the service stubs of grpc_cpp_library() is the same.
function(_targets_protobuf_cpp_library RULE)
  set(options "")
  set(one_value_args TARGET PROTO_ROOT_DIR NAMESPACE_ROOT)
  set(multi_value_args PROTOS IMPORT_DIRS DEPENDENCIES FLAGS)
  cmake_parse_arguments(PARSE_ARGV 1 args
    "${options}" "${one_value_args}" "${multi_value_args}")
  if(args_KEYWORDS_MISSING_VALUES)
    list(REMOVE_ITEM args_KEYWORDS_MISSING_VALUES ${multi_value_args})
  endif()
  _targets_check_args("${RULE}"
    "${args_UNPARSED_ARGUMENTS}"
    "${args_KEYWORDS_MISSING_VALUES}"
    ${options} ${one_value_args} ${multi_value_args})
  _targets_pick_platforms(args ${multi_value_args})
  if("${args_TARGET}" STREQUAL "")
    message(FATAL_ERROR "${RULE}: TARGET must be provided")
  endif()
  if(NOT args_PROTOS)
    message(FATAL_ERROR "${RULE}: PROTOS must be provided")
  endif()
  set(context "${RULE}: '${args_TARGET}'")

  # Prefer the imported target from find_package(Protobuf), and fall back to the variable.
  # protoc is resolved at the point of use (not module-include time) so include(Targets) stays
  # side-effect free for a project that never calls this rule.
  if(TARGET protobuf::protoc)
    set(protoc protobuf::protoc)
  elseif(Protobuf_PROTOC_EXECUTABLE)
    set(protoc "${Protobuf_PROTOC_EXECUTABLE}")
  elseif(PROTOBUF_PROTOC_EXECUTABLE)
    set(protoc "${PROTOBUF_PROTOC_EXECUTABLE}")
  else()
    message(FATAL_ERROR
      "${RULE}: protoc not found. Call find_package(Protobuf) first (e.g. install protobuf "
      "via vcpkg) so the protobuf::protoc target or Protobuf_PROTOC_EXECUTABLE is available.")
  endif()
  set(plugin "")
  if("${RULE}" STREQUAL "grpc_cpp_library")
    if(TARGET gRPC::grpc_cpp_plugin)
      set(plugin gRPC::grpc_cpp_plugin)
    elseif(GRPC_CPP_PLUGIN_EXECUTABLE)
      # As a target, it stays where it is and has the files around it.
      string(SHA256 id "${GRPC_CPP_PLUGIN_EXECUTABLE}")
      string(SUBSTRING "${id}" 0 8 id)
      set(plugin "_targets_grpc_plugin_${id}")
      if(NOT TARGET "${plugin}")
        add_executable("${plugin}" IMPORTED)
        set_property(TARGET "${plugin}" PROPERTY IMPORTED_LOCATION "${GRPC_CPP_PLUGIN_EXECUTABLE}")
      endif()
    else()
      message(FATAL_ERROR
        "${RULE}: grpc_cpp_plugin not found. Call find_package(gRPC) first (e.g. install "
        "grpc via vcpkg) so the gRPC::grpc_cpp_plugin target is available.")
    endif()
  endif()

  if(NOT args_PROTO_ROOT_DIR)
    set(args_PROTO_ROOT_DIR "${CMAKE_CURRENT_LIST_DIR}")
  endif()
  get_filename_component(root "${args_PROTO_ROOT_DIR}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_LIST_DIR}")
  import_dependencies("${args_TARGET}" "${args_DEPENDENCIES}")
  _targets_declared_files(protos rules "${context}" PROTOS "${args_TARGET}" "[.]proto$"
    ${args_PROTOS})
  _targets_sort_schemas("${root}" "${protos}" directories outside exported)
  if(outside)
    list(GET outside 0 proto)
    message(FATAL_ERROR
      "${RULE}: proto file '${proto}' is not located under PROTO_ROOT_DIR '${root}'. Set "
      "PROTO_ROOT_DIR to a directory that contains the proto files so protoc can resolve their "
      "import paths.")
  endif()

  # Build protoc's -I search path: this target's proto root, the caller's IMPORT_DIRS, and
  # the import roots exposed by proto dependencies (so cross-target `import` statements
  # resolve during code generation). The dependency roots are also re-exported on this target
  # so the search path propagates transitively down a dependency chain.
  set(import_dirs "")
  foreach(directory IN LISTS args_IMPORT_DIRS)
    get_filename_component(directory "${directory}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_LIST_DIR}")
    list(APPEND import_dirs "${directory}")
  endforeach()
  set(roots "${exported}")
  list(APPEND roots ${import_dirs})
  set(indirect "")
  foreach(dependency IN LISTS args_DEPENDENCIES)
    if(TARGET "${dependency}")
      _targets_property(published TARGET "${dependency}" PROPERTY PROTOBUF_IMPORT_DIRS)
      list(APPEND roots ${published})
      list(APPEND exported ${published})
      _targets_property(published TARGET "${dependency}" PROPERTY TARGETS_SCHEMA_ROOTS)
      list(APPEND indirect ${published})
    endif()
  endforeach()
  list(APPEND roots ${indirect})
  list(REMOVE_DUPLICATES roots)
  list(REMOVE_DUPLICATES exported)
  _targets_schema_inputs(inputs "${context}" "${protos}" "${args_DEPENDENCIES}" "${import_dirs}"
    "" ${roots})

  set(generated_root "${CMAKE_CURRENT_BINARY_DIR}/_protobuf_cpp_library/${args_TARGET}")
  _targets_option_inputs(named ${args_FLAGS})
  set(arguments "")
  foreach(directory IN LISTS roots)
    list(APPEND arguments -I "${directory}")
  endforeach()
  list(APPEND arguments "--cpp_out=${generated_root}")
  set(endings .pb.h .pb.cc)
  if(plugin)
    list(APPEND arguments "--grpc_out=${generated_root}"
      "--plugin=protoc-gen-grpc=$<TARGET_FILE:${plugin}>")
    list(APPEND endings .grpc.pb.h .grpc.pb.cc)
  endif()

  # protoc names its results after the location of the schema below its root.
  set(schemas "")
  set(places "")
  foreach(directory IN LISTS directories)
    foreach(schema IN LISTS files_${directory})
      get_filename_component(stem "${schema}" NAME_WLE)
      get_filename_component(place "${directory}/${stem}" ABSOLUTE BASE_DIR "${generated_root}")
      list(APPEND schemas "${schema}")
      list(APPEND places "${place}")
    endforeach()
  endforeach()
  _targets_compile_schemas("${context}" "${args_TARGET}" "${schemas}" "${places}" "${endings}"
    TOOL "${protoc}"
    WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
    INPUTS ${inputs} ${named} ${rules} ${plugin}
    ARGUMENTS ${arguments} ${args_FLAGS})
  set(headers "${made_files}")
  list(FILTER headers INCLUDE REGEX "[.]h$")
  set(sources "${made_files}")
  list(FILTER sources EXCLUDE REGEX "[.]h$")

  set(arguments "")
  if(args_NAMESPACE_ROOT)
    list(APPEND arguments NAMESPACE_ROOT "${args_NAMESPACE_ROOT}")
  endif()
  # The runtime target normally raises the standard as well, but the variables below cannot.
  _targets_setting(standard CXX_STANDARD "${CMAKE_CXX_STANDARD}")
  if(standard MATCHES "^(98|11|14)$")
    list(APPEND arguments CXX_STANDARD 17)
  endif()
  set(runtime "")
  if(TARGET protobuf::libprotobuf)
    list(APPEND runtime protobuf::libprotobuf)
  endif()
  if(plugin AND TARGET gRPC::grpc++)
    list(APPEND runtime gRPC::grpc++)
  endif()
  _targets_generated_library("${RULE}" "${args_TARGET}" "${generated_root}" ${arguments}
    SOURCES PUBLIC ${headers} PRIVATE ${sources}
    DEPENDENCIES PUBLIC ${runtime} ${args_DEPENDENCIES})
  if(NOT TARGET protobuf::libprotobuf AND Protobuf_LIBRARIES)
    # Old-style FindProtobuf variables carry no usage requirements, so the protobuf headers
    # must be added explicitly or the generated code cannot find <google/protobuf/...>.
    target_link_libraries("${args_TARGET}" PUBLIC ${Protobuf_LIBRARIES})
    target_include_directories("${args_TARGET}" PUBLIC ${Protobuf_INCLUDE_DIRS})
  endif()

  _targets_show_files("${args_TARGET}" "Proto Files" "${root}" ${protos})
  _targets_publish_schemas("${args_TARGET}" "${protos}" "${inputs}")
  set_target_properties("${args_TARGET}" PROPERTIES
    PROTOBUF_IMPORT_DIRS "${exported}"
    TARGETS_SCHEMA_ROOTS "${roots}"
    TARGETS_GENERATED_FILES "${headers};${sources}")
endfunction()

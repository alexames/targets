# Configure-mode regression test for flatbuffer_cpp_library() source grouping.
#
# source_group(TREE <root> FILES <files>) reports an error for any file that is not located
# under <root>. flatbuffer_cpp_library passed its generated headers, schema sources, and
# binary schemas straight through it, so a schema (or generated file) resolving outside the
# given root -- an out-of-source build tree layout or a `..`-relative schema -- made
# configuration fail with "ROOT: ... is not a prefix of file: ...". That error is a
# (non-fatal, SEND_ERROR) CMake error: it does not halt processing, but it does make
# configuration exit non-zero and skip generation. This is the same defect fixed for
# cpp_target, re-introduced here by copy-pasted scaffolding.
#
# Cover build-generated inputs outside the schema root. Their outputs must
# stay under the designated directories even for a sibling build.
cmake_minimum_required(VERSION 3.20)
project(TestFlatbufferCppLibrary LANGUAGES CXX)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../../cmake")
include(Targets)

# Fake flatc discovery so the rule advances to target creation and source grouping without a
# real FlatBuffers toolchain. It is never invoked: the test only configures + generates.
set(FLATBUFFERS_FLATC_EXECUTABLE "${CMAKE_COMMAND}")

# A schema written into the build tree. With an out-of-source build dir it is not under
# SCHEMA_ROOT_DIR (the source tree), which is exactly the layout that used to error.
set(generated_schema "${CMAKE_CURRENT_BINARY_DIR}/generated/message.fbs")
file(WRITE "${generated_schema}" "table Message { id:int; }\nroot_type Message;\n")

flatbuffer_cpp_library(
  TARGET OutOfRootSchemas
  SCHEMAS "${generated_schema}"
  SCHEMA_ROOT_DIR "${CMAKE_CURRENT_LIST_DIR}"
  BINARY_SCHEMAS_DIR "${CMAKE_CURRENT_BINARY_DIR}/bfbs"
)

if(NOT TARGET OutOfRootSchemas)
  message(FATAL_ERROR "flatbuffer_cpp_library did not create target OutOfRootSchemas")
endif()

get_target_property(outputs OutOfRootSchemas TARGETS_GENERATED_FILES)
foreach(output IN LISTS outputs)
  if(output MATCHES "[.]bfbs$")
    set(root "${CMAKE_CURRENT_BINARY_DIR}/bfbs")
  else()
    set(root "${CMAKE_CURRENT_BINARY_DIR}/_flatbuffer_cpp_library/OutOfRootSchemas")
  endif()
  cmake_path(IS_PREFIX root "${output}" NORMALIZE inside)
  if(NOT inside)
    message(FATAL_ERROR "Output escaped ${root}: ${output}")
  endif()
endforeach()

message(STATUS "flatbuffer_cpp_library source_group configure-mode test passed")

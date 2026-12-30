flatbuffer_cpp_library(TARGET GameSchemas SCHEMAS Player.fbs v2/Player.fbs
  BINARY_SCHEMAS_DIR "${PROJECT_BINARY_DIR}/reflection"
  BINARY_SCHEMA_FLAGS --bfbs-builtins
  DEPENDENCIES SchemaRules::Common::CommonSchemas)
flatbuffer_cpp_library(TARGET LevelSchemas SCHEMAS schemas/Level.fbs SCHEMA_ROOT_DIR schemas
  INCLUDE_PREFIX levels FLAGS --keep-prefix)  # Not --scoped-enums

# Each one has a root of its own, and needs those of its indirect dependencies.
flatbuffer_cpp_library(TARGET BaseSchemas SCHEMAS base/Base.fbs SCHEMA_ROOT_DIR base)
flatbuffer_cpp_library(TARGET MiddleSchemas SCHEMAS middle/Middle.fbs SCHEMA_ROOT_DIR middle
  DEPENDENCIES BaseSchemas)
flatbuffer_cpp_library(TARGET TopSchemas SCHEMAS top/Top.fbs SCHEMA_ROOT_DIR top
  DEPENDENCIES MiddleSchemas)

# The schemas in the folder "vendored" belong to a library that comes from somewhere else.
protobuf_cpp_library(TARGET Vendored PROTOS vendored/api/label.proto PROTO_ROOT_DIR vendored
  IMPORT_DIRS vendored)
protobuf_cpp_library(TARGET GameProtos PROTOS player.proto ANDROID missing.proto
  PROTO_ROOT_DIR "${PROJECT_SOURCE_DIR}/Source" IMPORT_DIRS vendored
  DEPENDENCIES SchemaRules::Common::CommonProtos)
target_link_libraries(GameProtos PUBLIC Vendored)

set(service "")
if(grpc OR NOT protoc)
  set(service GameService)
  grpc_cpp_library(TARGET GameService PROTOS service.proto
    PROTO_ROOT_DIR "${PROJECT_SOURCE_DIR}/Source"
    DEPENDENCIES SchemaRules::Game::GameProtos)
endif()

genrule(TARGET AllBytes TOOL all_bytes.py OUTPUTS all.bin ARGUMENTS <OUTPUT>)
include(data/assets.cmake)

cpp_binary(TARGET Game SOURCES main.cpp
  DEFINITIONS "FLATC=$<BOOL:${flatc}>" "PROTOC=$<BOOL:${protoc}>"
    "SERVICE=$<BOOL:${service}>"
  DEPENDENCIES GameSchemas SchemaRules::Game::LevelSchemas TopSchemas SchemaRules::Game::GameProtos
    Assets Shared FetchedProtos ${service})
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/game-$<CONFIG>" CONTENT "$<TARGET_FILE:Game>")
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/binaries.txt"
  CONTENT "$<TARGET_PROPERTY:GameSchemas,FLATBUFFERS_BINARY_SCHEMAS>")

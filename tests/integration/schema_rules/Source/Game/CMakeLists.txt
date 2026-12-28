flatbuffer_cpp_library(TARGET GameSchemas SCHEMAS Player.fbs v2/Player.fbs
  BINARY_SCHEMAS_DIR "${PROJECT_BINARY_DIR}/reflection"
  BINARY_SCHEMA_FLAGS --bfbs-builtins
  DEPENDENCIES SchemaRules::Common::CommonSchemas)
flatbuffer_cpp_library(TARGET LevelSchemas SCHEMAS schemas/Level.fbs SCHEMA_ROOT_DIR schemas
  INCLUDE_PREFIX levels)
protobuf_cpp_library(TARGET GameProtos PROTOS player.proto ANDROID missing.proto
  PROTO_ROOT_DIR "${PROJECT_SOURCE_DIR}/Source"
  DEPENDENCIES SchemaRules::Common::CommonProtos)

set(service "")
if(grpc OR NOT protoc)
  set(service GameService)
  grpc_cpp_library(TARGET GameService PROTOS service.proto
    PROTO_ROOT_DIR "${PROJECT_SOURCE_DIR}/Source"
    DEPENDENCIES SchemaRules::Game::GameProtos)
endif()

genrule(TARGET AllBytes TOOL all_bytes.py OUTPUTS all.bin ARGUMENTS <OUTPUT>)
embed_binary(TARGET Assets FILES empty.txt motd.txt AllBytes NAMESPACE game::assets)

cpp_binary(TARGET Game SOURCES main.cpp
  DEFINITIONS "FLATC=$<BOOL:${flatc}>" "PROTOC=$<BOOL:${protoc}>"
    "SERVICE=$<BOOL:${service}>"
  DEPENDENCIES GameSchemas SchemaRules::Game::LevelSchemas SchemaRules::Game::GameProtos
    SchemaRules::Game::Assets ${service})
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/game-$<CONFIG>" CONTENT "$<TARGET_FILE:Game>")
file(GENERATE OUTPUT "${PROJECT_BINARY_DIR}/binaries.txt"
  CONTENT "$<TARGET_PROPERTY:GameSchemas,FLATBUFFERS_BINARY_SCHEMAS>")

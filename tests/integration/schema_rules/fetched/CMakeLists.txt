cmake_minimum_required(VERSION 3.20)
project(Fetched LANGUAGES CXX)
protobuf_cpp_library(TARGET FetchedUnits PROTOS vendored/vendor/unit.proto PROTO_ROOT_DIR vendored)
protobuf_cpp_library(TARGET FetchedProtos PROTOS protos/api/event.proto PROTO_ROOT_DIR protos
  IMPORT_DIRS vendored NAMESPACE_ROOT .. FLAGS --experimental_allow_proto3_optional)
target_link_libraries(FetchedProtos PUBLIC FetchedUnits)

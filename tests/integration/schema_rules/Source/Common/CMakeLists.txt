genrule(TARGET ColorSchemas TOOL make_schemas.py INPUTS colors.txt
  OUTPUTS Color.fbs color.proto notes.txt
  ARGUMENTS <INPUT> <OUTPUTS>)
flatbuffer_cpp_library(TARGET CommonSchemas SCHEMAS ColorSchemas)
protobuf_cpp_library(TARGET CommonProtos PROTOS ColorSchemas
  PROTO_ROOT_DIR "${PROJECT_SOURCE_DIR}/Source")

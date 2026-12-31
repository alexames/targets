# Examples for Targets library

cmake_minimum_required(VERSION 3.25)

# Add examples as subdirectories
add_subdirectory(executable_with_deps)
add_subdirectory(embed_binary)
add_subdirectory(install_export)
add_subdirectory(packaging)
add_subdirectory(shared_library)
add_subdirectory(data_files)
add_subdirectory(generated_files)
add_subdirectory(toolchain_hygiene)

# These return early when FlatBuffers or Protocol Buffers is absent, so a toolchain without them
# still configures and builds cleanly. They look for the packages themselves, because a package may
# need the C++ language, which this project does not enable.
add_subdirectory(codegen_flatbuffers)
add_subdirectory(codegen_protobuf)
add_subdirectory(custom_rule)

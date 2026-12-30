# Names that headers have in the project and in the package
project(Headers VERSION 1.0 LANGUAGES CXX)
targets_configure(${settings})
find_package(vec CONFIG REQUIRED)
add_subdirectory(src/tone)
# A later project has Base, and only an expression names the library of the other package.
targets_package(NAME Headers LIBRARIES Tone DEPENDENCIES "vec CONFIG")

# The embedded INNER project. Its own project() call makes PROJECT_NAME == "Inner" for
# everything beneath it, while CMAKE_PROJECT_NAME stays "Outer" (the top-level project).
# The target that exercises the Targets rules lives under this project's Source/ tree so
# that the namespace root (default ${PROJECT_SOURCE_DIR}/Source) resolves correctly.

project(Inner LANGUAGES CXX)

add_subdirectory(Source/Core)

targets_get_targets(OUTPUT inner)
foreach(item IN LISTS inner)
  get_target_property(standard "${item}" CXX_STANDARD)
  if(NOT standard EQUAL 23)
    message(FATAL_ERROR "Parent project leaked CXX_STANDARD to ${item}")
  endif()
endforeach()

cpp_binary(TARGET App ${install}
  SOURCES main.cpp
  DATA greeting.txt Engine::Assets::Tables
  DEPENDENCIES Engine::Core::Core Engine::Math::Math Engine::Secret::Secret)
if(mode STREQUAL "full")
  target_link_libraries(App PRIVATE glue::glue)
  target_compile_definitions(App PRIVATE WITH_GLUE)
endif()

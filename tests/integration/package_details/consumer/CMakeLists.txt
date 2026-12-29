cmake_minimum_required(VERSION 3.20)
project(Consumer LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
find_package(Headers 1.2 CONFIG REQUIRED)
find_package(First 1.0 EXACT CONFIG REQUIRED)
find_package(Second 2.0 EXACT CONFIG REQUIRED)
find_package(Needs 1.0 CONFIG REQUIRED)
find_package(Needs 0.9 CONFIG QUIET)  # COMPATIBILITY ExactVersion
if(Needs_FOUND OR NOT TARGET Extra::sdk OR TARGET logger::logger OR TARGET nowhere::nowhere)
  message(FATAL_ERROR "The package Needs has not kept what the project says")
endif()
if(NOT Alone_only)
  find_package(Parts 1.0 CONFIG REQUIRED)
endif()
find_package(Names 1.0 CONFIG REQUIRED)
# The names of today, of 0.15 and of 0.12
foreach(name Names::core::Core Names::Extra Names::core::Extra Names::core::CoreExtra
    Names::audio::mixer::Mixer Names::core::Mixer
    Names::effects Names::audio::mixer::effects Names::audio::mixer::Effects Names::core::effects)
  if(NOT TARGET ${name})
    message(SEND_ERROR "The package Names has no ${name}")
  endif()
endforeach()
find_package(Own 7.7 EXACT CONFIG REQUIRED)
find_package(Embedding CONFIG REQUIRED)
find_package(Guessing CONFIG REQUIRED)
add_executable(Use main.cpp)
target_link_libraries(Use PRIVATE Headers::Plain Headers::Varying First::Alone Second::Above
  Needs::Needy Parts::Common Parts::Lonely Names::core::effects Embedding::Listed Guessing::Guessed
  Own::Own)
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/program-$<CONFIG>" CONTENT "$<TARGET_FILE:Use>")

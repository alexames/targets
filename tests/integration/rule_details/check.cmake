# The test called "environment"
if(NOT "$ENV{FROM}" STREQUAL "the rule" OR NOT "$ENV{SYSTEM}" STREQUAL CMAKE_HOST_SYSTEM_NAME)
  message(FATAL_ERROR "The environment has '$ENV{FROM}' and '$ENV{SYSTEM}'")
endif()
if(NOT "${CMAKE_ARGV3};${CMAKE_ARGV4};${CMAKE_ARGV5}" STREQUAL
   "CONFIGURATIONS;;COMMAND_EXPAND_LISTS")
  message(FATAL_ERROR "The arguments are ${CMAKE_ARGV3} ${CMAKE_ARGV4} ${CMAKE_ARGV5}")
endif()

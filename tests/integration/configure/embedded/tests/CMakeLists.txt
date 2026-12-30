# The project around this one has turned the tests off.
project(EmbeddedTests LANGUAGES CXX)
targets_configure(TESTING)
if(BUILD_TESTING)
  message(SEND_ERROR "An embedded project turned the tests on that its parent has turned off")
endif()

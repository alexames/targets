project(Embedded LANGUAGES NONE)
targets_configure(COMPILER_CACHE ${embedded_mode})
set(embedded_launcher "${CMAKE_CXX_COMPILER_LAUNCHER}" PARENT_SCOPE)

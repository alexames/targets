# The top directory of the project does not know the program of this package.
find_package(widget CONFIG REQUIRED)
cpp_binary(TARGET Inner INSTALL SOURCES Inner.cpp DATA $<TARGET_FILE:Widget::widget>)

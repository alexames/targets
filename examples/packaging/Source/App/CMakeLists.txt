cpp_binary(
    TARGET HelloApp
    SOURCES main.cpp
    DATA names.txt
    DEPENDENCIES PackagingExample::Greeter::Greeter
)

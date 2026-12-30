#include <fstream>

int main(int, char** arguments) { std::ofstream(arguments[1]) << "a program"; }

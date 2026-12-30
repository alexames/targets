#include <iostream>

#include "ENVIRONMENT.h"
#include "INPUTS.h"
#include "N.h"
#include "TOOL.h"
#include "_0.h"
#include "off.h"

int main() {
  for (const unsigned char* data : {embedded::_0_data, embedded::off_data, embedded::N_data,
                                    embedded::TOOL_data, embedded::INPUTS_data,
                                    embedded::ENVIRONMENT_data})
    std::cout << data[0];
}

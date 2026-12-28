#include "beside.hpp"
#include "generated.hpp"
#include "shared_dep.hpp"

int cached() { return beside() * generated() * (shared_dep_value() - 40); }

#include <gear.h>
#include <gear/gear.h>

int plain();

int main() { return gear() + plain() == 8 ? 0 : 1; }

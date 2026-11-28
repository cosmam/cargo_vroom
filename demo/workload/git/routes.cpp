#include "routes.h"
#include "units.h"

int route_fee(int weight) {
    return billable_units(weight) < 5 ? 2 : 5;
}

#include "rates.h"
#include "units.h"

int base_cost(int weight) {
    return RATE_PER_UNIT * billable_units(weight);
}

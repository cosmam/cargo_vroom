#include "quote.h"
#include "fees.h"
#include "rates.h"
#include "routes.h"

int policy_surcharge();

int quote(int weight) {
    return base_cost(weight) + service_fee() + route_fee(weight) + policy_surcharge();
}

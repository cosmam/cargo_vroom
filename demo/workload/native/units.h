#pragma once

constexpr int billable_units(int weight) {
    return weight > 0 ? weight : 1;
}

#include "common.h"
#include "native.h"

#ifndef VROOM_OFFSET
#define VROOM_OFFSET 1
#endif

int vroom_native() {
    return vroom_base + VROOM_OFFSET;
}

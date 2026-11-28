#include <gnu/libc-version.h>
#include <stdio.h>
#include <string.h>

const char *vroom_platform(void);

int main(int argc, char **argv) {
    printf("%s glibc %s\n", vroom_platform(), gnu_get_libc_version());
    return argc != 2 || strcmp(vroom_platform(), argv[1]) != 0;
}

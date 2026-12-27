#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <time.h>
// Test only. One adapter exits before EOF while its sibling waits for cancellation.
#include <unistd.h>
#include "release.h"
int main(int argc, char **argv) {
    if (argc != 2 || !released()) return 2;
    if (argv[1][0] == '1') sleep(20);
    return 1;
}

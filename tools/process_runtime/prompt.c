// Producer cannot finish before the guest acknowledges a one-byte prompt.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "release.h"
int main(void) {
    if (!released() || write(1, "?", 1) != 1 || !wait_for_release("a0")) return 1;
    char data[4096];
    memset(data, 'X', sizeof data);
    if (write(1, data, 4095) != 4095) return 2;
    memset(data, 'Y', sizeof data);
    return write(2, data, sizeof data) == sizeof data ? 0 : 3;
}

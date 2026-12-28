// Live peer barrier. Every worker must start before any can exit.
// Workers publish their results in descending order of tag.
#define _GNU_SOURCE
#include <fcntl.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "release.h"

static int mark(const char *name) {
    int fd = open(name, O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW, 0600);
    return fd >= 0 && write(fd, "\1", 1) == 1 && !close(fd);
}

int main(void) {
    unsigned char input[3];
    if (read(0, input, 3) != 3) return 2;
    char tag = input[0];
    int n = input[1];
    if (n < 1 || n > 16 || tag < 'A' || tag >= 'A'+n) return 3;
    if (input[2]) for (;;) pause();
    char name[] = {tag, 0};
    if (!mark(name)) return 4;
    for (int i = 0; i < n; ++i) {
        name[0] = 'A'+i;
        if (!wait_for_release(name)) return 5;
    }
    name[0] = tag+33;
    if (tag+1 < 'A'+n && !wait_for_release(name)) return 6;
    name[0] = tag+32;
    char page[1024];
    memset(page, tag, sizeof page);
    if (write(1, page, sizeof page) != sizeof page) return 7;
    memset(page, name[0], sizeof page);
    if (write(2, page, sizeof page) != sizeof page || !mark(name)) return 8;
    return tag == 'C' ? 17 : 0;
}

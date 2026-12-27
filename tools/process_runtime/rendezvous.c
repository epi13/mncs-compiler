// Both children must be alive before either can produce its result.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "release.h"
int main(void) {
    char tag;
    if (read(0, &tag, 1) != 1 || (tag != 'A' && tag != 'B')) return 2;
    int fd = open(tag == 'A' ? "go" : "peer", O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW, 0600);
    if (fd < 0 || write(fd, "\1", 1) != 1 || close(fd)) return 3;
    if (!(tag == 'A' ? wait_for_release("peer") : released())) return 4;
    struct timespec hold = {0, 350000000};
    nanosleep(&hold, NULL);  // Keep both units observable during admission.
    if (write(1, &tag, 1) != 1) return 5;
    tag += 32;
    return write(2, &tag, 1) == 1 ? 0 : 6;
}

#pragma once
#include <fcntl.h>
#include <string.h>
#include <sys/random.h>
#include <time.h>
#include <unistd.h>

static int publish(const char *name, unsigned char value) {
    int fd = open(name, O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW, 0600);
    if (fd < 0) return 1;
    int bad = write(fd, &value, 1) != 1;
    return close(fd) || bad;
}

static int await_byte(const char *name, unsigned char expected) {
    struct timespec delay = {0, 10000000};
    for (int i = 0; i < 750; ++i) {
        int fd = open(name, O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
        if (fd >= 0) {
            unsigned char b;
            ssize_t n = read(fd, &b, 1);
            close(fd);
            if (n == 1) return b != expected;
        }
        nanosleep(&delay, NULL);
    }
    return 1;
}

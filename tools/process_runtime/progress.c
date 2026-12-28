// Test target only. Both live writers require a challenge byte relayed by
// the guest from the other side of the process observation boundary.
#define _GNU_SOURCE
#ifndef ROUND_BYTES
#define ROUND_BYTES 256
#endif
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

static int rounds(unsigned char tag) {
    char ready[] = "ready-a0", reply[] = "reply-a0";
    if (tag == 'w' || tag == 'r') {
        unsigned char i, a, b;
        if (read(0, &i, 1) != 1 || i >= 4) return 8;
        ready[7] = reply[7] = '0' + i;
        if (tag == 'w') {
            if (await_byte(ready, 1)) return 9;
            ready[6] = 'b';
            return await_byte(ready, 1);
        }
        if (read(0, &a, 1) != 1 || read(0, &b, 1) != 1 || publish(reply, a)) return 10;
        reply[6] = 'b';
        return publish(reply, b);
    }
    if (tag != 'a' && tag != 'b') return 11;
    ready[6] = reply[6] = tag;
    int side = tag == 'a' ? 1 : 2;
    unsigned char data[ROUND_BYTES];
    for (int i = 0; i < 4; ++i) {
        ready[7] = reply[7] = '0' + i;
        if (getrandom(data, sizeof data, 0) != sizeof data ||
            write(side, data, sizeof data) != sizeof data ||
            publish(ready, 1) || await_byte(reply, data[sizeof data - 1])) return 12;
    }
    return 0;
}

int main(void) {
    unsigned char tag;
    if (read(0, &tag, 1) != 1) return 1;
    if (tag >= 'a') return rounds(tag);
    if (tag == 'W') return await_byte("ready-a", 1) || await_byte("ready-b", 1);
    if (tag == 'R') {
        unsigned char a, b;
        if (read(0, &a, 1) != 1 || read(0, &b, 1) != 1) return 2;
        return publish("reply-a", a) || publish("reply-b", b);
    }
    if (tag != 'A' && tag != 'B') return 3;
    int side = tag == 'A' ? 1 : 2;
    unsigned char challenge, data[4096];
    if (getrandom(&challenge, 1, 0) != 1 || write(side, &challenge, 1) != 1) return 4;
    if (publish(side == 1 ? "ready-a" : "ready-b", 1)) return 5;
    if (await_byte(side == 1 ? "reply-a" : "reply-b", challenge)) return 6;
    memset(data, tag, sizeof data);
    if (write(side, data, 4095) != 4095 || write(3-side, data, 4096) != 4096) return 7;
    return 0;
}

// Each round requires a fresh binary response on this child's own stdin.
#define _GNU_SOURCE
#include <string.h>
#include <sys/random.h>
#include <unistd.h>

int main(void) {
    unsigned char challenge[2048], reply[2048];
    for (int round = 0; round < 2; ++round) {
        if (getrandom(challenge, sizeof challenge, 0) != sizeof challenge) return 1;
        challenge[0] = 0;
        challenge[1] = 255;
        challenge[2] = round;
        if (write(round + 1, challenge, sizeof challenge) != sizeof challenge) return 2;
        for (size_t n = 0; n < sizeof reply;) {
            ssize_t got = read(0, reply + n, sizeof reply - n);
            if (got <= 0) return 3;
            n += got;
        }
        if (memcmp(challenge, reply, sizeof reply)) return 4;
    }
    if (read(0, reply, 1) != 0) return 5;
    return write(1, "done", 4) == 4 ? 0 : 6;
}

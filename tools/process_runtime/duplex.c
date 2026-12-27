// The two producers cannot complete in serial. Each waits for the other
// child's first live acknowledgement before filling both pipes.
#define _GNU_SOURCE
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/stat.h>
int main(void) {
    unsigned char tag, data[4096];
    if (read(0, &tag, 1) != 1 || write(1, &tag, 1) != 1) return 2;
    if (tag == 'T') {
        memset(data, tag, sizeof data);
        for (int i = 0; i < 8; ++i)
            if (write(1, data, sizeof data) != sizeof data) return 6;
        return 0;
    }
    if (tag == 'E') return 127;
    if (tag == 'C') { for (;;) pause(); }
    struct timespec delay = {0, 10000000};
    struct stat st;
    for (int i = 0; i < 400; ++i) {
        if (!stat(tag == 'A' ? "1a" : "0a", &st) && st.st_size > 0) {
            memset(data, tag, sizeof data);
            if (write(1, data, 4095) != 4095) return 3;
            memset(data, tag+32, sizeof data);
            if (write(2, data, sizeof data) != sizeof data) return 4;
            return tag == 'A' ? 17 : 0;
        }
        nanosleep(&delay, NULL);
    }
    return 5;
}

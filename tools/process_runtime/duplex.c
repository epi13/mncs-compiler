// The two producers cannot complete in serial. Each waits for the other
// child's first live acknowledgement before filling both pipes.
#define _GNU_SOURCE
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/stat.h>
#ifdef REQUIRE_ARGS
int main(int argc, char **argv) {
    if (argc != 6) return 20 + argc;
    const char *expected[] = {"-", "0", "a b", "$*", ""};
    for (int i = 1; i < 6; ++i)
        if (strcmp(argv[i], expected[i-1])) return 30 + i;
#else
int main(void) {
#endif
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
#ifdef REQUIRE_FOUR
        int ready = 1;
        for (char j = '0'; j <= '3'; ++j) {
            char name[] = {j, 'a', 0};
            if (stat(name, &st) || !st.st_size) ready = 0;
        }
        if (ready) {
#else
        if (!stat(tag == 'A' ? "1a" : "0a", &st) && st.st_size > 0) {
#endif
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

// Pressure fixture. A blocked stderr pipe must not prevent stdout progress.
#include <signal.h>
#include <stdio.h>
#include <unistd.h>
int main(void) {
    int mode = getchar();
    if (mode == 's') return raise(SIGTERM);
    if (mode == 'x') return 127;
    unsigned char b[256];
    for (int i = 0; i < 256; ++i) b[i] = (unsigned char)i;
    int count = mode == 'b' || mode == 'p' ? 512 : 16;
    for (int i = 0; i < count; ++i) {
        if (mode == 'p') b[0] = (unsigned char)(i / 32);
        if (write(2, b, sizeof b) != sizeof b) return 11;
        if (write(1, b, 128) != 128) return 12;
    }
    return 17;
}

// Single-purpose Linux process binding. The operator supplies directory
// identities at build time. No caller-specified paths or replacement writes.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "roots.h"

static int directory(const char *path, uint64_t dev, uint64_t ino) {
    int fd = open(path, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || st.st_dev != dev || st.st_ino != ino) return -1;
    return fd;
}

static int component(const char *name) {
    return *name && strlen(name) <= 255 && !strchr(name, '/') &&
           strcmp(name, ".") && strcmp(name, "..");
}

int main(int argc, char **argv) {
    if (argc != 2 || !component(argv[1])) return 2;
    int dst = directory(DEST, DEST_DEV, DEST_INO);
    if (dst < 0) return 3;
#ifdef SOURCE
    if (getchar() != 0 || getchar() != 0 || getchar() != EOF || ferror(stdin)) return 4;
    int src = directory(SOURCE, SOURCE_DEV, SOURCE_INO);
    if (src < 0 || !component(SOURCE_NAME)) return 3;
    int fd = openat(src, SOURCE_NAME, O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) ||
        st.st_dev != FILE_DEV || st.st_ino != FILE_INO || fsync(fd)) return 4;
    if (renameat2(src, SOURCE_NAME, dst, argv[1], RENAME_NOREPLACE)) return 5;
    // Once linked, a barrier failure is indeterminate. Never retry blindly.
    if (fsync(dst) || fsync(src)) return 6;
#else
    // A two-byte length prevents a short stdin transfer from publishing.
    unsigned char buf[4096];
    size_t n = fread(buf, 1, sizeof buf, stdin);
    if (n < 2 || fgetc(stdin) != EOF || ferror(stdin) ||
        n - 2 != (size_t)buf[0] * 256 + buf[1]) return 4;
    int fd = openat(dst, ".", O_TMPFILE|O_WRONLY|O_CLOEXEC, 0600);
    if (fd < 0 || write(fd, buf+2, n-2) != (ssize_t)n-2 || fsync(fd)) return 4;
    if (linkat(fd, "", dst, argv[1], AT_EMPTY_PATH)) return 5;
    if (fsync(dst)) return 6;
#endif
    return 0;
}

// Linux Store writer protocol: the caller holds both locks across calls.
// No generation knowledge, enumeration, path arguments or replacement writes.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <openssl/evp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "roots.h"

enum { OK, ABSENT, MISMATCH, INVALID, FAILED, UNCERTAIN, OVERSIZE };

static int barrier(int dir, int result) {
#ifdef MNCS_TEST_SYNC_FAILURE
    (void)dir;
    (void)result;
    return UNCERTAIN;
#else
    return fsync(dir) ? UNCERTAIN : result;
#endif
}

static int same(const struct stat *a, const struct stat *b) {
    return S_ISREG(b->st_mode) && b->st_nlink == 1 &&
        a->st_dev == b->st_dev && a->st_ino == b->st_ino &&
        a->st_size == b->st_size &&
        a->st_ctim.tv_sec == b->st_ctim.tv_sec && a->st_ctim.tv_nsec == b->st_ctim.tv_nsec &&
        a->st_mtim.tv_sec == b->st_mtim.tv_sec && a->st_mtim.tv_nsec == b->st_mtim.tv_nsec;
}

int main(int argc, char **argv) {
    (void)argv;
    unsigned char frame[290], expected[32], token[32], data[4097];
    size_t count = fread(frame, 1, sizeof frame, stdin);
    if (argc != 1 || ferror(stdin) || count < 3) return INVALID;
    size_t len = frame[1];
    int retire = frame[0] == 2;
    if ((!retire && frame[0] != 1) || !len || count != 2 + len + (retire ? 32 : 0))
        return INVALID;
    char name[256] = {0};
    memcpy(name, frame + 2, len);
    if (strlen(name) != len || strchr(name, '/') || !strcmp(name, ".") || !strcmp(name, ".."))
        return INVALID;
    if (retire) memcpy(expected, frame + 2 + len, sizeof expected);

    int dir = open(DEST, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    struct stat parent, st, check;
    if (dir < 0 || fstat(dir, &parent)) return FAILED;
    if (parent.st_dev != DEST_DEV || parent.st_ino != DEST_INO) return MISMATCH;
    int pin = openat(dir, name, O_PATH|O_NOFOLLOW|O_CLOEXEC);
    if (pin < 0) {
        if (errno != ENOENT) return FAILED;
        return retire ? barrier(dir, ABSENT) : ABSENT;
    }
    if (fstat(pin, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1) return FAILED;
    if (st.st_size > 4096) return OVERSIZE;
    int fd = openat(dir, name, O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (fd < 0 || fstat(fd, &check)) return FAILED;
    if (!same(&st, &check)) return MISMATCH;
    FILE *file = fdopen(fd, "rb");
    if (!file) return FAILED;
    size_t n = fread(data, 1, sizeof data, file);
    if (ferror(file)) return FAILED;
    if (n != (size_t)st.st_size) return MISMATCH;

    // Fixed-width local framing. Tokens are opaque observations, never authority.
    uint64_t fields[] = {DEST_DEV, DEST_INO, st.st_dev, st.st_ino, st.st_size,
        st.st_ctim.tv_sec, st.st_ctim.tv_nsec, st.st_mtim.tv_sec, st.st_mtim.tv_nsec, len};
    unsigned char input[sizeof fields + 255 + sizeof data];
    memcpy(input, fields, sizeof fields);
    memcpy(input + sizeof fields, name, len);
    memcpy(input + sizeof fields + len, data, n);
    if (!EVP_Digest(input, sizeof fields + len + n, token, NULL, EVP_sha256(), NULL))
        return FAILED;
    if (fstatat(dir, name, &check, AT_SYMLINK_NOFOLLOW)) return FAILED;
    if (!same(&st, &check)) return MISMATCH;
    if (!retire) {
        if (fwrite(token, 1, sizeof token, stderr) != sizeof token ||
            fwrite(data, 1, n, stdout) != n || fflush(NULL)) return FAILED;
        return OK;
    }
    if (memcmp(expected, token, sizeof token)) return MISMATCH;
    // Store's exclusive publication lock serializes the check/unlink interval.
    if (unlinkat(dir, name, 0)) return FAILED;
    return barrier(dir, OK);
}

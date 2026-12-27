// File transport for the generated --sources --raw translation unit.
// Build with -I pointing at the directory containing its export, full.c.
#define _POSIX_C_SOURCE 200809L
#define main mncs_binary_transport
#include "full.c"
#undef main
#include <errno.h>
#include <fcntl.h>
#include <openssl/sha.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

// Cooperative launch in a fresh, private working directory. The supervisor
// creates go only after acquiring the contained child. Never execute a command.
static int released(void) {
    struct timespec pause = {0, 10000000};
    for (int i = 0; i < 500; ++i) {
        int fd = open("go", O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
        if (fd >= 0) {
            struct stat st;
            char b[2];
            int ok = !fstat(fd, &st) && S_ISREG(st.st_mode) &&
                     read(fd, b, sizeof b) == 1 && b[0] == 1;
            close(fd);
            if (ok) return 1;
        } else if (errno != ENOENT) return 0;
        nanosleep(&pause, NULL);
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 4 || argc > 67 || !*argv[1] || strlen(argv[1]) > 512) return 2;
    int owned = !strcmp(argv[2], "--owned");
    if (owned && !released()) return 3;
    static mncs_rec_1 files[64];
    static char keys[64][257];
    static mncs_seq_0 pages[4096];
    static uint8_t data[4096 * 1024];
    size_t count = 0;
    for (int i = 0; i < argc - 3; ++i) {
        char *path = argv[i+3], *base = strrchr(path, '/');
        int k = snprintf(keys[i], sizeof keys[i], "%02d_%s", i, base ? base+1 : path);
        if (k <= 0 || k > 256 || count == 4096) return 2;
        int fd = open(path, O_RDONLY | O_NONBLOCK);
        struct stat st;
        if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode)) return 2;
        FILE *fp = fdopen(fd, "rb");
        if (!fp) return 2;
        size_t cap = (4096-count) * 1024;
        if (cap > 1048576) cap = 1048576;
        uint8_t *buf = data + count * 1024;
        size_t n = fread(buf, 1, cap, fp);
        if (!n || fgetc(fp) != EOF || ferror(fp) || fclose(fp)) return 2;
        files[i] = (mncs_rec_1){{(size_t)k, (uint8_t *)keys[i]}, n};
        for (size_t off = 0; off < n; off += 1024)
            pages[count++] = (mncs_seq_0){n-off < 1024 ? n-off : 1024, buf+off};
    }
    mncs_seq_0 image = mncs_fn_0((mncs_seq_2){argc-3, files},
        (mncs_seq_3){count, pages}, (mncs_seq_0){strlen(argv[1]), (uint8_t *)argv[1]});
    unsigned char pin[32];
    if (image.len < 52 || image.len > 4096 || memcmp(image.data, "MNCSVM01", 8)
        || !SHA256(image.data+40, image.len-40, pin) || memcmp(pin, image.data+8, 32)) return 1;
    const char *out = owned ? "image" : argv[2];
    char *tmp = malloc(strlen(out)+16);
    if (!tmp) return 1;
    sprintf(tmp, "%s.XXXXXX", out);
    int fd = mkstemp(tmp);
    if (fd < 0) return 1;
    ssize_t written = write(fd, image.data, image.len);
    int failed = close(fd) || written != (ssize_t)image.len || link(tmp, out);
    if (unlink(tmp) || failed) return 1;
    for (int i = 0; i < 32; ++i) printf("%02x", pin[i]);
    return puts("") < 0 || fflush(stdout) || ferror(stdout);
}

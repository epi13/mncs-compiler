// File transport for the generated --sources --raw translation unit.
// Build with -I pointing at the directory containing its export, full.c.
#define _POSIX_C_SOURCE 200809L
#define main mncs_binary_transport
#include "full.c"
#undef main
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include "process_runtime/release.h"

// The reviewed profile dispatcher shifts the generated SHA entry points.
#ifdef MNCS_PROFILE_DISPATCH
#define sha_constants mncs_fn_8
#define sha_start mncs_fn_9
#define sha_update mncs_fn_12
#define sha_finish mncs_fn_29
#else
#define sha_constants mncs_fn_7
#define sha_start mncs_fn_8
#define sha_update mncs_fn_11
#define sha_finish mncs_fn_28
#endif
#ifdef MNCS_BINARY64
#define IMAGE_MAGIC "MNCSFP01"
#else
#define IMAGE_MAGIC "MNCSVM01"
#endif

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
    // Reuse std.sha256 from the pinned --sources export (constants,
    // init, update, finalize). Check these ABI slots on regeneration.
    if (image.len < 52 || image.len > 4096 || memcmp(image.data, IMAGE_MAGIC, 8)) return 1;
    mncs_seq_11 constants = sha_constants();
    mncs_rec_12 digest = sha_start();
    for (size_t i = 40; i < image.len; i += 64) {
        size_t n = image.len - i < 64 ? image.len - i : 64;
        digest = sha_update(digest, (mncs_seq_0){n, image.data+i}, n, constants);
    }
    mncs_seq_0 pin = sha_finish(digest, constants);
    if (pin.len != 32 || memcmp(pin.data, image.data+8, 32)) return 1;
    const char *out = owned ? "image" : argv[2];
    char *tmp = malloc(strlen(out)+16);
    if (!tmp) return 1;
    sprintf(tmp, "%s.XXXXXX", out);
    int fd = mkstemp(tmp);
    if (fd < 0) return 1;
    ssize_t written = write(fd, image.data, image.len);
    int failed = close(fd) || written != (ssize_t)image.len || link(tmp, out);
    if (unlink(tmp) || failed) return 1;
    for (int i = 0; i < 32; ++i) printf("%02x", pin.data[i]);
    return puts("") < 0 || fflush(stdout) || ferror(stdout);
}

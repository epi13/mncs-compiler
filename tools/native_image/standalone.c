// File transport between the MNCS source compiler and native emitter.
#define _POSIX_C_SOURCE 200809L
#define main mncs_binary_transport
#include "emitter.c"
#undef main
#include "source_stage.h"
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

static int nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

int main(int argc, char **argv) {
    if (argc != 5 || !*argv[2] || strlen(argv[2]) > 512 || !*argv[4]) return 2;
    char *key = strrchr(argv[1], '/');
    key = key ? key + 1 : argv[1];
    struct stat st;
    if (!*key || strlen(key) > 256 || !lstat(argv[4], &st) || errno != ENOENT) return 2;
    if (strlen(argv[3]) != 64) return 3;
    uint8_t pin[32], source[1025];
    for (int i = 0; i < 32; ++i) {
        int hi = nibble(argv[3][2*i]), lo = nibble(argv[3][2*i+1]);
        if (hi < 0 || lo < 0) return 3;
        pin[i] = (uint8_t)(hi*16 + lo);
    }
    int fd = open(argv[1], O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode)) return 2;
    FILE *fp = fdopen(fd, "rb");
    if (!fp) return 2;
    size_t n = fread(source, 1, sizeof source, fp);
    int bad = ferror(fp);
    if (fclose(fp) || bad || !n || n == sizeof source) return 2;
    uint8_t image[4096];
    size_t len = compile_unit(key, source, n, argv[2], image);
    if (!len) return 4;
    mncs_seq_0 code = mncs_fn_0((mncs_seq_0){len, image}, (mncs_seq_0){sizeof pin, pin});
    if (!code.len || code.len > 4096) return 4;
    char *tmp = malloc(strlen(argv[4])+12);
    if (!tmp) return 5;
    sprintf(tmp, "%s.tmp.XXXXXX", argv[4]);
    fd = mkstemp(tmp);
    if (fd < 0) return 5;
    bad = write(fd, code.data, code.len) != (ssize_t)code.len || fchmod(fd, 0500);
    if (close(fd)) bad = 1;
    if (!bad && link(tmp, argv[4])) bad = 1;
    return unlink(tmp) || bad ? 5 : 0;
}

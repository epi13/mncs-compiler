// Paged transport for the admitted --native-project --raw export.
// Keep generated types private to this translation unit.
#define _POSIX_C_SOURCE 200809L
#define main mncs_source_transport
#include "project.c"
#undef main
#include "source_stage.h"

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

static size_t read_source(const char *path, uint8_t *buf, size_t cap) {
    int fd = open(path, O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) {
        close(fd);
        return 0;
    }
    FILE *fp = fdopen(fd, "rb");
    if (!fp) {
        close(fd);
        return 0;
    }
    size_t n = fread(buf, 1, cap, fp);
    int bad = fgetc(fp) != EOF || ferror(fp);
    return fclose(fp) || bad ? 0 : n;
}

int compile_project(char **paths, int count, char *target, uint8_t pin[32], uint8_t code[4096], size_t *len) {
    if (count < 1 || count > 64) return 2;
    static mncs_rec_1 files[64];
    static char keys[64][257];
    static mncs_seq_0 pages[4096];
    static uint8_t data[4096 * 1024];
    size_t used = 0;
    for (int i = 0; i < count; ++i) {
        const char *base = strrchr(paths[i], '/');
        base = base ? base+1 : paths[i];
        int k = snprintf(keys[i], sizeof keys[i], "%02d_%s", i, base);
        if (k <= 3 || k > 256 || used == 4096) return 2;
        size_t cap = (4096-used) * 1024;
        if (cap > 1048576) cap = 1048576;
        uint8_t *buf = data + used * 1024;
        size_t n = read_source(paths[i], buf, cap);
        if (!n) return 2;
        files[i] = (mncs_rec_1){{(size_t)k, (uint8_t *)keys[i]}, n};
        for (size_t off = 0; off < n; off += 1024)
            pages[used++] = (mncs_seq_0){n-off < 1024 ? n-off : 1024, buf+off};
    }
    mncs_seq_0 result = mncs_fn_0((mncs_seq_2){count, files}, (mncs_seq_3){used, pages},
        (mncs_seq_0){strlen(target), (uint8_t *)target}, (mncs_seq_0){32, pin});
    if (!result.len || result.len > 4096) return 4;
    memcpy(code, result.data, result.len);
    *len = result.len;
    return 0;
}

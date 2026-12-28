// Single-unit transport for the admitted --sources --raw export.
// Keep generated types private to this translation unit.
#define main mncs_source_transport
#include "full.c"
#undef main
#include "source_stage.h"

size_t compile_unit(char *key, uint8_t *source, size_t n, char *target, uint8_t image[4096]) {
    mncs_rec_1 file = {{strlen(key), (uint8_t *)key}, n};
    mncs_seq_0 page = {n, source};
    mncs_seq_0 result = mncs_fn_0((mncs_seq_2){1, &file}, (mncs_seq_3){1, &page},
        (mncs_seq_0){strlen(target), (uint8_t *)target});
    if (!result.len || result.len > 4096) return 0;
    memcpy(image, result.data, result.len);
    return result.len;
}

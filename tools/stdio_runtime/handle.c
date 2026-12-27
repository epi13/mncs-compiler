#include "handler.c"
#include "release.h"
#include <errno.h>
#include <unistd.h>

int valid_reply(const uint8_t *, size_t);

int handle_frame(const uint8_t *frame, size_t n, int source_fd) {
    uint8_t source[64];
    ssize_t size;
    do {
        size = pread(source_fd, source, sizeof source, 0);
    } while (size < 0 && errno == EINTR);
    if (size < 0) return 3;
    mncs_input_0 request = {.data=frame, .len=n};
    mncs_input_1 view = {.data=source, .len=(size_t)size};
    mncs_result response = mncs_entry(request, view);
    int rc = 0;
    if (!response.len || response.len > 1024 || !response.data ||
        !valid_reply(response.data, response.len)) rc = 3;
    for (size_t sent = 0; !rc && sent < response.len;) {
        ssize_t count = write(STDOUT_FILENO, response.data + sent, response.len - sent);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) rc = 3;
        else sent += (size_t)count;
    }
    release_call();
    return rc;
}

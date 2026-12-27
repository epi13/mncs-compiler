#include "feed.c"
#include "release.h"
#include <errno.h>
#include <signal.h>
#include <sys/stat.h>
#include <unistd.h>

int handle_frame(const uint8_t *, size_t, int);

// Use the same compiled MNCS policy in both directions. The outer turn
// keeps its borrowed spans until handle_frame returns.
int valid_reply(const uint8_t *data, size_t n) {
    mncs_input_0 empty = {.data=NULL, .len=0};
    mncs_input_1 reply = {.data=data, .len=n};
    mncs_result r = mncs_entry(empty, reply, true, false);
    return r.f_status > 3 && r.f_status == n && !r.f_pending.len;
}

// The launcher supplies an already opened regular file on descriptor 3.
// The guest gets a bounded snapshot per turn, never a path or descriptor.
int main(void) {
    struct stat st;
    if (fstat(3, &st) || !S_ISREG(st.st_mode)) return 3;
    signal(SIGPIPE, SIG_IGN);
    uint8_t saved[1024], chunk[1024];
    size_t pending = 0;
    bool eof = false, drain = false;
    for (;;) {
        ssize_t n = 0;
        if (!drain && !eof) {
            if (pending == sizeof saved) return 2;
            do {
                n = read(STDIN_FILENO, chunk, sizeof chunk - pending);
            } while (n < 0 && errno == EINTR);
            if (n < 0) return 3;
            eof = n == 0;
        }
        mncs_input_0 previous = {.data=saved, .len=pending};
        mncs_input_1 input = {.data=chunk, .len=(size_t)n};
        mncs_result turn = mncs_entry(previous, input, eof, false);
        uint64_t status = turn.f_status;
        if (status == 2 || status == 1 || status == 3) {
            release_call();
            return status == 2 ? 0 : 2;
        }
        if (turn.f_pending.len > sizeof saved || turn.f_frame.len != status ||
            turn.f_pending.len + status != pending + (size_t)n ||
            (turn.f_pending.len && !turn.f_pending.data) || (status && !turn.f_frame.data)) {
            release_call();
            return 3;
        }
        int rc = status ? handle_frame(turn.f_frame.data, status, 3) : 0;
        pending = turn.f_pending.len;
        if (pending) memmove(saved, turn.f_pending.data, pending);
        release_call();
        if (rc) return rc;
        drain = status && pending;
    }
}

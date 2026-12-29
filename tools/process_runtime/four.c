// Each challenge identifies both its writer and round, so repeated or
// cross-wired reads cannot release the next round.
#define ROUND_BYTES 1152
#define _GNU_SOURCE
#include "progress_io.h"

int main(void) {
    unsigned char tag, round, value, data[ROUND_BYTES];
    char ready[] = "ready-a0", reply[] = "reply-a0";
    if (read(0, &tag, 1) != 1) return 1;
    if (tag == 'w' || tag == 'r') {
        if (read(0, &round, 1) != 1 || round > 1) return 2;
        ready[7] = reply[7] = '0' + round;
        for (int i = 0; i < 4; ++i) {
            if (tag == 'w') {
                ready[6] = 'a' + i;
                if (await_byte(ready, 1)) return 3;
            } else {
                if (read(0, &value, 1) != 1 || (value & 7) != (round << 2) + i) return 4;
                reply[6] = 'a' + (value & 3);
                if (publish(reply, value)) return 5;
            }
        }
        return 0;
    }
    int dynamic = tag <= 1;
    int rotating = dynamic || tag == 'e';
    // A replacement starts only after the first generation was reaped.
    int first = dynamic ? tag : rotating && access("done-d0", F_OK) == 0;
    if (dynamic && publish(first ? "stdin-1" : "stdin-0", tag)) return 11;
    if (rotating) tag = 'd';
    if (tag < 'a' || tag > 'd') return 6;
    int id = tag - 'a';
    ready[6] = reply[6] = tag;
    for (round = first; round < (rotating ? first + 1 : 2); ++round) {
        ready[7] = reply[7] = '0' + round;
        if (getrandom(data, sizeof data, 0) != sizeof data) return 8;
        value = (data[1151] & 248) | (round << 2) | id;
        data[1151] = value;
        if (write(rotating ? 2 : 1, data, sizeof data) != sizeof data || publish(ready, 1)
            || await_byte(reply, value)) return 9;
    }
    if (rotating) {
        if (publish(first ? "done-d1" : "done-d0", 1)) return 10;
        return first ? 23 : 17;
    }
    char done[] = "done-a";
    done[5] = tag;
    if (publish(done, 1)) return 10;
    return 0;
}

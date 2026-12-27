#include "handler.c"
#include <time.h>

// Copy every borrowed view before releasing the entry's temporary arena.
// The only state retained across calls is the application's bounded byte view.
static void release_call(void) {
    while (mncs_arena_head) {
        mncs_arena_chunk *old = mncs_arena_head;
        mncs_arena_head = old->next;
        free(old);
    }
}

int mn_handle(const unsigned char *data,size_t n,unsigned char *out,size_t capacity,int64_t deadline) {
    static uint8_t state[4096];
    static size_t used;
    size_t total=0;
    for (unsigned step=0; step<2048; step++) {
        struct timespec ts;
        if (clock_gettime(CLOCK_MONOTONIC,&ts) ||
            (int64_t)ts.tv_sec*1000+ts.tv_nsec/1000000 >= deadline) return -1;
        size_t take=n>4096 ? 4096 : n;
        unsigned event=n>take ? 1 : (n ? 2 : 3);
        mncs_input_0 previous={.data=state,.len=used};
        mncs_input_1 chunk={.data=data,.len=take};
        mncs_result r=mncs_entry(previous,chunk,event);
        if (!r.f_ok || r.f_state.len>sizeof state || r.f_output.len>capacity-total ||
            (r.f_output.len && !r.f_output.data) || (r.f_state.len && !r.f_state.data) ||
            (event==1 && r.f_more) || (event==3 && r.f_more && !r.f_output.len)) {
            release_call();
            return -1;
        }
        if (r.f_output.len) memcpy(out+total,r.f_output.data,r.f_output.len);
        total+=r.f_output.len;
        used=r.f_state.len;
        if (used) memmove(state,r.f_state.data,used);
        release_call();
        data+=take;
        n-=take;
        if (!n && !r.f_more) return (int)total;
    }
    return -1;
}

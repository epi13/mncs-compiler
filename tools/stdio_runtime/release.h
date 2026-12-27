// Each embedded entry is compiled into its own translation unit.
// Consume or copy borrowed spans before resetting its temporary arena.
static void release_call(void) {
    while (mncs_arena_head) {
        mncs_arena_chunk *old = mncs_arena_head;
        mncs_arena_head = old->next;
        free(old);
    }
}

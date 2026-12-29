// Transport only. The operator fixes the pure native application, libraries
// and step bound. No guest argument, shell, grant or executable selection.
#define _GNU_SOURCE
#include <unistd.h>
#ifdef __linux__
#include <sys/syscall.h>
#endif
int main(int argc, char **argv) {
    (void)argv;
    if (argc != 1 || MNCS_PROGRAM[0] != '/' || MNCS_WORKER_APP[0] != '/' ||
        MNCS_WORKER_LIB[0] != '/' || MNCS_WORKER_STD[0] != '/') return 64;
    char *args[] = {MNCS_PROGRAM, "run-app", MNCS_WORKER_APP,
        "--library", MNCS_WORKER_LIB, "--library", MNCS_WORKER_STD,
        "--step-budget", "10000000", "--",
#ifdef MNCS_WORKER_PROFILE
        MNCS_WORKER_PROFILE,
#endif
        NULL};
    // A pure worker gets only its standard streams. In particular, a
    // surviving child must not keep the application directory flock alive.
#ifdef __linux__
    if (syscall(SYS_close_range, 3U, ~0U, 0U) != 0) return 126;
#else
    closefrom(3);
#endif
    execv(MNCS_PROGRAM, args);
    return 126;
}

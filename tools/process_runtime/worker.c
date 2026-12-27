// Transport only. The operator fixes the pure native application, libraries
// and step bound. No guest argument, shell, grant or executable selection.
#include <unistd.h>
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
    execv(MNCS_PROGRAM, args);
    return 126;
}

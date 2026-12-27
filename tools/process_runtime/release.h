// Cooperative launch in a fresh, private working directory. The supervisor
// creates go only after acquiring the contained child. Never execute a command.
static int released(void) {
    struct timespec pause = {0, 10000000};
    for (int i = 0; i < 500; ++i) {
        int fd = open("go", O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
        if (fd >= 0) {
            struct stat st;
            char b[2];
            int ok = !fstat(fd, &st) && S_ISREG(st.st_mode) &&
                     read(fd, b, sizeof b) == 1 && b[0] == 1;
            close(fd);
            if (ok) return 1;
        } else if (errno != ENOENT) return 0;
        nanosleep(&pause, NULL);
    }
    return 0;
}

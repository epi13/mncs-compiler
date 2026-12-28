// Linux transport for a single operator-selected executable. All descendants
// stay in the provider unit. No shell, path search or caller-selected target.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifndef MNCS_PROGRAM
#error Define MNCS_PROGRAM as a trusted absolute executable path
#endif
#include "release.h"

static int send_all(int fd, const uint8_t *p, size_t n) {
    while (n) {
        ssize_t k = write(fd, p, n);
        if (k < 0 && errno == EINTR) continue;
        if (k <= 0) return -1;
        p += k;
        n -= k;
    }
    return 0;
}

#ifdef MNCS_PAIR
#ifndef MNCS_LIVE
#error paired transport requires live mode
#endif
#ifndef MNCS_LANE_COUNT
#define MNCS_LANE_COUNT 2
#endif
#if MNCS_LANE_COUNT < 2 || MNCS_LANE_COUNT > 4
#error invalid streaming lane count
#endif
static char lane;
static int paired_file(char kind, int flags) {
    char name[] = {lane, kind, 0};
    int fd = open(name, flags|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) ||
        st.st_nlink != 1 || st.st_uid != geteuid() || st.st_size) return -1;
    return fd;
}
static int marker_fd, ack_fd;
static int checkpoint(int round, int eof) {
    unsigned char item = eof ? 'e' : 'r';
    if (round >= 10 || send_all(marker_fd, &item, 1)) return 0;
    struct timespec pause = {0, 10000000};
    for (int i = 0; i < 500; ++i) {
        unsigned char ack;
        ssize_t n = pread(ack_fd, &ack, 1, round);
        if (n == 1) return ack == 1;
        if (n < 0 && errno != EINTR) return 0;
        nanosleep(&pause, NULL);
    }
    return 0;
}
#elif defined(MNCS_LIVE)
// Publish a stable prefix. Do not consume another pipe block before
// the supervisor has acknowledged its reads. EOF also yields a barrier.
static int checkpoint(int round, int eof) {
    char marker[] = "r0", ack[] = "a0";
    marker[0] = eof ? 'e' : 'r';
    marker[1] += round;
    ack[1] += round;
    int fd = open(marker, O_CREAT|O_EXCL|O_WRONLY|O_CLOEXEC|O_NOFOLLOW, 0600);
    return fd >= 0 && close(fd) == 0 && wait_for_release(ack);
}
#endif

// Keep draining past the retained prefix so both pipes can reach EOF.
// The outer session deadline and cgroup apply throughout.
static int drain(int pipes[2][2], int files[2], uint8_t *flags) {
    struct pollfd p[2] = {{pipes[0][0], POLLIN, 0}, {pipes[1][0], POLLIN, 0}};
    size_t remaining[2] = {4096, 4096};
#ifdef MNCS_LIVE
    int round = 0;
    size_t pending = 0;
#endif
    while (p[0].fd >= 0 || p[1].fd >= 0) {
        if (poll(p, 2, -1) < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        for (int i = 0; i < 2; ++i) {
            if (!p[i].revents) continue;
            uint8_t buf[4096];
            size_t limit = sizeof buf;
#ifdef MNCS_LIVE
            if (remaining[i]) limit = 1024 - pending;
#endif
            ssize_t n = read(p[i].fd, buf, limit);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) return -1;
            if (!n) {
                close(p[i].fd);
                p[i].fd = -1;
                continue;
            }
            size_t keep = (size_t)n;
            if (keep > remaining[i]) {
                *flags |= 1u << i;
                keep = remaining[i];
            }
            if (send_all(files[i], buf, keep)) return -1;
            remaining[i] -= keep;
#ifdef MNCS_LIVE
            pending += keep;
            // Opt-in interactive profile. A short first write is observable
            // even if the producer waits for acknowledgement before continuing.
#ifdef MNCS_PROMPT
            if (round == 0 && pending && pending < 1024) {
                if (!checkpoint(round++, 0)) return -1;
                pending = 0;
            }
#endif
            if (pending == 1024) {
                if (!checkpoint(round++, 0)) return -1;
                pending = 0;
            }
#endif
        }
    }
#ifdef MNCS_LIVE
    if (!checkpoint(round, 1)) return -1;
#endif
    return 0;
}

int main(int argc, char **argv) {
    struct stat dir;
    if (!argc || MNCS_PROGRAM[0] != '/' || stat(".", &dir) ||
        dir.st_uid != geteuid() || (dir.st_mode & 077) || !released()) return 111;
#ifdef MNCS_PAIR
    if (argc < 2 || (argv[1][0] < '0' || argv[1][0] >= '0' + MNCS_LANE_COUNT) || argv[1][1]) return 111;
#if !defined(MNCS_PAIR_ARGS) || defined(MNCS_WORKER_APP)
    if (argc != 2) return 111;
#endif
#ifdef MNCS_PAIR_ARGS
    for (int i = 2; i < argc; ++i) {
        char *dst = argv[i];
        for (char *src = dst; *src; ++src) {
            if (*src == '$') return 111;
            if (*src != '%') *dst++ = *src;
            else {
                ++src;
                if (*src != '%' && *src != 'D') return 111;
                *dst++ = *src == 'D' ? '$' : '%';
            }
        }
        *dst = 0;
    }
#endif
    lane = argv[1][0];
    ++argv;
    marker_fd = paired_file('m', O_WRONLY|O_APPEND);
    ack_fd = paired_file('a', O_RDONLY);
    if (marker_fd < 0 || ack_fd < 0) return 111;
#endif
    int pipes[2][2], files[2], error[2];
    if (pipe2(error, O_CLOEXEC)) return 111;
    for (int i = 0; i < 2; ++i) {
#ifdef MNCS_PAIR
        files[i] = paired_file(i ? 'e' : 'o', O_WRONLY|O_APPEND);
#else
        files[i] = open(i ? "err" : "out", O_CREAT|O_EXCL|O_WRONLY|O_CLOEXEC|O_NOFOLLOW, 0600);
#endif
        if (files[i] < 0 || pipe2(pipes[i], O_CLOEXEC)) return 111;
    }
    pid_t pid = fork();
    if (pid < 0) return 111;
    if (!pid) {
#ifdef MNCS_WORKER_APP
        // A fixed pure worker. Never pass through guest arguments to a CLI.
        char *worker[] = {MNCS_PROGRAM, "run-app", MNCS_WORKER_APP,
            "--library", MNCS_WORKER_LIB, "--library", MNCS_WORKER_STD,
            "--step-budget", "10000000", "--", NULL};
        argv = worker;
#else
        argv[0] = MNCS_PROGRAM;
#endif
        if (dup2(pipes[0][1], 1) >= 0 && dup2(pipes[1][1], 2) >= 0)
            execv(MNCS_PROGRAM, argv);
        uint8_t failed = 1;
        (void)send_all(error[1], &failed, 1);
        _exit(127);
    }
    close(error[1]);
    close(pipes[0][1]);
    close(pipes[1][1]);
    uint8_t receipt[4] = {1, 0, 0, 0}, failed;
    int bad = read(error[0], &failed, 1) != 0;
    close(error[0]);
    if (drain(pipes, files, &receipt[3])) {
        kill(pid, SIGKILL);
        bad = 1;
    }
    int status;
    while (waitpid(pid, &status, 0) < 0) if (errno != EINTR) return 111;
    if (close(files[0]) || close(files[1]) || bad) return 111;
    if (WIFEXITED(status)) receipt[2] = WEXITSTATUS(status);
    else if (WIFSIGNALED(status)) {
        receipt[1] = 1;
        receipt[2] = WTERMSIG(status);
    } else return 111;
    return send_all(1, receipt, sizeof receipt) ? 111 : 0;
}

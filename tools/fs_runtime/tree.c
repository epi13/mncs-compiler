// Linux recursive read grant. Operator holds the private view on fd 9 across
// projection and guest execution. '+' files are solely owned by this grant.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

enum { VIEW = 9, LIMIT = 64, VIEW_LIMIT = 1024, PUBLICATION_SLOTS = 2, MAX_BYTES = 4096, MAX_THREADS = 8 };
struct item {
    char key[34];
    struct stat st;
    int fd;
    unsigned char data[MAX_BYTES + 1];
};
static struct item jobs[LIMIT];
static size_t count, visited;
static atomic_int stopped;
static atomic_size_t cursor;
static int threads;

static int same(const struct stat *a, const struct stat *b) {
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino &&
        a->st_mode == b->st_mode && a->st_size == b->st_size &&
        a->st_ctim.tv_sec == b->st_ctim.tv_sec && a->st_ctim.tv_nsec == b->st_ctim.tv_nsec;
}

static int dot(const char *s) { return !strcmp(s, ".") || !strcmp(s, ".."); }

// Bound directory-only trees too. No component may alias the separator.
static void scan(int fd, const char *prefix, const struct stat *view) {
    DIR *dir = fdopendir(fd);
    struct stat start, end;
    if (!dir || fstat(fd, &start) ||
        (start.st_dev == view->st_dev && start.st_ino == view->st_ino)) exit(2);
    for (;;) {
        errno = 0;
        struct dirent *e = readdir(dir);
        if (!e) {
            if (errno) exit(2);
            break;
        }
        const char *name = e->d_name;
        if (dot(name)) continue;
        if (++visited > 256) exit(2);
        for (const unsigned char *p = (const unsigned char *)name; *p; ++p)
            if (*p < 32 || *p > 126 || *p == ':' || *p == '"' || *p == '\\') exit(2);
        char key[34];
        int n = snprintf(key, sizeof key, "%s%s%s", prefix, prefix[1] ? ":" : "", name);
        if (n < 0 || n >= (int)sizeof key) exit(2);
        struct stat st, opened;
        if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW)) exit(2);
        int flags = O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC;
        if (S_ISDIR(st.st_mode)) flags |= O_DIRECTORY;
        else if (!S_ISREG(st.st_mode) || st.st_nlink != 1 ||
                 st.st_size > MAX_BYTES || count == LIMIT) exit(2);
        int child = openat(fd, name, flags);
        if (child < 0 || fstat(child, &opened) || !same(&st, &opened)) exit(2);
        if (S_ISDIR(st.st_mode)) scan(child, key, view);
        else {
            struct item *j = &jobs[count++];
            strcpy(j->key, key);
            j->st = st;
            j->fd = child;
        }
    }
    if (fstat(fd, &end) || !same(&start, &end) || closedir(dir)) exit(2);
}

// A sealed bounded queue. Each worker owns its first slot, then steals
// remaining work. Cancellation stops admission. Join precedes all writes.
static void *consume(void *arg) {
    for (size_t i = *(int *)arg; i < count && !stopped; i = atomic_fetch_add(&cursor, 1)) {
        struct item *j = &jobs[i];
        ssize_t n = pread(j->fd, j->data, sizeof j->data, 0);
        struct stat after;
        if (n != j->st.st_size || fstat(j->fd, &after) || !same(&j->st, &after))
            stopped = 1;
    }
    return NULL;
}

static int order(const void *a, const void *b) {
    return strcmp(((const struct item *)a)->key, ((const struct item *)b)->key);
}

static int project(int argc, char **argv) {
    struct stat view, marker;
    if (argc != 3 || strlen(argv[2]) != 1 || argv[2][0] < '1' || argv[2][0] > '8' ||
        fstat(VIEW, &view) || !S_ISDIR(view.st_mode) || view.st_uid != geteuid() ||
        (view.st_mode & 077) || flock(VIEW, LOCK_EX|LOCK_NB) ||
        fstatat(VIEW, ".tree-view", &marker, AT_SYMLINK_NOFOLLOW) ||
        !S_ISDIR(marker.st_mode)) return 2;
    scan(open(argv[1], O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC), "+", &view);
    qsort(jobs, count, sizeof *jobs, order);
    threads = argv[2][0] - '0';
    if ((size_t)threads > count) threads = (int)count;
    cursor = threads;
    pthread_t ids[MAX_THREADS];
    int first[MAX_THREADS];
    int started = 0;
    for (; started < threads; ++started) {
        first[started] = started;
        if (pthread_create(&ids[started], NULL, consume, &first[started])) {
            stopped = 1;
            break;
        }
    }
    for (int i = 0; i < started; ++i)
        if (pthread_join(ids[i], NULL)) return 3;
    if (stopped) return 3;

    char old[LIMIT][34];
    size_t used = 0, other = 0;
    DIR *dir = fdopendir(openat(VIEW, ".", O_RDONLY|O_DIRECTORY|O_CLOEXEC));
    if (!dir) return 4;
    for (;;) {
        errno = 0;
        struct dirent *e = readdir(dir);
        if (!e) {
            if (errno) return 4;
            break;
        }
        const char *name = e->d_name;
        if (dot(name)) continue;
        if (*name != '+') {
            if (strcmp(name, ".tree-view") && strncmp(name, ".idx-", 5)) return 4;
            // The generation and temporary HEAD must both fit before publication.
            if (++other + count > VIEW_LIMIT - PUBLICATION_SLOTS) return 4;
            continue;
        }
        struct stat st;
        if (used == LIMIT || strlen(name) >= sizeof old[0] ||
            fstatat(VIEW, name, &st, AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode) ||
            st.st_nlink != 1) return 4;
        strcpy(old[used++], name);
    }
    if (closedir(dir)) return 4;
    for (size_t i = 0; i < used; ++i)
        if (unlinkat(VIEW, old[i], 0)) return 4;
    for (size_t i = 0; i < count; ++i) {
        struct item *j = &jobs[i];
        int out = openat(VIEW, j->key, O_CREAT|O_EXCL|O_WRONLY|O_CLOEXEC|O_NOFOLLOW, 0600);
        if (out < 0 || write(out, j->data, j->st.st_size) != j->st.st_size || close(out)) return 4;
    }
    fprintf(stderr, "files=%zu workers=%d\n", count, started);
    return 0;
}

#ifndef MNCS_RUNNER
int main(int argc, char **argv) { return project(argc, argv); }
#else
// Operator-built application boundary. The guest only receives the pinned
// directory. No command, grant, lock mode or library lookup comes from it.
static int member(const char *name, const char *const *set) {
    for (; *set; ++set) if (!strcmp(name, *set)) return 1;
    return 0;
}

int main(int argc, char **argv) {
    static const char *const shared[] = { MNCS_READ_COMMANDS, NULL };
    static const char *const refresh[] = { MNCS_REFRESH_COMMANDS, NULL };
    if (argc < 5 || argc > 260 || MNCS_RUNNER[0] != '/' || MNCS_APP[0] != '/' ||
        MNCS_LIB[0] != '/' || MNCS_STD[0] != '/') return 64;
    int reload = member(argv[4], refresh);
    int mode = !reload && member(argv[4], shared) ? LOCK_SH : LOCK_EX;
    int fd = open(argv[1], O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
    struct stat st, marker;
    if (fd < 0 || fstat(fd, &st) || st.st_uid != geteuid() || (st.st_mode & 077) ||
        fstatat(fd, ".tree-view", &marker, AT_SYMLINK_NOFOLLOW) ||
        !S_ISDIR(marker.st_mode)) return 65;
    if (flock(fd, mode|LOCK_NB)) return errno == EWOULDBLOCK ? 75 : 66;
    if (fd != VIEW) {
        if (dup2(fd, VIEW) < 0) return 66;
        close(fd);
    }
    if (reload) {
        int status = project(3, argv + 1);
        if (status) return status;
    }
    // exec preserves the open file description until the application exits,
    // even if the invoking shell disappears. No separate keeper to orphan.
    char *args[276] = {MNCS_RUNNER, "run-app", MNCS_APP, "--library", MNCS_LIB,
        "--library", MNCS_STD, "--step-budget", "40000000", "--grant-fs",
        "fs_root=/proc/self/fd/9", "--"};
    int next = 12;
#ifdef MNCS_PARALLEL_APP
    if (reload && argv[3][0] != '1') {
        args[2] = MNCS_PARALLEL_APP;
        args[11] = "--library";
        args[12] = MNCS_VM;
        args[13] = "--grant-process";
        args[14] = "process_capability=" MNCS_WORKER;
        args[15] = "--";
        args[16] = MNCS_WORKER;
        next = 17;
#ifdef MNCS_WORKER_WIDTH
        // project() already validated the one-digit worker ceiling.
        args[next++] = argv[3];
#endif
    }
#endif
    for (int i = 4; i < argc; ++i) args[next++] = argv[i];
    args[next] = NULL;
    execv(MNCS_RUNNER, args);
    return 126;
}
#endif

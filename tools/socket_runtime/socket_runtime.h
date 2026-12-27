/* Linux/OpenSSL provider for a trusted, arena-free MNCS embedded entry.
 * Include after the generated translation unit; compile with -D_GNU_SOURCE.
 * The host grants a specific endpoint or a pre-bound listening descriptor.
 * One owner per stream. Close on every error; never retry a partial frame.
 * Block SIGPIPE on the I/O thread (OpenSSL's socket BIO uses write). */
#pragma once
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

typedef struct { int fd; SSL *tls; } mn_stream;
typedef struct { const char *ca, *cert, *key; unsigned char peer_sha256[32]; } mn_tls_grant;

static inline int64_t mn_now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return -1;
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}
static inline int mn_left(int64_t end) {
    int64_t now = mn_now();
    if (now < 0 || end <= now || end - now > INT_MAX) { errno = ETIMEDOUT; return -1; }
    return (int)(end - now);
}
static inline int mn_wait(int fd, short events, int64_t end) {
    struct pollfd p = {fd, events, 0};
    for (;;) {
        int left = mn_left(end);
        if (left < 0) return -1;
        int n = poll(&p, 1, left);
        if (n < 0 && errno == EINTR) continue;
        if (!n) errno = ETIMEDOUT;
        if (n <= 0) return -1;
        if (p.revents & events) return 0;
        errno = ECONNRESET;
        return -1;
    }
}
static inline void mn_close(mn_stream *s) {
    if (s->tls) SSL_free(s->tls);
    if (s->fd >= 0) close(s->fd);
    *s = (mn_stream){-1, NULL};
}
static inline int mn_tls_wait(mn_stream *s, int rc, int64_t end) {
    int e = SSL_get_error(s->tls, rc);
    if (e == SSL_ERROR_WANT_READ) return mn_wait(s->fd, POLLIN, end);
    if (e == SSL_ERROR_WANT_WRITE) return mn_wait(s->fd, POLLOUT, end);
    errno = EPROTO;
    return -1;
}
/* Take ownership of a connected stream. Verify the actual socket domain,
 * kernel credentials or certificate chain and pinned leaf before any data. */
static inline int mn_attach_authorized(mn_stream *s, int fd, int server,
                            const unsigned char *pins, size_t count_pins, size_t *matched,
                            const mn_tls_grant *grant, int64_t end, int (*authorize)(X509 *,void *),void *arg) {
    *s = (mn_stream){fd, NULL};
    int domain, type;
    socklen_t len = sizeof(domain);
    if (fd < 0 || mn_left(end) < 0 ||
        getsockopt(fd,SOL_SOCKET,SO_DOMAIN,&domain,&len) ||
        getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&len) || type != SOCK_STREAM ||
        fcntl(fd,F_SETFL,O_NONBLOCK) < 0 || fcntl(fd,F_SETFD,FD_CLOEXEC) < 0) goto fail;
    if (!grant) {
        struct ucred peer;
        len = sizeof(peer);
        if (domain != AF_UNIX || getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&peer,&len) ||
            len != sizeof(peer) || peer.uid != geteuid() || peer.pid <= 0) goto fail;
        return 0;
    }
    if ((domain != AF_INET && domain != AF_INET6) ||
        !grant->ca || !grant->cert || !grant->key) goto fail;
    SSL_CTX *ctx = SSL_CTX_new(TLS_method());
    if (!ctx) goto fail;
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT, NULL);
    SSL_CTX_set_options(ctx, SSL_OP_NO_RENEGOTIATION | SSL_OP_NO_COMPRESSION);
    if (SSL_CTX_set_min_proto_version(ctx,TLS1_2_VERSION) == 1 &&
        SSL_CTX_load_verify_locations(ctx,grant->ca,NULL) == 1 &&
        SSL_CTX_use_certificate_chain_file(ctx,grant->cert) == 1 &&
        SSL_CTX_use_PrivateKey_file(ctx,grant->key,SSL_FILETYPE_PEM) == 1 &&
        SSL_CTX_check_private_key(ctx) == 1) s->tls = SSL_new(ctx);
    SSL_CTX_free(ctx);
    if (!s->tls || SSL_set_fd(s->tls,fd) != 1) goto fail;
    for (;;) {
        if (mn_left(end) < 0) goto fail;
        ERR_clear_error();
        int rc = server ? SSL_accept(s->tls) : SSL_connect(s->tls);
        if (rc == 1) break;
        if (mn_tls_wait(s,rc,end)) goto fail;
    }
    X509 *peer = SSL_get0_peer_certificate(s->tls);
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned count = 0;
    if (!peer || SSL_get_verify_result(s->tls) != X509_V_OK ||
        X509_digest(peer,EVP_sha256(),digest,&count) != 1 || count != 32 ||
        mn_left(end) < 0 || !pins || (!count_pins && !authorize) || count_pins > 256) goto fail;
    size_t hits=0;
    for (size_t i=0;i<count_pins;i++) {
        if (!CRYPTO_memcmp(digest,pins+32*i,32)) {
            if (matched) *matched=i;
            hits++;
        }
    }
    if (!hits && server && authorize && authorize(peer,arg)) return 0;
    if (hits!=1) goto fail;
    return 0;
fail:
    mn_close(s);
    return -1;
}
static inline int mn_attach_pins(mn_stream *s,int fd,int server,const unsigned char *pins,
                   size_t count,size_t *matched,const mn_tls_grant *grant,int64_t end){
    return mn_attach_authorized(s,fd,server,pins,count,matched,grant,end,NULL,NULL);
}
static inline int mn_attach(mn_stream *s,int fd,int server,const mn_tls_grant *grant,int64_t end) {
    return mn_attach_pins(s,fd,server,grant ? grant->peer_sha256 : NULL,1,NULL,grant,end);
}
static inline int mn_accept(mn_stream *s,int listener,const mn_tls_grant *g,int64_t end) {
    int ms = mn_left(end);
    if (ms < 0 || mncs_entry(g ? 1 : 2,2,0,0,ms) != 2) return -1;
    int flags = fcntl(listener,F_GETFL);
    if (flags < 0 || !(flags & O_NONBLOCK)) return -1;
    while (!mn_wait(listener,POLLIN,end)) {
        int fd = accept4(listener,NULL,NULL,SOCK_NONBLOCK|SOCK_CLOEXEC);
        if (fd >= 0) return mn_attach(s,fd,1,g,end);
        if (errno != EAGAIN && errno != EINTR) break;
    }
    return -1;
}
static inline int mn_connect(mn_stream *s,const struct sockaddr *addr,socklen_t n,
                             const mn_tls_grant *g,int64_t end) {
    int ms = mn_left(end);
    if (!addr || n < sizeof(sa_family_t) || ms < 0 ||
        mncs_entry(g ? 1 : 2,1,0,0,ms) != 1) return -1;
    if (g ? (addr->sa_family != AF_INET && addr->sa_family != AF_INET6)
          : addr->sa_family != AF_UNIX) return -1;
    int fd = socket(addr->sa_family,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);
    if (fd < 0) return -1;
    if (connect(fd,addr,n)) {
        int error = 0;
        socklen_t len = sizeof(error);
        if (errno != EINPROGRESS || mn_wait(fd,POLLOUT,end) ||
            getsockopt(fd,SOL_SOCKET,SO_ERROR,&error,&len) || error) {
            close(fd);
            return -1;
        }
    }
    return mn_attach(s,fd,0,g,end);
}
static inline int mn_transfer(mn_stream *s,void *data,size_t size,int writing,int64_t end) {
    unsigned char *p = data;
    while (size) {
        if (mn_left(end) < 0) return -1;
        ssize_t n;
        if (s->tls) {
            ERR_clear_error();
            int part = size > INT_MAX ? INT_MAX : (int)size;
            int rc = writing ? SSL_write(s->tls,p,part) : SSL_read(s->tls,p,part);
            if (rc <= 0) {
                if (mn_tls_wait(s,rc,end)) return -1;
                continue;
            }
            n = rc;
        } else {
            n = writing ? send(s->fd,p,size,MSG_NOSIGNAL) : recv(s->fd,p,size,0);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
                if (mn_wait(s->fd,writing ? POLLOUT : POLLIN,end)) return -1;
                continue;
            }
            if (n <= 0) return -1;
        }
        p += n;
        size -= (size_t)n;
    }
    return mn_left(end) < 0 ? -1 : 0;
}
/* The caller supplies storage; no allocation from an untrusted wire length.
 * The MNCS entry drives each transition. The provider independently checks
 * memory capacity and direction before carrying out a requested effect. */
static inline int mn_frame(mn_stream *s,void *buf,uint32_t capacity,int writing,int64_t end) {
    uint32_t n = writing ? capacity : 0;
    uint32_t prefix = htonl(n);
    if (!buf || s->fd < 0) return -1;
    for (unsigned phase=0; phase<3; ++phase) {
        int left = mn_left(end);
        if (left < 0 || n > capacity || n > INT_MAX) goto fail;
        uint64_t command = mncs_entry(s->tls ? 1 : 2,writing ? 4 : 3,phase,n,left);
        if (phase==0 && command==(writing ? 4u : 3u)) {
            if (mn_transfer(s,&prefix,4,writing,end)) goto fail;
            n=ntohl(prefix);
        } else if (phase==1 && n && command==(writing ? 6u : 5u)) {
            if (mn_transfer(s,buf,n,writing,end)) goto fail;
        } else if (phase==2 && command==7) return (int)n;
        else goto fail;
    }
fail:
    mn_close(s);
    return -1;
}

// One monotonic deadline for an entire wait set. A caller must include only
// verified streams, and recheck any application leases before dispatch.
// Returns a bit mask, including EOF/error events for explicit cleanup.
static inline int mn_poll_streams(mn_stream *streams, unsigned count,
                                  uint32_t writes, int64_t end, uint32_t *ready) {
    struct pollfd fds[32];
    if (!streams || !ready || !count || count > 32) return -1;
    *ready = 0;
    for (unsigned i=0; i<count; i++) {
        uint32_t bit = UINT32_C(1) << i;
        if (streams[i].fd < 0) return -1;
        fds[i] = (struct pollfd){streams[i].fd, (writes & bit) ? POLLOUT : POLLIN, 0};
        if (!(writes & bit) && streams[i].tls && SSL_pending(streams[i].tls)>0)
            *ready |= bit;
    }
    for (;;) {
        int left = mn_left(end);
        if (left < 0) return -1;
        int n = poll(fds,count,*ready ? 0 : left);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return -1;
        for (unsigned i=0; i<count; i++)
            if (fds[i].revents) *ready |= UINT32_C(1) << i;
        return *ready ? 1 : 0;
    }
}

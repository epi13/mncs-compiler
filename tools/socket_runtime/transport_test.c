#include "policy.c"
#include "socket_runtime.h"
#include <assert.h>
#include <signal.h>
#include <sys/wait.h>

static mn_tls_grant grant(const char *cert,const char *key,const char *peer) {
    mn_tls_grant g={.ca="ca.crt",.cert=cert,.key=key};
    FILE *fp=fopen(peer,"r");
    assert(fp);
    X509 *x=PEM_read_X509(fp,NULL,NULL,NULL);
    unsigned int n=0;
    assert(x && X509_digest(x,EVP_sha256(),g.peer_sha256,&n)==1 && n==32);
    X509_free(x);
    fclose(fp);
    return g;
}

static void tls_test(int bad) {
    int listener=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);
    assert(listener>=0);
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
    socklen_t len=sizeof(addr);
    assert(!bind(listener,(struct sockaddr *)&addr,len));
    assert(!listen(listener,2) && !getsockname(listener,(struct sockaddr *)&addr,&len));
    mn_tls_grant server=grant("server.crt","server.key","client.crt");
    mn_tls_grant client=grant("client.crt","client.key","server.crt");
    if (bad==1) server.peer_sha256[0]^=1;
    if (bad==2) client.peer_sha256[0]^=1;
    if (bad==3) client.ca="other.crt";
    int64_t end=mn_now()+3000;
    mn_stream s;
    char buf[32]="frame";
    pid_t pid=fork();
    assert(pid>=0);
    if (!pid) {
        int rc=mn_accept(&s,listener,&server,end);
        if (bad==1 || bad==3) _exit(rc==0 ? 1:0);
        if (rc) _exit(2);
        int n=mn_frame(&s,buf,sizeof buf,0,end);
        if (bad==2) _exit(n<0 ? 0:3);
        assert(n==5 && !memcmp(buf,"frame",5));
        assert(mn_frame(&s,"ok",2,1,end)==2);
        mn_close(&s);
        _exit(0);
    }
    close(listener);
    int rc=mn_connect(&s,(struct sockaddr *)&addr,len,&client,end);
    if (bad==2 || bad==3) assert(rc<0);
    if (!bad) {
        assert(!rc && mn_frame(&s,buf,5,1,end)==5);
        assert(mn_frame(&s,buf,sizeof buf,0,end)==2 && !memcmp(buf,"ok",2));
    }
    if (!rc) mn_close(&s);
    int status;
    assert(waitpid(pid,&status,0)==pid && WIFEXITED(status) && WEXITSTATUS(status)==0);
}

int main(void) {
    signal(SIGPIPE,SIG_IGN);
    {
        int a[2],b[2];
        mn_stream streams[2];
        uint32_t mask;
        assert(!socketpair(AF_UNIX,SOCK_STREAM,0,a));
        assert(!socketpair(AF_UNIX,SOCK_STREAM,0,b));
        assert(!mn_attach(&streams[0],a[0],1,NULL,mn_now()+500));
        assert(!mn_attach(&streams[1],b[0],1,NULL,mn_now()+500));
        assert(mn_poll_streams(streams,2,0,mn_now()+10,&mask)==0 && !mask);
        assert(write(b[1],"x",1)==1);
        assert(mn_poll_streams(streams,2,0,mn_now()+500,&mask)==1 && mask==2);
        assert(mn_poll_streams(streams,33,0,mn_now()+500,&mask)<0);
        mn_close(&streams[0]); mn_close(&streams[1]);
        close(a[1]); close(b[1]);
    }
    for (int i=0;i<4;i++) tls_test(i);
    for (int i=0;i<5;i++) {
        int fd[2];
        assert(!socketpair(AF_UNIX,SOCK_STREAM,0,fd));
        mn_stream s;
        assert(!mn_attach(&s,fd[0],1,NULL,mn_now()+1000));
        uint32_t n=htonl(i==0 ? 0 : i==1 ? 4194305 : 5);
        assert(write(fd[1],&n,4)==4);
        if (i==2) close(fd[1]);
        if (i==4) assert(write(fd[1],"hello",5)==5);
        char buf[8];
        int rc=mn_frame(&s,buf,sizeof buf,0,mn_now()+50);
        if (i==4) assert(rc==5 && !memcmp(buf,"hello",5));
        else assert(rc<0 && s.fd==-1);
        mn_close(&s);
        if (i!=2) close(fd[1]);
    }
    puts("PASS UDS bounds, truncation, timeout, mTLS exchange, both pin failures, foreign CA");
}

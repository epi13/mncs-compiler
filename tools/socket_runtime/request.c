#include "policy.c"
#include "socket_runtime.h"
#include <signal.h>

// A single endpoint grant comes from the host, never from the frame.
// UNIX_PATH TIMEOUT_MS or IP TIMEOUT_MS PORT CA CERT KEY PEER_SHA256_HEX.
static int number(const char *text, int max) {
    if (!*text || strspn(text,"0123456789")!=strlen(text)) return -1;
    long n=strtol(text,NULL,10);
    return n>0 && n<=max ? (int)n : -1;
}
int main(int argc,char **argv) {
    if (argc!=3 && argc!=8) return 2;
    int ms=number(argv[2],120000);
    if (ms<0) return 2;
    union { struct sockaddr_un local; struct sockaddr_in ip; struct sockaddr_in6 ip6; } addr={0};
    socklen_t len;
    mn_tls_grant grant={0};
    if (argc==3) {
        if (argv[1][0]!='/' || strlen(argv[1])>=sizeof addr.local.sun_path) return 2;
        addr.local.sun_family=AF_UNIX;
        strcpy(addr.local.sun_path,argv[1]);
        len=sizeof addr.local;
    } else {
        int port=number(argv[3],65535);
        if (port<0 || strlen(argv[7])!=64 || strspn(argv[7],"0123456789abcdef")!=64) return 2;
        if (inet_pton(AF_INET,argv[1],&addr.ip.sin_addr)==1) {
            addr.ip.sin_family=AF_INET;
            addr.ip.sin_port=htons(port);
            len=sizeof addr.ip;
        } else if (inet_pton(AF_INET6,argv[1],&addr.ip6.sin6_addr)==1) {
            addr.ip6.sin6_family=AF_INET6;
            addr.ip6.sin6_port=htons(port);
            len=sizeof addr.ip6;
        } else return 2;
        grant.ca=argv[4]; grant.cert=argv[5]; grant.key=argv[6];
        for (int i=0; i<32; i++)
            if (sscanf(argv[7]+i*2,"%2hhx",&grant.peer_sha256[i])!=1) return 2;
    }
    signal(SIGPIPE,SIG_IGN);
    static unsigned char data[4194304];
    size_t n=fread(data,1,sizeof data,stdin);
    if (!n || getchar()!=EOF || ferror(stdin)) return 2;
    int64_t now=mn_now();
    if (now<0) return 3;
    int64_t end=now+ms;
    mn_stream s;
    if (mn_connect(&s,(struct sockaddr *)&addr,len,argc==3 ? NULL : &grant,end)) return 4;
    if (mn_frame(&s,data,(uint32_t)n,1,end)<0) return 5;
    int size=mn_frame(&s,data,sizeof data,0,end);
    mn_close(&s);
    if (size<0) return 6;
    return fwrite(data,1,(size_t)size,stdout)==(size_t)size && !fflush(stdout) ? 0 : 7;
}

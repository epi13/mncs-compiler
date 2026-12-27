#include "policy.c"
#include "socket_runtime.h"
#include <signal.h>

// Socket activation grants a single connected stream on fd 0. No bind,
// ambient address selection, file access by the handler or process reuse.
extern int mn_handle(const unsigned char *,size_t,unsigned char *,size_t,int64_t);

int main(int argc,char **argv) {
    if (argc!=3 && argc!=7) return 2;
    char *rest;
    long frames=strtol(argv[argc-1],&rest,10);
    if (*rest || frames<1 || frames>1024) return 2;
    char *endptr;
    long ms=strtol(argv[1],&endptr,10);
    if (*endptr || ms<1 || ms>120000) return 2;
    mn_tls_grant grant={0};
    if (argc==7) {
        grant.ca=argv[2]; grant.cert=argv[3]; grant.key=argv[4];
        if (strlen(argv[5])!=64 || strspn(argv[5],"0123456789abcdef")!=64) return 2;
        for (int i=0; i<32; i++)
            if (sscanf(argv[5]+i*2,"%2hhx",&grant.peer_sha256[i])!=1) return 2;
    }
    signal(SIGPIPE,SIG_IGN);
    int64_t now=mn_now();
    if (now<0) return 3;
    int64_t end=now+ms;
    mn_stream s;
    if (mn_attach(&s,STDIN_FILENO,1,argc==7 ? &grant : NULL,end)) return 4;
    static unsigned char input[4194304];
    static unsigned char output[4194304];
    for (long i=0; i<frames; ++i) {
        int64_t deadline=i==0 ? end : mn_now()+ms;
        int n=mn_frame(&s,input,sizeof input,0,deadline);
        if (n<0) return 5;
        int count=mn_handle(input,(size_t)n,output,sizeof output,deadline);
        if (count<=0 || mn_frame(&s,output,(uint32_t)count,1,deadline)!=count) {
            mn_close(&s);
            return 6;
        }
    }
    mn_close(&s);
    return 0;
}

// Linux provider for Gen-10 transactional actors. The trusted build embeds the
// schema and reducer. No SQL or path can be supplied by a socket peer.
#include "policy.c"
#include "socket_runtime.h"
#include "schema.h"
#include <json-c/json.h>
#include <sqlite3.h>
#include <pthread.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <stdatomic.h>
#include <signal.h>
#include <openssl/rand.h>
#include <glib.h>
#include <strings.h>
#include <ctype.h>

extern uint64_t reduce6(uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t);
static sqlite3 *db;
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static atomic_int active;
static atomic_ulong serial=1;
static const char *names[256];
static unsigned char pins[256][32];
static int peers;
static mn_tls_grant tls;
static void die(const char *what) { perror(what); exit(1); }
static const char *field(json_object *o,const char *k){
    json_object *v=json_object_object_get(o,k);
    return json_object_is_type(v,json_type_string)?json_object_get_string(v):NULL;
}
static int unhex(const char *s,unsigned char *out){
    if(!s||strlen(s)!=64||strspn(s,"0123456789abcdef")!=64)return -1;
    for(int i=0;i<32;i++) if(sscanf(s+2*i,"%2hhx",out+i)!=1)return -1;
    return 0;
}
static int compare_keys(const void *a,const void *b){return strcmp(*(const char *const *)a,*(const char *const *)b);}
static void canonical(sqlite3_str *buf,json_object *o){
    if(json_object_is_type(o,json_type_object)){
        int n=json_object_object_length(o),i=0;
        const char **keys=calloc(n+1,sizeof(*keys));
        if(!keys)die("keys");
        json_object_object_foreach(o,k,v){(void)v; keys[i++]=k;}
        qsort(keys,n,sizeof(*keys),compare_keys);
        sqlite3_str_appendall(buf,"{");
        for(i=0;i<n;i++){
            if(i)sqlite3_str_appendall(buf,",");
            json_object *key=json_object_new_string(keys[i]);
            canonical(buf,key); json_object_put(key);
            sqlite3_str_appendall(buf,":");
            canonical(buf,json_object_object_get(o,keys[i]));
        }
        free(keys);sqlite3_str_appendall(buf,"}");
    }else if(json_object_is_type(o,json_type_array)){
        sqlite3_str_appendall(buf,"[");
        for(size_t i=0;i<json_object_array_length(o);i++){
            if(i)sqlite3_str_appendall(buf,",");
            canonical(buf,json_object_array_get_idx(o,i));
        }
        sqlite3_str_appendall(buf,"]");
    }else sqlite3_str_appendall(buf,o?json_object_to_json_string_ext(o,JSON_C_TO_STRING_PLAIN|JSON_C_TO_STRING_NOSLASHESCAPE):"null");
}
static char *encode(const char *text){
    if(!text)return NULL;
    json_tokener *tok=json_tokener_new_ex(64);
    if(!tok)return NULL;
    json_tokener_set_flags(tok,JSON_TOKENER_STRICT|JSON_TOKENER_VALIDATE_UTF8);
    json_object *v=json_tokener_parse_ex(tok,text,-1);
    int ok=json_tokener_get_error(tok)==json_tokener_success;
    json_tokener_free(tok);
    if(!ok || !v){json_object_put(v);return NULL;}
    sqlite3_str *buf=sqlite3_str_new(NULL);
    canonical(buf,v);json_object_put(v);return sqlite3_str_finish(buf);
}
// Convert an instant to a local weekday and minute without changing process TZ.
static void local_minute(sqlite3_context *ctx,int n,sqlite3_value **v){
    (void)n;
    const char *zone=(const char *)sqlite3_value_text(v[0]);
    if(!zone || strlen(zone)>96 || zone[0]=='/' || strstr(zone,"..") ||
       sqlite3_value_type(v[1])!=SQLITE_INTEGER)return;
    GTimeZone *tz=g_time_zone_new_identifier(zone);
    if(!tz)return;
    GDateTime *utc=g_date_time_new_from_unix_utc(sqlite3_value_int64(v[1]));
    GDateTime *local=utc?g_date_time_to_timezone(utc,tz):NULL;
    if(local){
        sqlite3_result_int(ctx,(g_date_time_get_day_of_week(local)-1)*1440+
            g_date_time_get_hour(local)*60+g_date_time_get_minute(local));
        g_date_time_unref(local);
    }
    if(utc)g_date_time_unref(utc);
    g_time_zone_unref(tz);
}
static void random_token(sqlite3_context *ctx,int n,sqlite3_value **v){
    (void)n;(void)v;
    unsigned char bytes[32];char buf[65];
    if(RAND_bytes(bytes,sizeof bytes)!=1){sqlite3_result_error(ctx,"entropy unavailable",-1);return;}
    for(int i=0;i<32;i++)snprintf(buf+i*2,3,"%02x",bytes[i]);
    sqlite3_result_text(ctx,buf,64,SQLITE_TRANSIENT);
}
static void public_key(sqlite3_context *ctx,int n,sqlite3_value **v){
    (void)n;
    const char *pem=(const char *)sqlite3_value_text(v[0]);
    int len=sqlite3_value_bytes(v[0]);
    if(!pem || len>16384 || len<40 || strncmp(pem,"-----BEGIN PUBLIC KEY-----",26))return;
    BIO *bio=BIO_new_mem_buf(pem,len);
    EVP_PKEY *key=bio?PEM_read_bio_PUBKEY(bio,NULL,NULL,NULL):NULL;
    BIO *out=BIO_new(BIO_s_mem());
    if(key && out && PEM_write_bio_PUBKEY(out,key)){
        char *data=NULL;long size=BIO_get_mem_data(out,&data);
        if(size==len && !memcmp(data,pem,len))sqlite3_result_int(ctx,1);
    }
    BIO_free(out);EVP_PKEY_free(key);BIO_free(bio);
}
static void scalar(sqlite3_context *ctx,int n,sqlite3_value **v){
    const char *op=sqlite3_user_data(ctx);
    if(!strcmp(op,"step6")){
        uint64_t a[6];
        for(int i=0;i<6;i++){
            if(sqlite3_value_type(v[i])!=SQLITE_INTEGER||sqlite3_value_int64(v[i])<0){sqlite3_result_int(ctx,0);return;}
            a[i]=sqlite3_value_int64(v[i]);
        }
        sqlite3_result_int64(ctx,reduce6(a[0],a[1],a[2],a[3],a[4],a[5]));return;
    }
    (void)n;
    if(sqlite3_value_type(v[0])==SQLITE_NULL)return;
    const unsigned char *s=sqlite3_value_text(v[0]);
    int len=sqlite3_value_bytes(v[0]);
    if(!s)return;
    if(!strcmp(op,"canon")){
        char *out=encode((const char *)s);
        if(!out)sqlite3_result_error(ctx,"invalid structured input",-1);
        else sqlite3_result_text(ctx,out,-1,sqlite3_free);
    }else if(!strcmp(op,"debase")){
        if(len<=0||len>90000||len%4){sqlite3_result_error(ctx,"invalid encoding length",-1);return;}
        unsigned char *b=sqlite3_malloc(len),*t=sqlite3_malloc(len+4);
        if(!b||!t)die("memory");
        int size=EVP_DecodeBlock(b,s,len);
        if(s[len-1]=='=')size--;
        if(s[len-2]=='=')size--;
        if(size<=0||EVP_EncodeBlock(t,b,size)!=len||memcmp(s,t,len)){
            sqlite3_free(b);sqlite3_result_error(ctx,"invalid base64",-1);
        }else sqlite3_result_blob(ctx,b,size,sqlite3_free);
        sqlite3_free(t);
    }else{
        unsigned char hash[32];char hex[72]="sha256:";
        SHA256(s,len,hash);
        for(int i=0;i<32;i++)snprintf(hex+7+2*i,3,"%02x",hash[i]);
        sqlite3_result_text(ctx,hex,71,SQLITE_TRANSIENT);
    }
}
static void sql(const char *q){
    if(sqlite3_exec(db,q,NULL,NULL,NULL)!=SQLITE_OK){fprintf(stderr,"database: %s\n",sqlite3_errmsg(db));exit(1);}
}
static sqlite3_stmt *insert,*readout;
// One serialized commit per event. Nothing escapes to a peer before COMMIT.
static char *event(int kind,const char *peer,int64_t link,const char *body,int *wait){
    pthread_mutex_lock(&lock);
    char *reply=NULL;
    if(wait)*wait=0;
    if(sqlite3_exec(db,"BEGIN IMMEDIATE; DELETE FROM output; DELETE FROM input;",NULL,NULL,NULL)!=SQLITE_OK)goto bad;
    sqlite3_bind_int(insert,1,kind);
    sqlite3_bind_text(insert,2,peer,-1,SQLITE_TRANSIENT);
    sqlite3_bind_int64(insert,3,link);
    sqlite3_bind_text(insert,4,body,-1,SQLITE_TRANSIENT);
    if(sqlite3_step(insert)!=SQLITE_DONE)goto bad;
    sqlite3_reset(insert);
    int rc=sqlite3_step(readout);
    if(rc==SQLITE_ROW){
        const char *s=(const char *)sqlite3_column_text(readout,0);
        if(s && !(reply=encode(s)))goto bad;
        if(wait)*wait=sqlite3_column_int(readout,1);
    }else if(rc!=SQLITE_DONE)goto bad;
    sqlite3_reset(readout);
    if(sqlite3_exec(db,"DELETE FROM input; DELETE FROM output; COMMIT",NULL,NULL,NULL)!=SQLITE_OK)goto bad;
    pthread_mutex_unlock(&lock);return reply;
bad:;
    int code=sqlite3_extended_errcode(db);
    int primary=code & 0xff;
    fprintf(stderr,"event %d refused: %.160s (sqlite=%d errno=%d)\n",
            kind,sqlite3_errmsg(db),code,sqlite3_system_errno(db));
    // A failed disconnect can leave a committed link or command without
    // its transport. Only boot recovery may reconcile uncertain dispatches.
    // Ordinary admission refusals must never let a peer restart the actor.
    int recover=kind==5 || kind==8 || primary==SQLITE_IOERR ||
        primary==SQLITE_FULL || primary==SQLITE_READONLY ||
        primary==SQLITE_CORRUPT || primary==SQLITE_NOTADB;
    sqlite3_reset(insert);sqlite3_reset(readout);
    if(!sqlite3_get_autocommit(db) &&
       sqlite3_exec(db,"ROLLBACK",NULL,NULL,NULL)!=SQLITE_OK)recover=1;
    if(recover){
        fprintf(stderr,"storage or disconnect failure; restarting for durable recovery\n");
        _Exit(EXIT_FAILURE);
    }
    pthread_mutex_unlock(&lock);sqlite3_free(reply);return NULL;
}
static int receive_doc(mn_stream *s,char *buf,int ms){
    int n=mn_frame(s,buf,4194304,0,mn_now()+ms);
    if(n<=0||memchr(buf,0,n))return 0;
    buf[n]=0;
    char *canonical_text=encode(buf);
    int ok=canonical_text && !strcmp(buf,canonical_text);
    if(!ok)fprintf(stderr,"canonical mismatch: %d bytes, at %.30s\n",n,canonical_text?"noncanonical":"parse");
    sqlite3_free(canonical_text);
    return ok;
}
typedef struct {int fd,role;} accepted;
// This callback runs only after OpenSSL has verified the peer chain.
static int approved_key(X509 *cert,void *out){
    BIO *bio=BIO_new(BIO_s_mem());
    if(!bio)return 0;
    int ok=0;
    if(PEM_write_bio_PUBKEY(bio,X509_get0_pubkey(cert))){
        char *pem=NULL;long size=BIO_get_mem_data(bio,&pem);
        json_object *obj=json_object_new_string_len(pem,size);
        char *reply=event(10,"",0,json_object_to_json_string(obj),NULL);
        json_object_put(obj);
        if(reply){
            json_object *doc=json_tokener_parse(reply);
            const char *name=doc?field(doc,"name"):NULL;
            if(name && strlen(name)>0 && strlen(name)<=128){strcpy(out,name);ok=1;}
            json_object_put(doc);sqlite3_free(reply);
        }
    }
    BIO_free(bio);return ok;
}
static void *session(void *p){
    accepted a=*(accepted *)p;free(p);
    int64_t link=atomic_fetch_add(&serial,1);
    mn_stream s={-1,NULL};size_t idx=0;
    int net=a.role==3;
    char online[129]={0};
    if(mn_attach_authorized(&s,a.fd,1,&pins[0][0],peers,&idx,net?&tls:NULL,
                            mn_now()+5000,net?approved_key:NULL,online))goto done;
    const char *peer=online[0]?online:net?names[idx]:"";
    char *buf=malloc(4194305);
    if(!buf)goto done;
    int kind=a.role;
    while(receive_doc(&s,buf,net?120000:5000)){
        int wait=0;
        char *reply=event(kind,peer,link,buf,&wait);
        if(!net && wait && reply){
            char *ticket=reply;reply=NULL;
            int64_t end=mn_now()+119000;
            while(wait && mn_now()<end){
                sqlite3_free(reply);usleep(100000);
                reply=event(9,"",link,ticket,&wait);
            }
            sqlite3_free(ticket);
            if(wait){sqlite3_free(reply);break;}
        }
        if(!reply)break;
        int rc=mn_frame(&s,reply,strlen(reply),1,mn_now()+5000);
        sqlite3_free(reply);
        if(rc<0||!net)break;
        kind=4;
    }
    if(net)sqlite3_free(event(5,peer,link,"{}",NULL));
    free(buf);
done:
    mn_close(&s);atomic_fetch_sub(&active,1);return NULL;
}
static void *direct(void *p){
    json_object *g=p;
    const char *peer=field(g,"name");
    mn_tls_grant grant={.ca=field(g,"ca"),.cert=field(g,"cert"),.key=field(g,"key")};
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_port=htons(json_object_get_int(json_object_object_get(g,"port")))};
    if(!field(g,"address")||inet_pton(AF_INET,field(g,"address"),&addr.sin_addr)!=1||
       unhex(field(g,"direct_pin"),grant.peer_sha256))die("direct grant");
    char *buf=malloc(4194305);
    if(!buf)die("buffer");
    for(;;){
        char *cmd=event(6,peer,0,"{}",NULL);
        if(!cmd){usleep(500000);continue;}
        mn_stream s={-1,NULL};
        int ok=!mn_connect(&s,(struct sockaddr *)&addr,sizeof(addr),&grant,mn_now()+10000) &&
               mn_frame(&s,cmd,strlen(cmd),1,mn_now()+5000)>0 && receive_doc(&s,buf,120000);
        if(!ok)fprintf(stderr,"direct transport %s: %s (%s)\n",peer,strerror(errno),ERR_reason_error_string(ERR_peek_last_error()));
        mn_close(&s);sqlite3_free(cmd);
        char *ack=ok?event(7,peer,0,buf,NULL):NULL;
        if(!ack){ok=0;sqlite3_free(event(8,peer,0,"{}",NULL));}
        sqlite3_free(ack);
        if(!ok)sleep(3);
    }
    return NULL;
}
static int local_listener(const char *path){
    struct sockaddr_un a={.sun_family=AF_UNIX};
    if(!path||strlen(path)>=sizeof a.sun_path)die("endpoint");
    strcpy(a.sun_path,path);
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    struct stat st;
    if(!lstat(path,&st)){
        if(!S_ISSOCK(st.st_mode)||st.st_uid!=geteuid())die("unsafe existing endpoint");
        int probe=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
        if(probe<0||!connect(probe,(void *)&a,sizeof a)||errno!=ECONNREFUSED)die("endpoint in use");
        close(probe);
        if(unlink(path))die("stale endpoint");
    }
    if(fd<0||bind(fd,(void *)&a,sizeof a)||chmod(path,0600)||listen(fd,32))die("local listen");
    return fd;
}
int main(int argc,char **argv){
    if(argc!=3)return 2;
    umask(0077);signal(SIGPIPE,SIG_IGN);
    struct stat st;
    if(lstat(argv[1],&st)||!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&0022)||chdir(argv[1]))die("state");
    int owner=open("native.owner",O_CREAT|O_RDWR|O_NOFOLLOW,0600);
    if(owner<0||flock(owner,LOCK_EX|LOCK_NB))die("owner");
    if(lstat(argv[2],&st)||!S_ISREG(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&0077))die("grants");
    json_object *cfg=json_object_from_file(argv[2]);
    if(!cfg)die("configuration");
    json_object *workers=json_object_object_get(cfg,"workers");
    size_t count=json_object_array_length(workers);
    if(count>256)return 2;
    for(size_t i=0;i<count;i++){
        json_object *g=json_object_array_get_idx(workers,i);
        if(!field(g,"name"))return 2;
        if(field(g,"pin")){
            if(unhex(field(g,"pin"),pins[peers]))return 2;
            names[peers++]=field(g,"name");
        }
    }
    if(sqlite3_open_v2("native.sqlite",&db,SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE|SQLITE_OPEN_NOFOLLOW,NULL))die("database");
    sqlite3_limit(db,SQLITE_LIMIT_LENGTH,100*1024*1024);
    sqlite3_busy_timeout(db,3000);
    const char *ops[]={"canon","digest","debase","step6"};
    for(int i=0;i<4;i++)if(sqlite3_create_function(db,ops[i],i==3?6:1,SQLITE_UTF8|SQLITE_DETERMINISTIC|SQLITE_INNOCUOUS,(void *)ops[i],scalar,NULL,NULL))die("function");
    sql("PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON; PRAGMA trusted_schema=OFF;");
    int flags=SQLITE_UTF8|SQLITE_INNOCUOUS;
    if(sqlite3_create_function(db,"random_token",0,flags,NULL,random_token,NULL,NULL) ||
       sqlite3_create_function(db,"public_key",1,flags,NULL,public_key,NULL,NULL) ||
       sqlite3_create_function(db,"local_minute",2,flags,NULL,local_minute,NULL,NULL))die("provider");
    sql(schema);
    if(sqlite3_prepare_v2(db,"INSERT INTO input VALUES(?,?,?,?)",-1,&insert,NULL)||
       sqlite3_prepare_v2(db,"SELECT body,wait FROM output",-1,&readout,NULL))die("prepare");
    char *ready=event(0,"",0,json_object_to_json_string_ext(cfg,JSON_C_TO_STRING_PLAIN),NULL);
    if(!ready)return 3;
    sqlite3_free(ready);
    struct pollfd listeners[3]={{local_listener("controller.sock"),POLLIN,0},{local_listener("controller-admin.sock"),POLLIN,0},{-1,POLLIN,0}};
    if(peers || field(cfg,"ca")){
        tls.ca=field(cfg,"ca");tls.cert=field(cfg,"cert");tls.key=field(cfg,"key");
        if(!tls.ca||!tls.cert||!tls.key)return 2;
        int port=json_object_get_int(json_object_object_get(cfg,"port"));
        struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(port)};
        if(port<1||port>65535||!field(cfg,"address")||inet_pton(AF_INET,field(cfg,"address"),&a.sin_addr)!=1)return 2;
        int fd=socket(AF_INET,SOCK_STREAM|SOCK_CLOEXEC,0),one=1;
        if(fd<0||setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one)||bind(fd,(void *)&a,sizeof a)||listen(fd,32))die("network listen");
        listeners[2].fd=fd;
    }
    for(size_t i=0;i<count;i++){
        json_object *g=json_object_array_get_idx(workers,i);
        if(field(g,"direct_pin")){
            pthread_t t;if(pthread_create(&t,NULL,direct,g))die("direct thread");pthread_detach(t);
        }
    }
    fprintf(stderr,"native actor ready with %zu endpoint grants\n",count);
    for(;;){
        if(poll(listeners,3,1000)<0 && errno!=EINTR)die("poll");
        for(int i=0;i<3;i++)if(listeners[i].revents&POLLIN){
            int fd=accept4(listeners[i].fd,NULL,NULL,SOCK_CLOEXEC);
            if(fd<0)continue;
            if(atomic_load(&active)>=32){close(fd);continue;}
            accepted *a=malloc(sizeof *a);if(!a)die("allocation");
            *a=(accepted){fd,i+1};pthread_t t;atomic_fetch_add(&active,1);
            if(pthread_create(&t,NULL,session,a)){close(fd);free(a);atomic_fetch_sub(&active,1);}
            else pthread_detach(t);
        }
    }
}

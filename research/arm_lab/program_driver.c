/* Test-only POSIX adapter for QAQLeonard's pinned v2.1 program worker.
 * Only self-made regular files; mount/euid/stat layout are simulated.
 * No real mount syscall, device nodes, camera memory, USB or firmware input. */
#define _POSIX_C_SOURCE 200809L
#define _DARWIN_C_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>
#define LAB_CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr,"lab check failed at line %d: %s\n",__LINE__,#expr); \
    exit(EXIT_FAILURE); } } while (0)
#include "installer.c"

enum { AP=1, CP, REQUEST, MOUNTS, RESULT };
enum { CHECK, INSTALL, ROUNDTRIP_RESTORE, RESTORE, BAD_HASH, BAD_SIZE,
    BAD_REQUEST, NON_ROOT, INODE_CHANGED, REMOUNT_RW_ERROR, REOPEN_HASH_CHANGED,
    PARTIAL_WRITE_ERROR, ROLLBACK_ERROR, READBACK_ERROR, FSYNC_ERROR,
    REMOUNT_RO_ERROR, CLEANUP_ERROR, REPORT_OPEN_ERROR, SHORT_WRITES,
    WRITE_EINTR_THREE, WRITE_EINTR_FOUR, REPORT_PARTIAL_ERROR, REPORT_EINTR_FOUR,
    CASE_COUNT };
static const char *case_names[]={"check","install","roundtrip-restore","restore",
    "source-hash-mismatch","source-size-mismatch","invalid-request","non-root",
    "inode-changed","remount-rw-error","reopen-hash-changed","partial-write-error",
    "rollback-error","readback-error","program-fsync-error","remount-ro-error",
    "cleanup-error","report-open-error","short-writes","write-eintr-three",
    "write-eintr-four","partial-report-error","report-eintr-four"};
static int fault,kinds[1024],writable[1024],fake_ro=1;
static unsigned write_calls,report_calls,rw_calls,ro_calls,write_bytes,rollback_bytes;
static int trace[128];static unsigned trace_count;
static const char *local_names[]={"", "ap", "cp", "request", "mounts", "result"};
static i64 failure(ssize_t n){return n<0?-errno:n;}
static void put(const char *name,const void *data,size_t n) {
    int f=open(name,O_CREAT|O_EXCL|O_WRONLY,0600);LAB_CHECK(f>=0);
    LAB_CHECK(write(f,data,n)==(ssize_t)n);LAB_CHECK(!close(f));
}
static void mount_file(void) {
    int f=open("mounts",O_WRONLY|O_CREAT|O_TRUNC,0600);LAB_CHECK(f>=0);
    const char *value=fake_ro?"/dev/nflasha15 /usr ext2 ro,relatime 0 0\n":"/dev/nflasha15 /usr ext2 rw,relatime 0 0\n";
    size_t n=strlen(value);LAB_CHECK(write(f,value,n)==(ssize_t)n);LAB_CHECK(!close(f));
}
static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {
    LAB_CHECK(!e&&!f);
    if(no==175){LAB_CHECK(!a&&!b&&!c&&!d);return fault==NON_ROOT?1:0;}
    if(no==172){LAB_CHECK(!a&&!b&&!c&&!d);return getpid();}
    if(no==35){
        LAB_CHECK(a==-100&&!c&&!d&&!strcmp((const char*)b,"/tmp/jiritsu/libJit.so"));
        return fault==CLEANUP_ERROR?-13:failure(unlink("trigger"));
    }
    if(no==40){
        LAB_CHECK(!a&&!c&&!strcmp((const char*)b,"/usr")&&(d==0xc30||d==0xc31));
        if(d==0xc30){rw_calls++;if(fault==REMOUNT_RW_ERROR)return -13;fake_ro=0;}
        else {ro_calls++;if(fault==REMOUNT_RO_ERROR)return -30;fake_ro=1;}
        mount_file();return 0;
    }
    if(no==56){
        LAB_CHECK(a==-100&&d==0644);const char *p=(const char*)b;int kind=0;
        if(!strcmp(p,"/usr/lib/appFw.so"))kind=AP;
        else if(!strcmp(p,"/cp/cpapp-b.bin"))kind=CP;
        else if(!strcmp(p,"/tmp/jiritsu/a7c2.install.request"))kind=REQUEST;
        else if(!strcmp(p,"/proc/mounts"))kind=MOUNTS;
        else if(!strcmp(p,"/tmp/jiritsu/a7c2.install.result"))kind=RESULT;
        LAB_CHECK(kind);
        LAB_CHECK(kind<=CP?(c==0||c==2):(c==(kind==RESULT?0x241:0)));
        if(kind==RESULT&&fault==REPORT_OPEN_ERROR)return -13;
        if(c==2)LAB_CHECK(!fake_ro);
        int out=open(local_names[kind],c==0?O_RDONLY:c==2?O_RDWR:O_WRONLY|O_CREAT|O_TRUNC,0600);
        if(out<0)return -errno;
        LAB_CHECK(out<1024&&!kinds[out]);kinds[out]=kind;writable[out]=c!=0;
        if(kind==AP&&c==2&&fault==REOPEN_HASH_CHANGED){u8 value=9;LAB_CHECK(pwrite(out,&value,1,10)==1);}
        return out;
    }
    LAB_CHECK(a>=0&&a<1024&&kinds[a]);int out=(int)a,kind=kinds[out];
    if(no==57){LAB_CHECK(!b&&!c&&!d);kinds[out]=writable[out]=0;return failure(close(out));}
    if(no==80){
        LAB_CHECK(!c&&!d&&kind<=CP);struct stat st;LAB_CHECK(!fstat(out,&st));
        struct Stat *target=(struct Stat*)b;memset(target,0,sizeof(*target));
        target->dev=st.st_dev;target->ino=st.st_ino;target->mode=st.st_mode;target->size=st.st_size;
        if(fault==INODE_CHANGED&&writable[out])target->ino++;
        return 0;
    }
    if(no==82){
        LAB_CHECK(!b&&!c&&!d);
        if(fault==FSYNC_ERROR&&kind<=CP&&r.phase==4)return -5;
        return failure(fsync(out));
    }
    if(no==63){LAB_CHECK(kind==MOUNTS&&!d&&c>0&&c<=8192);return failure(read(out,(void*)b,(size_t)c));}
    if(no==67){
        LAB_CHECK((kind<=CP||kind==REQUEST)&&c>0&&c<=65536&&d>=0&&d+c<=65537);
        i64 n=failure(pread(out,(void*)b,(size_t)c,(off_t)d));
        if(fault==READBACK_ERROR&&r.phase==4&&kind==CP&&n>0)((u8*)b)[0]^=1;
        return n;
    }
    if(no==68){
        LAB_CHECK(kind<=CP&&writable[out]&&!fake_ro&&c>0&&c<=16&&d>=64&&d+c<=80);
        LAB_CHECK(trace_count<128);trace[trace_count++]=(r.phase==6?-1:1)*kind;write_calls++;
        if((fault==PARTIAL_WRITE_ERROR||fault==ROLLBACK_ERROR)&&r.phase==4&&write_calls==2)return -5;
        if(fault==ROLLBACK_ERROR&&r.phase==6)return -5;
        if(fault==WRITE_EINTR_THREE&&r.phase==4&&write_calls<=3)return -4;
        if(fault==WRITE_EINTR_FOUR&&r.phase==4&&write_calls<=4)return -4;
        size_t n=(size_t)c;
        if((fault==PARTIAL_WRITE_ERROR||fault==ROLLBACK_ERROR)&&r.phase==4&&write_calls==1&&n>7)n=7;
        if(fault==SHORT_WRITES&&n>7)n=7;
        i64 count=failure(pwrite(out,(void*)b,n,(off_t)d));
        if(count>0){if(r.phase==6)rollback_bytes+=(unsigned)count;else write_bytes+=(unsigned)count;}
        return count;
    }
    LAB_CHECK(no==64&&kind==RESULT&&c>0&&c<=240&&d>=0&&d+c<=240);
    report_calls++;size_t n=(size_t)c;
    if(fault==REPORT_EINTR_FOUR)return -4;
    if(fault==REPORT_PARTIAL_ERROR){if(report_calls>1)return -5;if(n>7)n=7;}
    if(fault==SHORT_WRITES&&n>7)n=7;
    return failure(write(out,(void*)b,n));
}
static void seed(unsigned mode) {
    u8 data[256];
    for(unsigned chip=0;chip<2;chip++){
        memset(data,chip?0x43:0x41,sizeof(data));memset(data+64,mode==2?2:1,16);
        if(fault==BAD_HASH&&chip==0)data[10]=9;
        put(local_names[chip+1],data,fault==BAD_SIZE&&chip==0?255:256);
    }
}
static void hex_file(const char *name) {
    int f=open(name,O_RDONLY);
    if(f<0){LAB_CHECK(errno==ENOENT);printf("null");return;}
    u8 data[1024];ssize_t n=read(f,data,sizeof(data));LAB_CHECK(n>=0&&n<(ssize_t)sizeof(data));
    LAB_CHECK(!close(f));putchar('"');for(ssize_t i=0;i<n;i++)printf("%02x",data[i]);putchar('"');
}
static void clean(void) {
    for(unsigned i=1;i<=RESULT;i++)LAB_CHECK(!unlink(local_names[i])||errno==ENOENT);
    LAB_CHECK(!unlink("trigger")||errno==ENOENT);
}
int main(void) {
    _Static_assert(sizeof(struct Report)==240,"program report ABI");
    _Static_assert(__builtin_offsetof(struct Report,before_hash)==112,"before hash ABI");
    _Static_assert(__builtin_offsetof(struct Report,after_hash)==176,"after hash ABI");
    struct utsname system;LAB_CHECK(!uname(&system));
#if defined(__aarch64__) || defined(__arm64__)
    const char *architecture="aarch64";
#else
    const char *architecture="other";
#endif
    char directory[]="/tmp/a7c2-program-lab-XXXXXX";int original=open(".",O_RDONLY);LAB_CHECK(original>=0);
    LAB_CHECK(mkdtemp(directory));LAB_CHECK(!chmod(directory,0700));LAB_CHECK(!chdir(directory));
    printf("{\"schema\":\"a7c2-native-program-lab/1\",\"system\":\"%s\",\"machine\":\"%s\",\"architecture\":\"%s\",\"cases\":[",system.sysname,system.machine,architecture);
    for(fault=0;fault<CASE_COUNT;fault++){
        unsigned mode=fault==CHECK?0:(fault==RESTORE||fault==ROUNDTRIP_RESTORE)?2:1;
        if(fault!=ROUNDTRIP_RESTORE)seed(mode);
        struct stat before[2],after[2];LAB_CHECK(!stat("ap",&before[0])&&!stat("cp",&before[1]));
        memset(&r,0,sizeof(r));memset(&req,0,sizeof(req));memset(initial,0,sizeof(initial));
        fd[0]=fd[1]=-1;mounted_rw=0;fake_ro=1;
        write_calls=report_calls=rw_calls=ro_calls=write_bytes=rollback_bytes=trace_count=0;
        struct Request request={{'A','7','I','N','S','0','0','1'},mode,0};
        if(fault==BAD_REQUEST)request.reserved=1;
        put("request",&request,sizeof(request));put("trigger","OWN",3);mount_file();
        run_program();
        for(unsigned i=0;i<1024;i++)LAB_CHECK(!kinds[i]);
        LAB_CHECK(!stat("ap",&after[0])&&!stat("cp",&after[1]));
        int same_inode=before[0].st_ino==after[0].st_ino&&before[1].st_ino==after[1].st_ino;
        if(fault)putchar(',');
        printf("{\"name\":\"%s\",\"mode\":%u,\"native_status\":%ld,\"rollback\":%ld,\"phase\":%u,\"writes\":%u,\"cleanup\":%ld,\"readonly\":%ld,\"program_write_calls\":%u,\"report_write_calls\":%u,\"written_bytes\":%u,\"rollback_bytes\":%u,\"rw_calls\":%u,\"ro_calls\":%u,\"mount_readonly\":%s,\"inodes_preserved\":%s,\"write_trace\":[",case_names[fault],mode,r.status,r.rollback,r.phase,r.writes,r.cleanup,r.readonly,write_calls,report_calls,write_bytes,rollback_bytes,rw_calls,ro_calls,fake_ro?"true":"false",same_inode?"true":"false");
        for(unsigned i=0;i<trace_count;i++)printf("%s%d",i?",":"",trace[i]);
        printf("],\"report_hex\":");hex_file("result");printf(",\"ap_hex\":");hex_file("ap");printf(",\"cp_hex\":");hex_file("cp");putchar('}');
        if(fault==INSTALL){for(unsigned i=REQUEST;i<=RESULT;i++)LAB_CHECK(!unlink(local_names[i]));}
        else clean();
    }
    printf("]}\n");LAB_CHECK(!fchdir(original));LAB_CHECK(!close(original));LAB_CHECK(!rmdir(directory));return 0;
}

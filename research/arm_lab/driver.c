/* Test-only POSIX syscall adapter for the pinned QAQLeonard probe and local
 * observer body. All camera paths resolve to newly created synthetic files.
 * No camera, device nodes, firmware inputs, mounts or real process memory.
 * MIT upstream attribution remains in the original probe and repository. */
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

/* Fixture I/O and adapter boundaries must run even when the compiler defines
 * NDEBUG (including optimized Zig builds). Evaluate each expression once. */
#define LAB_CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr,"lab check failed at line %d: %s\n",__LINE__,#expr); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

#include "observer.c"

enum { MEM=1, MAPS, MOUNTS, CMDLINE, PROBE, RESULT };
static int fault, fd_kind[1024], current_reads, array_reads, result_writes;
static const u64 memory_base=0x10000000UL;
static const char *case_names[]={
    "success", "mem-open-error", "guard-mismatch", "guard-short-read",
    "current-changed", "array-changed", "non-st", "non-root",
    "maps-read-error", "array-read-error", "report-open-error",
    "short-report-writes", "report-eintr-three", "report-eintr-four",
    "report-zero-write", "partial-report-error", "probe-unlink-error"
};

static i64 failure(long result) {return result<0?-errno:result;}
static const char *local_path(const char *path,int *kind) {
    if(!strcmp(path,"/proc/self/mem")){*kind=MEM;return "memory";}
    if(!strcmp(path,"/proc/self/maps")){*kind=MAPS;return "maps";}
    if(!strcmp(path,"/proc/mounts")){*kind=MOUNTS;return "mounts";}
    if(!strcmp(path,"/proc/self/cmdline")){*kind=CMDLINE;return "cmdline";}
    if(!strcmp(path,"/tmp/jiritsu/a7c2.probe.result")){*kind=PROBE;return "probe";}
    if(!strcmp(path,"/tmp/jiritsu/a7c2.runtime.result")){*kind=RESULT;return "result";}
    LAB_CHECK(!"unexpected native path");return NULL;
}

/* Same AArch64 syscall argument contract; POSIX calls stay inside the private
 * synthetic directory. Identity, mappings and fault responses are simulated. */
static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {
    LAB_CHECK(!e && !f);
    if(no==175)return fault==7?1:0; /* Synthetic probe privilege, not host uid. */
    if(no==172)return getpid();
    if(no==35){
        LAB_CHECK(a==-100 && !c && !d && !strcmp((const char*)b,"/tmp/jiritsu/libJit.so"));
        return fault==16?-13:failure(unlink("trigger"));
    }
    if(no==56){
        LAB_CHECK(a==-100 && d==0644 && (c==0 || c==0x241));
        int kind=0;const char *path=local_path((const char*)b,&kind);
        LAB_CHECK((kind==PROBE || kind==RESULT)==(c==0x241));
        if((fault==1 && kind==MEM)||(fault==10 && kind==RESULT))return -13;
        int fd=open(path,c==0?O_RDONLY:(O_WRONLY|O_CREAT|O_TRUNC),0600);
        if(fd<0)return -errno;
        LAB_CHECK(fd<1024);fd_kind[fd]=kind;return fd;
    }
    LAB_CHECK(a>=0 && a<1024 && fd_kind[a]);
    int fd=(int)a,kind=fd_kind[fd];
    if(no==57){LAB_CHECK(!b&&!c&&!d);fd_kind[fd]=0;return failure(close(fd));}
    if(no==82){LAB_CHECK(!b&&!c&&!d);return failure(fsync(fd));}
    LAB_CHECK(c>0 && c<=524288);
    if(no==63){
        LAB_CHECK(!d && kind>=MAPS && kind<=CMDLINE);
        if(fault==8 && kind==MAPS)return -5;
        return failure(read(fd,(void*)b,(size_t)c));
    }
    if(no==67){
        LAB_CHECK(kind==MEM && (u64)d>=memory_base);
        u64 at=(u64)d-memory_base;
        LAB_CHECK(at+(u64)c<=0x7eac550);
        if(fault==3 && at==0x100)return 0;
        if(at==0x7e70598)current_reads++;
        if(at==0x7eac508){array_reads++;if(fault==9)return -5;}
        i64 n=failure(pread(fd,(void*)b,(size_t)c,(off_t)at));
        if(n==c && fault==4 && at==0x7e70598 && current_reads==2)*(u32*)b=11;
        if(n==c && fault==5 && at==0x7eac508 && array_reads==2)*(u32*)b=9;
        return n;
    }
    LAB_CHECK(no==64 && !d && (kind==PROBE || kind==RESULT));
    size_t count=(size_t)c;
    if(kind==RESULT){
        result_writes++;
        if(fault==11 && count>7)count=7;
        if((fault==12 && result_writes<=3)||(fault==13 && result_writes<=4))return -4;
        if(fault==14)return 0;
        if(fault==15){if(result_writes>1)return -5;if(count>7)count=7;}
    }
    return failure(write(fd,(void*)b,count));
}

static void put(const char *name,const void *data,size_t size) {
    int fd=open(name,O_CREAT|O_EXCL|O_WRONLY,0600);LAB_CHECK(fd>=0);
    LAB_CHECK(write(fd,data,size)==(ssize_t)size);LAB_CHECK(!close(fd));
}
static void seed(void) {
    static const char map[]="10000000-1a000000 r-xp 00000000 00:01 12 /usr/lib/appFw.so\n";
    static const char mount[]="/dev/root / ext4 ro 0 0\n",cmd[]="own-fixture-app";
    put("maps",map,sizeof(map)-1);put("mounts",mount,sizeof(mount)-1);
    put("cmdline",cmd,sizeof(cmd));put("trigger","OWN",3);
    int fd=open("memory",O_CREAT|O_EXCL|O_RDWR,0600);LAB_CHECK(fd>=0);
    u8 guard[12];for(u32 i=0;i<12;i++)guard[i]=(u8)(i+1);
    if(fault==2)guard[0]=255;
    u32 model=16,current=10,values[18]={0};for(u32 i=0;i<10;i++)values[i]=i;
    if(fault==6)values[10]=7;
    LAB_CHECK(pwrite(fd,guard,12,0x100)==12);
    LAB_CHECK(pwrite(fd,&model,4,0x5bc35b0)==4);
    LAB_CHECK(pwrite(fd,&current,4,0x7e70598)==4);
    LAB_CHECK(pwrite(fd,values,72,0x7eac508)==72);LAB_CHECK(!close(fd));
}
static void print_file(const char *name) {
    int fd=open(name,O_RDONLY);
    if(fd<0){LAB_CHECK(errno==ENOENT);printf("null");return;}
    u8 raw[1024];ssize_t n=read(fd,raw,sizeof(raw));LAB_CHECK(n>=0 && n<(ssize_t)sizeof(raw));
    LAB_CHECK(!close(fd));putchar('"');for(ssize_t i=0;i<n;i++)printf("%02x",raw[i]);putchar('"');
}
static void clean(void) {
    const char *names[]={"memory","maps","mounts","cmdline","trigger","probe","result"};
    for(size_t i=0;i<sizeof(names)/sizeof(names[0]);i++)LAB_CHECK(!unlink(names[i]) || errno==ENOENT);
    for(int i=0;i<1024;i++)LAB_CHECK(!fd_kind[i]);
}
int main(void) {
    _Static_assert(sizeof(struct Observation)==248,"observer size");
    _Static_assert(sizeof(struct Report)==72,"probe size");
    _Static_assert(sizeof(u64)==8 && sizeof(u32)==4,"integer widths");
    _Static_assert(__builtin_offsetof(struct Observation,nonce)==56,"nonce offset");
    _Static_assert(__builtin_offsetof(struct Observation,before)==104,"array offset");
    _Static_assert(__builtin_offsetof(struct Observation,after)==176,"second array offset");
    struct utsname system;LAB_CHECK(!uname(&system));
#if defined(__aarch64__) || defined(__arm64__)
    const char *architecture="aarch64";
#else
    const char *architecture="other";
#endif
    char path[]="/tmp/a7c2-observer-lab-XXXXXX";int original=open(".",O_RDONLY);LAB_CHECK(original>=0);
    LAB_CHECK(mkdtemp(path));LAB_CHECK(!chmod(path,0700));LAB_CHECK(!chdir(path));
    printf("{\"schema\":\"a7c2-native-observer-lab/1\",\"system\":\"%s\",\"machine\":\"%s\",\"architecture\":\"%s\",\"cases\":[",system.sysname,system.machine,architecture);
    for(fault=0;fault<17;fault++){
        memset(&report,0,sizeof(report));memset(&observed,0,sizeof(observed));
        memset(maps,0,sizeof(maps));memset(mounts,0,sizeof(mounts));memset(cmdline,0,sizeof(cmdline));
        current_reads=array_reads=result_writes=0;seed();run_observer();
        if(fault)putchar(',');
        printf("{\"name\":\"%s\",\"native_status\":%ld,\"result_write_calls\":%d,\"observer_hex\":",case_names[fault],observed.status,result_writes);
        print_file("result");printf(",\"probe_hex\":");print_file("probe");putchar('}');clean();
    }
    printf("]}\n");LAB_CHECK(!fchdir(original));LAB_CHECK(!close(original));LAB_CHECK(!rmdir(path));return 0;
}

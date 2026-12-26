/* Test-only POSIX adapter for QAQLeonard v2.1 names.c. */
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
#define LAB_CHECK(x) do {if(!(x)){fprintf(stderr,"lab check failed at line %d: %s\n",__LINE__,#x);exit(1);}}while(0)
#include "names.c"
#include "fixture.h"
enum {CHECK,INSTALL,ROUNDTRIP,RECONSTRUCT,CLEANUP,BACKUP_EXISTS,STAGE_EXISTS,BAD_HASH,NON_ROOT,BAD_AP,TRIGGER_ERROR,WRITE_ERROR,LINK_ERROR,RENAME_ERROR,ROLLBACK_ERROR,RESTORE_ERROR,RO_ERROR,REPORT_ERROR,PARTIAL_REPORT,SHORT_WRITES,DIR_SYNC_ERROR,STAGE_SYNC_ERROR,CASES};
static const char *case_names[]={"check","install","roundtrip-restore","reconstruct-restore","cleanup","backup-exists","stage-exists","resource-hash-mismatch","non-root","ap-mismatch","trigger-unlink-error","stage-write-error","link-error","rename-error","rollback-error","restore-rename-error","remount-ro-error","report-open-error","partial-report","short-writes","directory-fsync-error","stage-fsync-error"};
static int fault,ro=1,kind[1024],writes,renames,links,report_calls;
static ino_t originals[68];
static i64 failure(ssize_t n){return n<0?-errno:n;}
static void local(const char *path,char *out) {
    if(!strcmp(path,"/usr/lib/appFw.so")){strcpy(out,"ap");return;}
    if(!strcmp(path,"/proc/mounts")){strcpy(out,"mounts");return;}
    if(!strcmp(path,"/usr/share/app")){strcpy(out,".");return;}
    if(!strcmp(path,"/tmp/jiritsu/libJit.so")){strcpy(out,"trigger");return;}
    if(!strcmp(path,"/tmp/jiritsu/a7c2.names.request")){strcpy(out,"request");return;}
    if(!strcmp(path,"/tmp/jiritsu/a7c2.names.result")){strcpy(out,"result");return;}
    for(u32 i=0;i<asset_count;i++){
        char a[256],b[256];snprintf(a,sizeof(a),"/usr/share/app/%s",assets[i].name);
        if(!strcmp(path,a)){snprintf(out,256,"r%u",i);return;}
        for(int j=0;j<2;j++){
            snprintf(b,sizeof(b),"%s%s.%s",backup_prefix,assets[i].name,j?"original":"stage");
            if(!strcmp(path,b)){snprintf(out,256,"%c%u",j?'b':'s',i);return;}
        }
    }
    LAB_CHECK(0);
}
static void put(const char *path,const void *data,size_t n){int fd=open(path,O_CREAT|O_EXCL|O_WRONLY,0600);LAB_CHECK(fd>=0);LAB_CHECK(write(fd,data,n)==(ssize_t)n);LAB_CHECK(!close(fd));}
static void mount_file(void){int fd=open("mounts",O_CREAT|O_WRONLY|O_TRUNC,0600);LAB_CHECK(fd>=0);const char *s=ro?"/dev/nflasha15 /usr ext2 ro,relatime 0 0\n":"/dev/nflasha15 /usr ext2 rw,relatime 0 0\n";LAB_CHECK(write(fd,s,strlen(s))==(ssize_t)strlen(s));LAB_CHECK(!close(fd));}
static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f){
    LAB_CHECK(!e&&!f);
    if(no==175)return fault==NON_ROOT?1:0;
    if(no==172)return getpid();
    if(no==40){LAB_CHECK(!a&&!c&&!strcmp((char*)b,"/usr")&&(d==0xc30||d==0xc31));if(d==0xc31&&fault==RO_ERROR)return -30;ro=d==0xc31;mount_file();return 0;}
    if(no==35){char p[256];LAB_CHECK(a==-100&&!c&&!d);local((char*)b,p);if(!strcmp(p,"trigger")&&fault==TRIGGER_ERROR)return -13;LAB_CHECK(!strcmp(p,"trigger")||(!ro&&(p[0]=='s'||p[0]=='b')));return failure(unlink(p));}
    if(no==37||no==38){char p[256],q[256];LAB_CHECK(a==-100&&c==-100&&!ro);local((char*)b,p);local((char*)d,q);
        if(no==37){LAB_CHECK(p[0]=='r'&&q[0]=='b');links++;if(fault==LINK_ERROR)return -5;return failure(link(p,q));}
        LAB_CHECK((p[0]=='s'||p[0]=='b')&&q[0]=='r');renames++;
        if((fault==RENAME_ERROR||fault==ROLLBACK_ERROR)&&r.phase==5&&renames==2)return -5;
        if(fault==ROLLBACK_ERROR&&r.status)return -5;
        if(fault==RESTORE_ERROR&&renames==2)return -5;
        return failure(rename(p,q));}
    if(no==56){char p[256];LAB_CHECK(a==-100);local((char*)b,p);int flags=0,k=1;
        if(c==0x200c1){LAB_CHECK(!ro&&(p[0]=='s'||p[0]=='b'));flags=O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW;k=2;}
        else if(c==0x241){LAB_CHECK(!strcmp(p,"result"));if(fault==REPORT_ERROR)return -13;flags=O_WRONLY|O_CREAT|O_TRUNC;k=3;}
        else if(c==0x10000){LAB_CHECK(!strcmp(p,"."));flags=O_RDONLY|O_DIRECTORY;k=4;}
        else {LAB_CHECK(c==0||c==0x20000);flags=O_RDONLY|O_NOFOLLOW;}
        int fd=open(p,flags,0600);if(fd<0)return -errno;LAB_CHECK(fd<1024&&!kind[fd]);kind[fd]=k;return fd;}
    LAB_CHECK(a>=0&&a<1024&&kind[a]);int fd=(int)a;
    if(no==57){kind[fd]=0;return failure(close(fd));}
    if(no==80){struct stat st;LAB_CHECK(!fstat(fd,&st));struct Stat *s=(struct Stat*)b;memset(s,0,sizeof(*s));s->dev=st.st_dev;s->ino=st.st_ino;s->size=st.st_size;s->mode=st.st_mode;s->uid=57285;s->gid=1000;s->nlink=st.st_nlink;return 0;}
    if(no==55){LAB_CHECK(kind[fd]==2&&b==57285&&c==1000);return 0;}
    if(no==52){LAB_CHECK(kind[fd]==2);return failure(fchmod(fd,(mode_t)b));}
    if(no==82){if(fault==DIR_SYNC_ERROR&&kind[fd]==4)return -5;if(fault==STAGE_SYNC_ERROR&&kind[fd]==2)return -5;return failure(fsync(fd));}
    if(no==63){LAB_CHECK(kind[fd]==1&&c>0&&c<=8192);return failure(read(fd,(void*)b,(size_t)c));}
    if(no==67){LAB_CHECK(kind[fd]==1&&c>0&&c<=65536&&d>=0&&d+c<=524289);return failure(pread(fd,(void*)b,(size_t)c,(off_t)d));}
    LAB_CHECK(no==64&&(kind[fd]==2||kind[fd]==3)&&c>0&&c<=524288);
    size_t n=(size_t)c;if(kind[fd]==2){writes++;if(fault==WRITE_ERROR)return -5;}
    else {report_calls++;if(fault==PARTIAL_REPORT){if(report_calls>1)return -5;n=n>7?7:n;}}
    if(fault==SHORT_WRITES&&n>127)n=127;
    return failure(write(fd,(void*)b,n));
}
static void file_digest(const char *name){int fd=open(name,O_RDONLY);if(fd<0){LAB_CHECK(errno==ENOENT);printf("null");return;}u8 buf[8192],hash[32];SHA256 h;sha_init(&h);ssize_t n;while((n=read(fd,buf,sizeof(buf)))>0)sha_add(&h,buf,(u32)n);LAB_CHECK(n==0&&!close(fd));sha_end(&h,hash);putchar('"');for(int i=0;i<32;i++)printf("%02x",hash[i]);putchar('"');}
static void raw_report(void){int fd=open("result",O_RDONLY);if(fd<0){LAB_CHECK(errno==ENOENT);printf("null");return;}u8 b[137];ssize_t n=read(fd,b,sizeof(b));LAB_CHECK(n>=0&&n<=136&&!close(fd));putchar('"');for(ssize_t i=0;i<n;i++)printf("%02x",b[i]);putchar('"');}
static void seed(int target,int backup_files){char p[256];u8 ap[256];memset(ap,fault==CLEANUP?'B':fault==BAD_AP?'X':'A',sizeof(ap));put("ap",ap,sizeof(ap));
 for(int i=0;i<68;i++){const u8 *src=i%2?own_1_0:own_0_0,*dst=i%2?own_1_1:own_0_1;size_t n=target?after_sizes[i]:assets[i].size;snprintf(p,sizeof(p),"r%d",i);put(p,target?dst:src,n);struct stat st;LAB_CHECK(!stat(p,&st));originals[i]=st.st_ino;
 if(backup_files||(!i&&fault==BACKUP_EXISTS)){snprintf(p,sizeof(p),"b%d",i);put(p,src,assets[i].size);}if(!i&&fault==STAGE_EXISTS)put("s0",src,assets[i].size);
 }if(fault==BAD_HASH){int fd=open("r0",O_WRONLY);LAB_CHECK(fd>=0&&write(fd,"X",1)==1&&!close(fd));}}
static void clean(void){char p[256];for(int i=0;i<68;i++)for(int j=0;j<3;j++){snprintf(p,sizeof(p),"%c%d","rsb"[j],i);LAB_CHECK(!unlink(p)||errno==ENOENT);}LAB_CHECK(!unlink("ap"));}
int main(void){
 _Static_assert(sizeof(struct Report)==136,"name report ABI");struct utsname system;LAB_CHECK(!uname(&system));
#if defined(__aarch64__) || defined(__arm64__)
 const char *architecture="aarch64";
#else
 const char *architecture="other";
#endif
 char dir[]="/tmp/a7c2-names-lab-XXXXXX";int cwd=open(".",O_RDONLY);LAB_CHECK(cwd>=0&&mkdtemp(dir)&&!chmod(dir,0700)&&!chdir(dir));
 printf("{\"schema\":\"a7c2-native-names-lab/1\",\"system\":\"%s\",\"machine\":\"%s\",\"architecture\":\"%s\",\"cases\":[",system.sysname,system.machine,architecture);
 for(fault=0;fault<CASES;fault++){
 unsigned mode=fault==CHECK?0:(fault==ROUNDTRIP||fault==RECONSTRUCT||fault==RESTORE_ERROR)?2:fault==CLEANUP?3:1;
 if(fault!=ROUNDTRIP)seed(mode>=2,mode==3||fault==RESTORE_ERROR);
 memset(&r,0,sizeof(r));memset(&req,0,sizeof(req));memset(initial,0,sizeof(initial));memset(temp_created,0,68);memset(backup_created,0,68);memset(committed,0,68);memset(restore_needed,0,68);memset(old_present,0,68);mounted_rw=0;ro=1;writes=renames=links=report_calls=0;
 struct Request request={{'A','7','N','A','M','0','0','1'},mode,0};put("request",&request,sizeof(request));put("trigger","OWN",3);mount_file();run_names();for(int i=0;i<1024;i++)LAB_CHECK(!kind[i]);
 int oldlinks=0,restored=0;char p[256];struct stat st;for(int i=0;i<68;i++){snprintf(p,sizeof(p),"b%d",i);if(!stat(p,&st)&&st.st_ino==originals[i])oldlinks++;snprintf(p,sizeof(p),"r%d",i);LAB_CHECK(!stat(p,&st));if(st.st_ino==originals[i])restored++;}
 printf("%s{\"name\":\"%s\",\"mode\":%u,\"status\":%ld,\"rollback\":%ld,\"phase\":%u,\"staged\":%u,\"linked\":%u,\"committed\":%u,\"restored\":%u,\"removed\":%u,\"writes\":%d,\"links\":%d,\"renames\":%d,\"old_inode_links\":%d,\"restored_inodes\":%d,\"mount_readonly\":%s,\"report_hex\":",fault?",":"",case_names[fault],mode,r.status,r.rollback,r.phase,r.staged,r.linked,r.committed,r.restored,r.removed_backups,writes,links,renames,oldlinks,restored,ro?"true":"false");raw_report();printf(",\"ap_sha256\":");file_digest("ap");printf(",\"resources\":[");
 for(int i=0;i<68;i++){printf("%s{\"actual\":",i?",":"");snprintf(p,sizeof(p),"r%d",i);file_digest(p);printf(",\"backup\":");snprintf(p,sizeof(p),"b%d",i);file_digest(p);printf(",\"stage\":");snprintf(p,sizeof(p),"s%d",i);file_digest(p);putchar('}');}printf("]}");
 for(int i=0;i<4;i++){const char *n[]={"request","trigger","mounts","result"};LAB_CHECK(!unlink(n[i])||errno==ENOENT);}if(fault!=INSTALL)clean();
 }printf("]}\n");LAB_CHECK(!fchdir(cwd)&&!close(cwd)&&!rmdir(dir));return 0;
}

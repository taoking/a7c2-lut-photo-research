/* QAQLeonard probe/model observation plus bundle-bound AP ranges and boot
 * state. MIT provenance in ACKNOWLEDGEMENTS.md. No WBI or AP state writes. */
#define A7C2_OBSERVER_EMBEDDED
#include "model.c"
#include "ranges.h"
struct BootObservation {
    struct Observation model;
    u32 count,checked;
    u8 image_mode[16],image_dev[32],boot_id[64];
};
static struct BootObservation boot;
_Static_assert(sizeof(struct BootObservation)==368,"boot observation ABI");

static i64 boot_text(const char *path,u8 *out,u32 capacity) {
    i64 n=read_all(path,out,capacity);
    return n>0 && n<(i64)capacity ? 0 : (n<0?n:-5);
}
static i64 boot_read_state(u8 *mode,u8 *dev,u8 *id) {
    i64 status=boot_text("/sys/power/image_mode",mode,16);
    if(!status)status=boot_text("/sys/power/image_dev",dev,32);
    if(!status)status=boot_text("/proc/sys/kernel/random/boot_id",id,64);
    return status;
}
__attribute__((visibility("default"))) void _init(void) {
    observe_model();boot.model=observed;boot.count=range_count;
    i64 mem=-1,disk=-1;
    if(!boot.model.status)boot.model.status=boot_read_state(boot.image_mode,boot.image_dev,boot.boot_id);
    if(!boot.model.status) {
        mem=op("/proc/self/mem",0);disk=op("/usr/lib/appFw.so",0);
        if(mem<0 || disk<0)boot.model.status=mem<0?mem:disk;
    }
    for(u32 i=0;i<range_count && !boot.model.status;i++) {
        const struct APRange *r=&ap_ranges[i];u8 memory[4096],file[4096];
        if(!r->length || r->length>4096 || boot.model.base+r->virtual_offset<boot.model.base) {boot.model.status=-22;break;}
        i64 n=sc(67,mem,(i64)memory,r->length,boot.model.base+r->virtual_offset,0,0);
        if(n!=r->length) {boot.model.status=n<0?n:-5;break;}
        n=sc(67,disk,(i64)file,r->length,r->file_offset,0,0);
        if(n!=r->length) {boot.model.status=n<0?n:-5;break;}
        for(u32 j=0;j<r->length;j++)
            if(memory[j]!=r->memory[j] || file[j]!=r->disk[j]) {boot.model.status=-84;break;}
        if(!boot.model.status)boot.checked++;
    }
    cl(mem);cl(disk);
    if(!boot.model.status) {
        u8 mode[16]={0},dev[32]={0},id[64]={0};
        boot.model.status=boot_read_state(mode,dev,id);
        for(u32 i=0;i<16;i++)if(mode[i]!=boot.image_mode[i])boot.model.status=-84;
        for(u32 i=0;i<32;i++)if(dev[i]!=boot.image_dev[i])boot.model.status=-84;
        for(u32 i=0;i<64;i++)if(id[i]!=boot.boot_id[i])boot.model.status=-84;
    }
    i64 fd=op("/tmp/jiritsu/a7c2.runtime.result",0x241);
    if(fd>=0){write_all(fd,&boot,sizeof(boot));sc(82,fd,0,0,0,0,0);cl(fd);}
}

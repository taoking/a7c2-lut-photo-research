/* Read-only AP model observation, derived from QAQLeonard v3.0.3 probe and
 * look_bindings layout. MIT notice: _vendor/sonycontracts/LICENSE.txt.
 * Never calls AP functions, setters, mount, WBI or writes process memory.
 * The included original probe removes libJit.so and writes its own report.
 */
#define _init observation_probe_init
#include "probe.c"
#undef _init
#include PATCH_MANIFEST

struct Observation {
    u8 magic[8]; u32 version,slot; i64 status; u32 model,reserved;
    i64 pid,euid; u64 base; u8 nonce[32];
    u32 current_before,current_after,guards_checked,reserved2;
    u32 before[18],after[18];
};
static struct Observation observed;
_Static_assert(sizeof(struct Observation)==248,"observation ABI");

static i64 observe_read(i64 fd,u64 offset,void *out,u32 size) {
    u64 address=report.base+offset;
    if(address<report.base || address+size<address)return -22;
    i64 n=sc(67,fd,(i64)out,size,address,0,0);
    return n==size?0:(n<0?n:-5);
}

#ifdef A7C2_OBSERVER_EMBEDDED
static void observe_model(void) {
#else
__attribute__((visibility("default"))) void _init(void) {
#endif
    observation_probe_init();
    const u8 magic[]="A7OBS001";
    for(u32 i=0;i<8;i++)observed.magic[i]=magic[i];
    for(u32 i=0;i<32;i++)observed.nonce[i]=observation_nonce[i];
    observed.version=1;observed.slot=observation_slot;
    observed.model=report.index;observed.pid=report.pid;
    observed.euid=report.euid;observed.base=report.base;observed.status=report.status;
    if(!observed.status && (report.index!=16 || report.euid || report.pid<=0 || report.cleanup ||
       !report.base || (report.base&4095) || report.base>0xffffffffffffUL ||
       observation_slot<1 || observation_slot>6 || target_count!=1 || guard_count!=12 ||
       targets[0].index!=observation_slot+9 || targets[0].value!=0))observed.status=-22;
    i64 mem=-1;
    if(!observed.status) {mem=op("/proc/self/mem",0);if(mem<0)observed.status=mem;}
    for(u32 i=0;i<guard_count && !observed.status;i++) {
        u8 code[128];
        if(!guards[i].length || guards[i].length>sizeof(code)) {observed.status=-22;break;}
        observed.status=observe_read(mem,guards[i].offset,code,guards[i].length);
        for(u32 j=0;j<guards[i].length && !observed.status;j++)
            if(code[j]!=guards[i].code[j])observed.status=-84;
        if(!observed.status)observed.guards_checked++;
    }
    if(!observed.status)observed.status=observe_read(mem,0x7e70598,&observed.current_before,4);
    if(!observed.status)observed.status=observe_read(mem,0x7eac508,observed.before,72);
    if(!observed.status)observed.status=observe_read(mem,0x7eac508,observed.after,72);
    if(!observed.status)observed.status=observe_read(mem,0x7e70598,&observed.current_after,4);
    if(!observed.status && (observed.current_before>=18 ||
       observed.current_after!=observed.current_before || observed.before[observation_slot+9]>11))observed.status=-84;
    for(u32 i=0;i<18 && !observed.status;i++)
        if(observed.before[i]!=observed.after[i])observed.status=-84;
    cl(mem);
#ifndef A7C2_OBSERVER_EMBEDDED
    i64 fd=op("/tmp/jiritsu/a7c2.runtime.result",0x241);
    if(fd>=0) {write_all(fd,&observed,sizeof(observed));sc(82,fd,0,0,0,0,0);cl(fd);}
#endif
}

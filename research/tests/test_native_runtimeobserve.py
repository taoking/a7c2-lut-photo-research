"""Execute only a host C harness with fake syscalls, never the ARM camera ELF."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from lutphoto import runtimeobserve as q


class NativeObserverTests(unittest.TestCase):
    def test_actual_observer_body_reads_only_fixed_inputs_and_reports_faults(self):
        compiler = shutil.which('clang')
        if compiler is None: self.skipTest('Host clang unavailable for C syscall harness')
        stub = r'''
#include <assert.h>
#include <string.h>
#include <stdlib.h>
typedef unsigned long u64;typedef unsigned int u32;typedef long i64;typedef unsigned char u8;
static int fault,reads,current_reads,array_reads,written;
static unsigned char saved[248];
struct Report {u8 magic[8];u32 version,index;i64 status,euid,pid,cleanup;u64 base;u32 maps_len,mounts_len,cmdline_len,reserved;};
static struct Report report;
static void _init(void) {
    memset(&report,0,sizeof(report));report.index=16;report.pid=123;report.base=0x10000000;
    if(fault==7)report.euid=1;
    if(fault==8)report.status=-5;
}
static i64 op(const char *path,i64 flags) {
    if(!strcmp(path,"/proc/self/mem")){assert(flags==0);return fault==1?-13:10;}
    assert(!strcmp(path,"/tmp/jiritsu/a7c2.runtime.result"));assert(flags==0x241);
    return fault==10?-13:11;
}
static void cl(i64 fd){assert(fd==-1 || fd==-13 || fd==10 || fd==11);}
static int write_all(i64 fd,const void *data,u32 size){assert(fd==11 && size==248);memcpy(saved,data,size);written++;return 0;}
static i64 sc(i64 no,i64 fd,i64 out,i64 size,i64 address,i64 e,i64 f) {
    assert(e==0 && f==0);
    if(no==82){assert(fd==11 && !out && !size && !address);return 0;}
    assert(no==67 && fd==10);reads++;
    u64 at=(u64)address-report.base;
    if(at>=0x100 && at<0x10c){
        assert(size==1);*(u8*)out=(u8)(at-0xff);
        if(fault==2)*(u8*)out=255;
        return fault==3?0:1;
    }
    if(at==0x7e70598){assert(size==4);current_reads++;*(u32*)out=(fault==4 && current_reads==2)?11:10;return 4;}
    assert(at==0x7eac508 && size==72);array_reads++;
    u32 values[18]={0};for(u32 i=0;i<10;i++)values[i]=i;
    if(fault==5 && array_reads==2)values[0]=9;
    if(fault==6)values[10]=7;
    memcpy((void*)out,values,72);return fault==9?-5:72;
}
'''
        header = 'struct Guard {u64 offset;u32 length;const u8 *code;};\nstruct Target {u32 index,value;};\n'
        for i in range(12): header += f'static const u8 guard_{i}[]={{{i+1}}};\n'
        header += 'static const struct Guard guards[]={' + ','.join(f'{{{0x100+i},1,guard_{i}}}' for i in range(12)) + '};\n'
        header += 'static const u32 guard_count=12,target_count=1,observation_slot=1;\n'
        header += 'static const struct Target targets[]={{10,0}};\nstatic const u8 observation_nonce[32]={171};\n'
        main = r'''
int main(void) {
    for(fault=0;fault<=10;fault++) {
        memset(&observed,0,sizeof(observed));reads=current_reads=array_reads=written=0;
        run_observer();
        assert(written==(fault==10?0:1));
        if(written){assert(!memcmp(saved,&observed,248));assert(!memcmp(saved,"A7OBS001",8));assert(observed.nonce[0]==171);}
        if(fault==0 || fault==6 || fault==10) {
            assert(observed.status==0 && observed.guards_checked==12 && reads==16);
            assert(observed.current_before==10 && observed.current_after==10);
            assert(observed.before[10]==(fault==6?7:0));
        } else {assert(observed.status<0);}
        if(fault==1 || fault==7 || fault==8)assert(reads==0);
        if(fault==2 || fault==3)assert(reads==1 && observed.guards_checked==0);
    }
    return 0;
}
'''
        # Only rename the public entry for host linking. The observer body is
        # otherwise identical. The upstream ARM syscall/probe is not executed.
        native = q.SOURCE.read_text()
        self.assertEqual(native.count('void _init(void)'), 1)
        native = native.replace('void _init(void)', 'void run_observer(void)')
        with tempfile.TemporaryDirectory(prefix='observer-host-c-') as temp:
            folder = Path(temp)
            (folder/'probe.c').write_text(stub); (folder/'manifest.h').write_text(header)
            (folder/'test.c').write_text(native + main)
            built = subprocess.run([compiler,'-std=c11','-Wall','-Wextra','-Werror','-DPATCH_MANIFEST="manifest.h"',
                                    str(folder/'test.c'),'-o',str(folder/'test')],capture_output=True,timeout=30)
            self.assertEqual(built.returncode,0,built.stderr)
            ran = subprocess.run([str(folder/'test')],capture_output=True,timeout=10)
            self.assertEqual(ran.returncode,0,ran.stderr)


if __name__ == '__main__': unittest.main()

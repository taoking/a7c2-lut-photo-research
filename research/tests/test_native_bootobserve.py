"""Run local C with fake model/syscalls, never the AArch64 device artifact."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from lutphoto import reloadstate as q


class NativeBootTests(unittest.TestCase):
    def test_actual_boot_body_bounds_reads_and_detects_unstable_or_mismatched_state(self):
        compiler=shutil.which('clang')
        if compiler is None:self.skipTest('Host clang unavailable')
        model=r'''
#include <assert.h>
#include <string.h>
typedef unsigned long u64;typedef unsigned int u32;typedef long i64;typedef unsigned char u8;
struct Observation {u8 magic[8];u32 version,slot;i64 status;u32 model,reserved;i64 pid,euid;u64 base;u8 nonce[32];u32 a,b,c,d;u32 x[18],y[18];};
static struct Observation observed;
static int fault,state_calls,writes,mem_reads,disk_reads;
static void observe_model(void){memset(&observed,0,sizeof(observed));observed.base=0x10000000;observed.pid=123;if(fault==1)observed.status=-5;}
static i64 op(const char *p,i64 flags){
 if(!strcmp(p,"/proc/self/mem")){assert(!flags);return fault==2?-13:10;}
 if(!strcmp(p,"/usr/lib/appFw.so")){assert(!flags);return 11;}
 assert(!strcmp(p,"/tmp/jiritsu/a7c2.runtime.result") && flags==0x241);return 12;
}
static void cl(i64 fd){assert(fd==-1||fd==-13||fd==10||fd==11||fd==12);}
static i64 read_all(const char *p,u8 *out,u32 size){
 const char *value;
 if(!strcmp(p,"/sys/power/image_mode")){assert(size==16);value="2\n";state_calls++;}
 else if(!strcmp(p,"/sys/power/image_dev")){assert(size==32);value="*wbi4\n";}
 else{assert(!strcmp(p,"/proc/sys/kernel/random/boot_id")&&size==64);value="11111111-2222-3333-4444-555555555555\n";}
 if(fault==3)return -5;
 memcpy(out,value,strlen(value));if(fault==7 && state_calls==2)out[0]^=1;
 return strlen(value);
}
static i64 sc(i64 no,i64 fd,i64 out,i64 size,i64 at,i64 e,i64 f){
 assert(!e&&!f);
 if(no==82){assert(fd==12);return 0;}
 assert(no==67 && size==2);
 if(fd==10){assert(at==0x10000200);mem_reads++;memcpy((void*)out,"ab",2);if(fault==4)return 1;}
 else{assert(fd==11&&at==0x100);disk_reads++;memcpy((void*)out,"cd",2);}
 if(fault==5&&fd==10)*(u8*)out='Z';if(fault==6&&fd==11)*(u8*)out='Z';
 return 2;
}
static int write_all(i64 fd,const void *out,u32 size){assert(fd==12 && size==368);writes++;return 0;}
'''
        ranges='struct APRange {u64 file_offset,virtual_offset;u32 length;const u8 *memory,*disk;};\nstatic const u8 a[]={97,98},b[]={99,100};\nstatic const struct APRange ap_ranges[]={{0x100,0x200,2,a,b}};\nstatic const u32 range_count=1;\n'
        main=r'''
int main(void){
 for(fault=0;fault<=7;fault++){
  state_calls=writes=mem_reads=disk_reads=0;memset(&boot,0,sizeof(boot));run_boot();assert(writes==1);
  if(!fault){assert(boot.model.status==0&&boot.checked==1&&state_calls==2&&mem_reads==1&&disk_reads==1);}
  else assert(boot.model.status<0);
  if(fault<=3&&fault)assert(!mem_reads&&!disk_reads);
  if(fault==4)assert(mem_reads==1&&!disk_reads);
 }
 return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='a7c2-boot-host-') as folder:
            root=Path(folder);(root/'model.c').write_text(model);(root/'ranges.h').write_text(ranges)
            native=q.SOURCE.read_text().replace('void _init(void)','void run_boot(void)')
            (root/'case.c').write_text(native+'\n'+main)
            result=subprocess.run([compiler,'-std=c11','-O0',str(root/'case.c'),'-o',str(root/'case')],capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr.decode())
            result=subprocess.run([str(root/'case')],capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr.decode())

if __name__=='__main__':unittest.main()

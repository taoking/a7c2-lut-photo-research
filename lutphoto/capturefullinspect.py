"""Bounded independent file/receipt/operation inspection; never opens USB.

Reuses private immutable readers, fixed source policy and pure decoders.
Hash chains are consistency evidence, not signatures or hardware attestation.
"""
import argparse
import re
import sys

from . import captureinspect as i, captureevidence as e, capturefull as f
from . import programidentity, captureidentity, capturescope, customcontracts as c


def _require(condition):
    if not condition:raise ValueError('Service capture evidence differs')


def _transitions(value):
    for name,policy in (('normal_start','normal-start-pipe-32-v1'),
                        ('service_start','j1-layout-service-start-pipe-32-v1'),
                        ('service_stop','j1-snapshot-stop-pipe-return-v1')):
        transition=value[name];stop=name=='service_stop'
        _require(type(transition) is dict and set(transition)==({'policy','control_status','boundary','confirmation'}
            if stop else {'policy','control_status','boundary'}) and transition['policy']==policy
            and transition['control_status'] in ('NOT_ATTEMPTED','UNKNOWN','ACK','PIPE')
            and transition['boundary'] in (None,'PRECHECK','CONTROL','POSTCHECK','COMPLETE'))
        if stop:_require(transition['confirmation'] in (None,'CONTROL_ACK','NORMAL_RETURN'))


def _failures(value):
    safe=[]
    requests=set(f.request_plan(i.GUARDS))
    for error in value['errors']:
        item={key:error[key] for key in ('stage','reason_type')};material=error['material']
        if material is not None:
            _require(type(material) is dict and material.get('request') in requests)
            detail={'request':material['request']}
            for key in ('exchange_step','validation'):
                part=material.get(key)
                _require(part is None or type(part) is str and re.fullmatch('[A-Z_]{1,64}',part) is not None)
                detail[key]=part
            header=material.get('header')
            if header is not None:
                limits={'size':0xffffffff,'pfunc':65535,'sequence':65535,'version':255,'micon':255,'offset':255,'response':255}
                _require(type(header) is dict and set(header)==set(limits)
                    and all(type(header[k]) is int and 0<=header[k]<=maximum for k,maximum in limits.items()))
            detail['header']=header;item['material']=detail
        safe.append(item)
    return safe


def _receipt(value):
    fields={'schema','private_report','job_id','source','operation_mode','response_profile','declared',
        'normal_start','service_start','service_stop','phase','files','snapshots','journal','last_host_operation',
        'host_diagnostics','observations','facts','unproven','cleanup','errors'}
    _require(type(value) is dict and set(value)==fields and value['schema']==f.SCHEMA
        and value['private_report'] is True and e._hex(value['job_id'],32)
        and value['operation_mode']=='full-74' and value['response_profile']==f.PROFILE
        and value['phase'] in ('CAPTURE_COMPLETE','NEEDS_REVIEW'))
    _require(type(value['source']) is dict and set(value['source'])=={'commit','archive_sha256'}
        and e._hex(value['source']['commit'],40) and e._hex(value['source']['archive_sha256']))
    declared=value['declared']
    _require(type(declared) is dict and set(declared)=={'model','firmware','power'}
        and declared['model']=='ILCE-7CM2' and declared['firmware']=='2.01')
    power=declared['power']
    _require(type(power) is dict and set(power)=={'mode','battery_percent','automatically_measured'}
        and power['automatically_measured'] is False)
    _require(f.p._Power(power['battery_percent'],power['mode']=='maintained-high-battery-usb').report()==power)
    for key,fields in (('facts',set(f.FACTS)),('cleanup',{'owners','job_store','global_lease','signal_handlers'})):
        _require(type(value[key]) is dict and set(value[key])==fields
            and all(type(v) is bool for v in value[key].values()))
    _require(value['unproven']==dict.fromkeys(f.UNPROVEN,False)
        and all(v is False for v in value['unproven'].values()))
    _require(type(value['files']) is dict and set(value['files'])<=set(i.MATERIALS)
        and all(i._info(info) for info in value['files'].values()))
    _require(type(value['snapshots']) is dict and set(value['snapshots'])<=set(i.CORE[2:]))
    _transitions(value)
    if value['facts']['program_fingerprints_verified']:
        _require(set(i.CORE[:2])<=set(value['files']))
    _require(type(value['errors']) is list and len(value['errors'])<=32)
    for error in value['errors']:
        _require(type(error) is dict and set(error)=={'stage','reason_type','host_operation','start_boundary',
            'stop_boundary','authentication','material','errno','backend_error_code'}
            and e.valid_error(error['reason_type']) and type(error['stage']) is str
            and re.fullmatch('[A-Z_]{1,64}',error['stage']) is not None)
    if value['phase']=='CAPTURE_COMPLETE':
        _require(not value['errors'] and all(value['cleanup'].values())
            and all(v is (k!='protocol_outcome_unknown') for k,v in value['facts'].items())
            and set(value['files'])==set(i.MATERIALS) and set(value['snapshots'])==set(i.CORE[2:]))


def _records(reader,value):
    meta=value['journal']
    _require(type(meta) is dict and set(meta)=={'records','head_sha256'} and type(meta['records']) is int
        and 0<meta['records']<=f.EVENTS_LIMIT and e._hex(meta['head_sha256']))
    count=meta['records'];head='0'*64;records=[]
    _require({n for n in reader.inventory if n.startswith('events/')}=={f'events/{n:08d}.json' for n in range(count)})
    allowed={'SERVICE_CAPTURE_CONTEXT','INTENT','ACK','HOST_INTENT','HOST_ACK','USB_WAIT_BEGIN','USB_WAIT_END',
        'NORMAL_START_PIPE','SERVICE_START_PIPE','SERVICE_STOP_PIPE','READ_INTENT','READ_ACK','MATERIAL_SAVED',
        'SNAPSHOT_CHECKED','GUARD_ABSENCE_CHECKED','PROGRAM_PAIR_MATCHED','MATERIALS_VALIDATED'}
    for n in range(count):
        raw,info=reader.read(f'events/{n:08d}.json',16384,content=True);record=i._json(raw)
        _require(set(record)=={'seq','previous_sha256','event','details'} and type(record['seq']) is int
            and record['seq']==n and record['previous_sha256']==head and record['event'] in allowed
            and type(record['details']) is dict)
        head=info['sha256'];records.append(record)
    _require(head==meta['head_sha256'])
    return records


class _Graph:
    def __init__(self,records,value,stock):
        self.records=[(r['event'],r['details']) for r in records
            if r['event'] not in ('HOST_INTENT','HOST_ACK','USB_WAIT_BEGIN','USB_WAIT_END')]
        self.value=value;self.stock=stock;self.pos=0;self.reads=0

    def take(self,name,details=None):
        _require(self.pos<len(self.records));actual,data=self.records[self.pos];self.pos+=1
        _require(actual==name and (details is None or details==data));return data

    def action(self,name):
        self.take('INTENT',{'operation':name});self.take('ACK',{'operation':name})

    def start(self,label):
        declared=self.value[label.lower()+'_start']
        policy='normal-start-pipe-32-v1' if label=='NORMAL' else 'j1-layout-service-start-pipe-32-v1'
        _require(declared=={'policy':policy,'control_status':declared.get('control_status'),'boundary':'COMPLETE'}
            and declared['control_status'] in ('ACK','PIPE'))
        self.take('INTENT',{'operation':label+'_START'})
        if declared['control_status']=='ACK':self.take('ACK',{'operation':label+'_START'})
        else:self.take(label+'_START_PIPE',{'errno':32,'backend_error_code':-9,'authentication_required':True})
        self.action(label+'_VERIFY')

    def wire(self,name,expected=None,*,guard=False):
        self.take('READ_INTENT',{'request':name});record=self.take('READ_ACK');self.reads+=1
        _require(set(record)=={'request','result','versions'} and record['request']==name
            and record['versions'] in ([0],[3],[0,3])
            and all(type(v) is int for v in record['versions']))
        result=record['result']
        _require(type(result) is dict and set(result)==({'payload','frames','guard_absent'} if guard else {'payload','frames'})
            and type(result['frames']) is int and 1<=result['frames']<=128)
        if guard:_require(result['guard_absent'] is True)
        payload=result['payload']
        if name.startswith('select:') or guard:_require(payload is None and result['frames']==1)
        else:
            _require(i._info(payload))
            if expected is not None:_require(payload==expected)
            if name=='hasp':_require(payload['bytes']==88)

    def receive(self,name,relative=None,expected=None):
        if name not in ('ram','saved','hasp'):self.wire('select:'+name)
        info=self.value['files'][relative] if relative else expected
        self.wire(name if name in ('ram','saved','hasp') else 'read:'+name,info)
        if relative:self.take('MATERIAL_SAVED',{'file':relative,'info':info})

    def snapshot(self,name,relative):
        self.receive(name,relative)
        self.take('SNAPSHOT_CHECKED',{'file':relative,'identity_matched':True,'scope':self.value['snapshots'][relative]})

    def guards(self):
        for name in i.GUARDS:self.wire('select:'+name);self.wire('read:'+name,guard=True)
        self.take('GUARD_ABSENCE_CHECKED',{'count':14})

    def complete(self):
        v=self.value
        self.take('SERVICE_CAPTURE_CONTEXT',{'job_id':v['job_id'],'source':v['source'],
            'declared':v['declared'],'response_profile':f.PROFILE})
        self.action('NORMAL_MODEL');self.start('NORMAL');self.action('NORMAL_DEPART')
        self.action('SERVICE_ARRIVAL');self.start('SERVICE')
        self.snapshot('ram',i.CORE[2]);self.receive('hasp');self.guards()
        for name in ('appFw.so','cpapp-b.bin'):self.receive(name,'source/'+name)
        self.take('PROGRAM_PAIR_MATCHED',{'kind':'stock'});self.snapshot('saved',i.CORE[3])
        for name in c.RESOURCE_FILES:self.receive(name,'resources/'+name)
        for name in ('appFw.so','cpapp-b.bin'):self.receive(name,expected=v['files']['source/'+name])
        for name in c.RESOURCE_FILES:self.receive(name,expected=v['files']['resources/'+name])
        self.snapshot('ram',i.CORE[4]);self.snapshot('saved',i.CORE[5]);self.guards()
        _require(self.reads==341);self.take('MATERIALS_VALIDATED',{'count':74,'requests':341})
        stop=v['service_stop'];status=stop.get('control_status')
        _require(stop=={'policy':'j1-snapshot-stop-pipe-return-v1','control_status':status,'boundary':'COMPLETE',
            'confirmation':'NORMAL_RETURN' if status=='PIPE' else 'CONTROL_ACK'} and status in ('ACK','PIPE'))
        self.take('INTENT',{'operation':'SERVICE_STOP'})
        if status=='PIPE':self.take('SERVICE_STOP_PIPE',{'errno':32,'backend_error_code':-9,'normal_return_required':True})
        else:self.take('ACK',{'operation':'SERVICE_STOP'})
        self.action('SERVICE_DEPART');self.action('PASSIVE_NORMAL_RETURN')
        _require(self.pos==len(self.records))


def _host(records,value):
    stack=[];acks=[];waits=[];action=None
    allowed=(i.HOST_OPERATIONS-{'NORMAL_IDENTITY_QUERY','SIMULATE_SERVICE_ARRIVAL','SIMULATE_NORMAL_ARRIVAL'})|{
        'USB_PRODUCT_MODEL','USB_STRING_LANGIDS','USB_PRODUCT_STRING'}
    phases={
        'NORMAL_MODEL':allowed-{'RELEASE_INTERFACE','ATTACH_KERNEL','DISPOSE_RESOURCES'},
        'NORMAL_DEPART':{'DISPOSE_RESOURCES'},
        'SERVICE_ARRIVAL':{'INVENTORY','OPEN_HANDLE','DESCRIPTOR','KERNEL_ACTIVE','CLAIM_INTERFACE'},
        'SERVICE_DEPART':{'DISPOSE_RESOURCES'},
        'PASSIVE_NORMAL_RETURN':{'INVENTORY'}}
    for r in records:
        event,details=r['event'],r['details']
        if event=='INTENT':
            _require(action is None and not stack);action=details['operation']
        elif event=='ACK':
            _require(action==details['operation'] and not stack);action=None
        elif event in ('NORMAL_START_PIPE','SERVICE_START_PIPE','SERVICE_STOP_PIPE'):
            _require(action==event.removesuffix('_PIPE') and not stack);action=None
        if event in ('HOST_INTENT','HOST_ACK'):
            _require(set(details)=={'operation'} and details['operation'] in phases.get(action,set()))
            operation=details['operation']
            if event=='HOST_INTENT':stack.append(operation)
            else:
                _require(stack and stack.pop()==operation);acks.append(operation)
        if event in ('USB_WAIT_BEGIN','USB_WAIT_END'):
            _require(details.get('phase')=={'SERVICE_ARRIVAL':'service','PASSIVE_NORMAL_RETURN':'normal-return'}.get(action)
                and action in ('SERVICE_ARRIVAL','PASSIVE_NORMAL_RETURN'))
        if event=='USB_WAIT_END':
            _require(details.get('outcome')=='found' and type(details.get('polls')) is int
                and 1<=details['polls']<=40);waits.append(details.get('phase'))
    _require(action is None and not stack and waits==['service','normal-return'])
    for name,count in (('OPEN_HANDLE',2),('CLAIM_INTERFACE',2),('DISPOSE_RESOURCES',2),
                       ('USB_PRODUCT_MODEL',1),('USB_STRING_LANGIDS',1),('USB_PRODUCT_STRING',1)):
        _require(acks.count(name)==count)
    observed=value['observations']
    _require(set(observed)=={'usb_model','service_identity','initial_location','returned_location'}
        and observed['usb_model']=='ILCE-7CM2')
    first,last=observed['initial_location'],observed['returned_location']
    for location in (first,last):
        _require(type(location) is dict and set(location)=={'pid','bus','ports','address'}
            and type(location['pid']) is int and location['pid']==0x0e8a
            and type(location['bus']) is int and 0<=location['bus']<=255
            and type(location['address']) is int and 1<=location['address']<=255
            and type(location['ports']) is list and 1<=len(location['ports'])<=8
            and all(type(n) is int and 1<=n<=255 for n in location['ports']))
    _require((first['bus'],first['ports'])==(last['bus'],last['ports']))


def inspect(archive,directory,receipt,*,receipt_sha256=None):
    value=e._read_receipt(receipt, expected_sha256=receipt_sha256);_receipt(value)
    policy=programidentity._load_policy(archive)
    _require(value['source']=={'commit':policy.commit,'archive_sha256':policy.archive_sha})
    stock,=(s for s in policy.sources if s.kind=='stock')
    reader=i._Reader(directory);matched=0;scopes={};resource_count=None;programs_checked=0
    try:
        records=_records(reader,value)
        actual={n for n in reader.inventory if n.startswith(('source/','evidence/','resources/'))}
        _require(actual<=set(i.MATERIALS) and set(value['files'])<=actual)
        _require(reader.inventory==actual|{f'events/{n:08d}.json' for n in range(len(records))}|{'session.lock'})
        for name in sorted(actual):
            raw,info=reader.read(name,i.MATERIALS[name],content=name not in i.CORE[:2])
            if name not in value['files']:continue  # Incomplete file remains evidence of failure only.
            _require(info==value['files'][name]);matched+=1
            if name in i.CORE[:2] and value['facts']['program_fingerprints_verified']:
                size,digest=(stock.ap_bytes,stock.ap_sha) if name==i.CORE[0] else (stock.cp_bytes,stock.cp_sha)
                _require(info=={'bytes':size,'sha256':digest});programs_checked+=1
            if name in value['snapshots']:
                observed=captureidentity.from_snapshot(raw,model=value['observations']['usb_model'])
                _require(observed==value['observations']['service_identity'])
                scope=capturescope.inspect(raw);_require(scope==value['snapshots'][name]);scopes[name]=scope
            if name.startswith('resources/') and value['phase']=='CAPTURE_COMPLETE':
                count=c.decode_resource(raw)['count']
                _require(resource_count is None or count==resource_count);resource_count=count
        complete=value['phase']=='CAPTURE_COMPLETE'
        if complete:
            _require(matched==74 and actual==set(i.MATERIALS))
            for start,end in ((i.CORE[2],i.CORE[4]),(i.CORE[3],i.CORE[5])):
                _require(scopes[start]['positional_sha256']==scopes[end]['positional_sha256'])
            _Graph(records,value,stock).complete();_host(records,value)
        reader.check();_require(e._read_receipt(receipt)==value)
    finally:reader.close()
    return {'schema':'a7c2-service-capture-inspection/2','classification':
        'CONSISTENT_SERVICE_CAPTURE_RECORDS' if complete else 'NEEDS_REVIEW',
        'journal_records':len(records),'journal_chain_checked':True,'operation_graph_checked':complete,
        'material_files_present':len(actual),'material_fingerprints_checked':matched,
        'snapshot_identities_reparsed':len(scopes),'program_fingerprints_checked':
        programs_checked==2,'hardware_attestation':False,
        'reported_facts':value['facts'],'reported_cleanup':value['cleanup'],
        'reported_service_stop':value['service_stop'],'failure_boundaries':_failures(value),
        'device_operations':False,'unproven':dict.fromkeys(f.UNPROVEN,False)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('archive','directory','receipt'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args(argv)
    try:result=inspect(**vars(args))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,KeyboardInterrupt):
        result={'schema':'a7c2-service-capture-inspection/2','classification':'REJECTED','device_operations':False}
    print(f.encoded(result).decode(),end='')
    return 0 if result['classification']=='CONSISTENT_SERVICE_CAPTURE_RECORDS' else 1


if __name__=='__main__':raise SystemExit(main())

import pathlib,json,re,xml.etree.ElementTree as ET,collections
from datetime import datetime,timezone,timedelta
root=pathlib.Path('.').resolve();saved=pathlib.Path(r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark\Saved')
records=[json.loads(line) for file in sorted((root/'logs').glob('bridge-*.jsonl')) for line in file.read_text(encoding='utf-8-sig').splitlines()]
out={'logs':[],'crash_contexts':[],'wer':[],'limitations':['Historical bridge logging contains no AirSim RPC begin/end events. Exact in-flight RPCs and actual marker call counts cannot be reconstructed. HTTP completion counts are not RPC counts.']}
for p in (saved/'Logs').glob('*.log'):
 lines=p.read_text(encoding='utf-8',errors='replace').splitlines();timed=[]
 for l in lines:
  m=re.search(r'\[(\d{4}\.\d\d\.\d\d-\d\d\.\d\d\.\d\d):(\d+)\]',l)
  if m:timed.append((datetime.strptime(m[1],'%Y.%m.%d-%H.%M.%S').replace(tzinfo=timezone.utc)+timedelta(milliseconds=int(m[2])),l))
 if not timed:continue
 end=timed[-1][0]
 if end.hour!=23 or end.minute not in [22,27,32]:continue
 window=[e for e in records if end-timedelta(seconds=10)<=datetime.fromisoformat(e['utc'])<=end]
 item={'file':str(p),'log_end_utc':end.isoformat(),'tail':lines[-12:],'last10s_log_messages':dict(collections.Counter(re.sub(r'^.*?\]','',l) for t,l in timed if t>=end-timedelta(seconds=10))),'bridge_last10s':window}
 out['logs'].append(item)
for p in (saved/'Crashes').rglob('CrashContext.runtime-xml'):
 tree=ET.parse(p);fields={}
 for e in tree.iter():
  if e.tag in ['ErrorMessage','CrashType','CallStack','PortableCallStack','EngineVersion','CrashGUID','IsAssert','IsEnsure'] and e.text:fields[e.tag]=e.text
 out['crash_contexts'].append({'file':str(p),'fields':fields,'modified_utc':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),'siblings':[x.name for x in p.parent.iterdir()]})
for directory in pathlib.Path(r'C:\ProgramData\Microsoft\Windows\WER\ReportArchive').glob('*AbandonedPark*'):
 try:
  for p in directory.iterdir():out['wer'].append({'file':str(p),'size':p.stat().st_size})
 except PermissionError:out['wer'].append({'directory':str(directory),'status':'access denied; permissions unchanged'})
for p in pathlib.Path(r'C:\ProgramData\Microsoft\Windows\WER\ReportArchive').glob('*AbandonedPark*/*'):
 if p.name.lower()!='report.wer':continue
 raw=p.read_text(encoding='utf-16',errors='replace');keys=['EventType','Sig[0].Value','Sig[3].Value','Sig[6].Value','Sig[7].Value','AppName','AppPath','ReportIdentifier']
 fields={k:v for line in raw.splitlines() for k,sep,v in [line.partition('=')] if sep and k in keys};out['wer'].append({'file':str(p),'fields':fields})
(root/'m8_out/m8s/forensics.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
for x in out['logs']:
 print(pathlib.Path(x['file']).name,x['log_end_utc'],'bridge events',len(x['bridge_last10s']));print('\n'.join(x['tail'][-3:]))
for x in out['crash_contexts']:print('CRASH CONTEXT',x['file'],json.dumps(x['fields'])[:2500])
for x in out['wer']:print('WER',json.dumps(x))

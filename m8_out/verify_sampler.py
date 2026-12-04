"""Independent 1 Hz state sampler, plus camera load in this same process."""
import csv,json,time,sys,urllib.request,pathlib,ctypes,os,threading,subprocess
from datetime import datetime,timezone
label=sys.argv[1];out=pathlib.Path(os.environ.get('M8_VERIFY_OUT',str(pathlib.Path(__file__).parent)));out.mkdir(parents=True,exist_ok=True)
root=pathlib.Path(__file__).resolve().parents[1];btok=''
for line in (root/'.env').read_text(encoding='utf-8-sig').splitlines():
 if line.startswith('BRIDGE_TOKEN='):btok=line.split('=',1)[1].strip().strip('\"\'');break
class FT(ctypes.Structure):_fields_=[('low',ctypes.c_uint32),('high',ctypes.c_uint32)]
def ticks(f):return (f.high<<32)+f.low
def cpu():
 a,b,c=FT(),FT(),FT()
 if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(a),ctypes.byref(b),ctypes.byref(c)):raise RuntimeError('GetSystemTimes failed')
 return ticks(a),ticks(b)+ticks(c)
stop=threading.Event();counts={'chase_ok':0,'front_ok':0,'failures':0}
def camera():
 n=0;t=time.monotonic()
 while not stop.is_set():
  for name in (['chase','front'] if n%2==0 else ['chase']):
   try:
    with urllib.request.urlopen('http://127.0.0.1:8000/drone/camera/'+name+('/frame' if name=='chase' else ''),timeout=2) as r:
     data=r.read()
     if not data.startswith(b'\x89PNG'):raise ValueError('invalid PNG')
     counts[name+'_ok']+=1
   except Exception:counts['failures']+=1
  n+=1;stop.wait(max(0,t+n*.5-time.monotonic()))
thread=threading.Thread(target=camera,daemon=True);thread.start();last=cpu();start=time.monotonic();n=0
fields=['utc','elapsed_s','request_ms','cpu_pct','gpu_pct','mode','true_n','true_e','true_d','separation_m','glitch_m','disturbance_active','disturbance_error','telemetry_age_s','heartbeat_age_s','velocity_n','velocity_e','velocity_d','error']
try:
 with (out/f'live-verify-{label}-samples.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();f.flush()
  while True:
   now=datetime.now(timezone.utc);row={'utc':now.isoformat(),'elapsed_s':time.monotonic()-start};t=time.monotonic()
   try:
    req=urllib.request.Request('http://127.0.0.1:8700/state',headers={'X-Bridge-Token':btok})
    with urllib.request.urlopen(req,timeout=2.5) as r:s=json.load(r)
    if not isinstance(s.get('true_ned'),list) or len(s['true_ned'])!=3:raise ValueError('state unavailable')
    row.update({k:s.get(k) for k in fields if k in s})
    for k,v in zip(['true_n','true_e','true_d'],s['true_ned']):row[k]=v
    for k,v in zip(['velocity_n','velocity_e','velocity_d'],s.get('velocity_ned') or []):row[k]=v
   except Exception as e:row['error']=type(e).__name__
   row['request_ms']=(time.monotonic()-t)*1000
   cur=cpu();row['cpu_pct']=100*(1-(cur[0]-last[0])/max(1,cur[1]-last[1]));last=cur
   if n%5==0:
    try:row['gpu_pct']=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=2).stdout.strip()
    except Exception:pass
   w.writerow(row);f.flush();n+=1
   marker=out/f'live-verify-{label}-drift.json'
   if marker.exists():
    drift=json.loads(marker.read_text());ts=datetime.fromisoformat(drift['wall_ts']).replace(tzinfo=timezone.utc)
    if (now-ts).total_seconds()>=60:break
   if (out/f'live-verify-{label}-cancel.json').exists() or time.monotonic()-start>720:break
   time.sleep(max(0,start+n-time.monotonic()))
finally:
 stop.set();thread.join(5);(out/f'live-verify-{label}-camera-counts.json').write_text(json.dumps(counts))
print('Sampler complete',label,n,flush=True)

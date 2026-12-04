"""One-process CPU/GPU/state/camera load measurement; no extra browser or RPC client."""
import argparse,ctypes,time,json,subprocess,concurrent.futures,datetime
from m8s_common import OUT,request
p=argparse.ArgumentParser();p.add_argument('label');p.add_argument('--seconds',type=int,default=60);a=p.parse_args()
class FT(ctypes.Structure):_fields_=[('low',ctypes.c_uint32),('high',ctypes.c_uint32)]
def ticks(x):return (x.high<<32)+x.low
def cpu():
 i,k,u=FT(),FT(),FT()
 if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i),ctypes.byref(k),ctypes.byref(u)):raise RuntimeError('GetSystemTimes failed')
 return ticks(i),ticks(k)+ticks(u)
rows=[];pool=concurrent.futures.ThreadPoolExecutor(3)
def read(path):
 try:return request(path,bridge=True,timeout=2)
 except Exception as e:return {'error':str(e)}
for attempt in range(120):
 if not read('/state').get('error'):break
 time.sleep(1)
else:raise RuntimeError('No fresh state for CPU measurement')
last=cpu();start=time.monotonic()
for n in range(a.seconds):
 t=time.monotonic();row={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
 row['state']=read('/state')
 futures=[pool.submit(read,path) for path in ['/camera/chase/frame','/camera/front']]
 row['cameras']=[f.result() for f in futures]
 cur=cpu();row['cpu_pct']=100*(1-(cur[0]-last[0])/max(1,cur[1]-last[1]));last=cur
 if n%5==0:row['gpu']=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,memory.used','--format=csv,noheader,nounits'],capture_output=True,text=True).stdout.strip()
 rows.append(row);(OUT/(a.label+'.json')).write_text(json.dumps(rows,indent=2))
 time.sleep(max(0,start+n+1-time.monotonic()))
print(a.label,'CPU mean/max',round(sum(r['cpu_pct'] for r in rows)/len(rows),1),round(max(r['cpu_pct'] for r in rows),1),'state failures',sum('error' in r['state'] for r in rows))

"""Independent 1 Hz /drone/state sampler. No M8 runner dependencies."""
import csv,json,time,sys,urllib.request,pathlib,ctypes
from datetime import datetime,timezone
label=sys.argv[1]; out=pathlib.Path(__file__).parent
class FT(ctypes.Structure): _fields_=[('low',ctypes.c_uint32),('high',ctypes.c_uint32)]
def ticks(f): return f.high*2**32+f.low
def cpu():
 a,b,c=FT(),FT(),FT();ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(a),ctypes.byref(b),ctypes.byref(c));return ticks(a),ticks(b)+ticks(c)
import airsim
truth=airsim.MultirotorClient(ip='127.0.0.1',port=41451,timeout_value=1)
last=cpu();start=time.monotonic();n=0
fields=['utc','elapsed_s','request_ms','cpu_pct','mode','true_n','true_e','true_d','separation_m','glitch_m','disturbance_active','disturbance_error','telemetry_age_s','velocity_n','velocity_e','velocity_d','truth_error','error']
with (out/f'live-verify-{label}-samples.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
 while True:
  now=datetime.now(timezone.utc);row={'utc':now.isoformat(),'elapsed_s':time.monotonic()-start};t=time.monotonic()
  try:
   s=json.load(urllib.request.urlopen('http://localhost:8000/drone/state',timeout=2.5))
   if not isinstance(s.get('true_ned'),list) or len(s['true_ned'])!=3:raise ValueError('state unavailable')
   row.update({k:s.get(k) for k in fields if k in s})
   for k,v in zip(['true_n','true_e','true_d'],s.get('true_ned') or []):row[k]=v
  except Exception as e:row['error']=type(e).__name__
  row['request_ms']=(time.monotonic()-t)*1000
  try:
   v=truth.simGetGroundTruthKinematics(vehicle_name='Drone1').linear_velocity
   row.update(velocity_n=v.x_val,velocity_e=v.y_val,velocity_d=v.z_val)
  except Exception as e:row['truth_error']=type(e).__name__
  cur=cpu();row['cpu_pct']=100*(1-(cur[0]-last[0])/max(1,cur[1]-last[1]));last=cur
  w.writerow(row);f.flush();n+=1
  marker=out/f'live-verify-{label}-drift.json'
  if marker.exists():
   drift=json.loads(marker.read_text());ts=datetime.fromisoformat(drift['wall_ts']).replace(tzinfo=timezone.utc)
   if (now-ts).total_seconds()>=60:break
  if time.monotonic()-start>720:break
  time.sleep(max(0,start+n-time.monotonic()))
print('Sampler complete',label,n,flush=True)

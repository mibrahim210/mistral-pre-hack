import ctypes,time,pathlib,subprocess,socket,json,os,urllib.request,argparse
parser=argparse.ArgumentParser();parser.add_argument('--fps',type=int,choices=[20,30],default=30);args=parser.parse_args()
R=pathlib.Path(__file__).resolve().parents[1]; os.chdir(R)
marker=R/'m8_out/verify-stop'
if marker.exists():marker.unlink()
lease=ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
if not lease: raise RuntimeError('sleep lease failed')
(R/'m8_out/verify-lease.json').write_text(json.dumps({'pid':os.getpid(),'active':True}))
ps=[]
def start(args,name):
 f=open(R/('m8_out/verify-'+name+'.log'),'w'); p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=f,stderr=f,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP); ps.append(p); (R/'m8_out/verify-processes.json').write_text(json.dumps({str(x.pid):x.poll() for x in ps})); return p
def waitport(port,timeout):
 t=time.monotonic()+timeout
 while time.monotonic()<t:
  try:
   with socket.create_connection(('127.0.0.1',port),1): return
  except OSError: time.sleep(1)
 raise RuntimeError('port not ready '+str(port))
try:
 air=start([r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark.exe','-windowed','-ResX=960','-ResY=900',f'-ExecCmds=t.MaxFPS {args.fps},r.SetRes 960x900w'],'airsim')
 waitport(41451,120); print('AirSim RPC ready; sleep lease held',flush=True)
 sitl=start(['wsl','-d','Ubuntu-22.04','-u','ardu','--','env','PYTHONUNBUFFERED=1','bash','/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'],'sitl')
 time.sleep(25)
 bridge=start([str(R/'.venv-airsim/Scripts/python.exe'),'-u','-m','drone_bridge.bridge'],'bridge')
 waitport(8700,90)
 cfg={}
 for line in (R/'.env').read_text(encoding='utf-8-sig').splitlines():
  k,sep,v=line.partition('=')
  if sep:cfg[k.strip()]=v.strip().strip('\"\'')
 deadline=time.monotonic()+90
 while True:
  try:
   req=urllib.request.Request('http://127.0.0.1:8700/state',headers={'X-Bridge-Token':cfg['BRIDGE_TOKEN']})
   state=json.load(urllib.request.urlopen(req,timeout=3))
   if state.get('sitl_ok') and state.get('true_ned'):break
  except Exception:pass
  if time.monotonic()>deadline:raise RuntimeError('fresh simulation state not ready')
  time.sleep(1)
 print('SITL and bridge ready with fresh identity and truth',flush=True)
 while not (R/'m8_out/verify-stop').exists():
  (R/'m8_out/verify-processes.json').write_text(json.dumps({str(p.pid):p.poll() for p in ps}))
  time.sleep(1)
finally:
 # AirSim FIRST; then only the SITL processes launched by this simulation.
 subprocess.run(['powershell','-NoProfile','-Command',"Get-Process -Name '*AbandonedPark*' -ErrorAction SilentlyContinue | Stop-Process -Force"],capture_output=True)
 subprocess.run(['wsl','-d','Ubuntu-22.04','-u','ardu','--','bash','-lc',"pkill -f '[s]im_vehicle.py|[a]rducopter|[m]avproxy.py'"],capture_output=True)
 for p in reversed(ps):
  if p.poll() is None:subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],capture_output=True)
 ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
 (R/'m8_out/verify-lease.json').write_text(json.dumps({'pid':os.getpid(),'active':False}))
 print('Simulator stopped; lease released',flush=True)

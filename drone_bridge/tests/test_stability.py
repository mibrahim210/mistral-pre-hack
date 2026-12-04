"""Cosmetic trace bounds and shared transport concurrency, without flight commands."""
import threading,time
from types import SimpleNamespace
import pytest
from drone_bridge.mav import AirSimTransport,AirSimTruth

@pytest.mark.parametrize('serialize', [False,True])
def test_shared_transport_prevents_overlap_only_when_enabled(serialize):
 active=0;maximum=0;guard=threading.Lock();start=threading.Barrier(6);events=[]
 class RPC:
  def call(self):
   nonlocal active,maximum
   with guard:active+=1;maximum=max(maximum,active)
   time.sleep(.015)
   with guard:active-=1
 transport=AirSimTransport(serialize,lambda **e:events.append(e))
 clients=[transport.wrap(RPC(),'camera'),transport.wrap(RPC(),'truth')]
 def run(i):
  start.wait()
  for _ in range(3):clients[i%2].call()
 threads=[threading.Thread(target=run,args=(i,)) for i in range(6)]
 for t in threads:t.start()
 for t in threads:t.join(5);assert not t.is_alive()
 assert maximum==1 if serialize else maximum>1
 assert len([e for e in events if e['event']=='airsim_rpc_begin'])==18
 assert len([e for e in events if e['event']=='airsim_rpc_end'])==18
 assert all('args' not in e and 'kwargs' not in e for e in events)

class Plot:
 def __init__(self):self.calls=[];self.markers=[];self.flushes=0
 def simPlotLineStrip(self,points,*args,**kwargs):self.calls.append(points);self.markers.append(points)
 def simFlushPersistentMarkers(self):self.markers=[];self.flushes+=1

@pytest.mark.parametrize('mode',['on','off','throttled'])
def test_trace_mode_has_bounded_replace_or_preserves_default(mode,monkeypatch):
 now=[0.0];monkeypatch.setattr('drone_bridge.mav.time.perf_counter',lambda:now[0])
 truth=AirSimTruth(None,traces=mode);plot=Plot();airsim=SimpleNamespace(Vector3r=lambda *p:p)
 for i in range(100):
  now[0]=i*.02
  truth._render_traces(plot,airsim,([i-1,0,0],[i-1,1,0]),[i,0,0],[i,1,0])
 if mode=='on':assert len(plot.calls)==200 and plot.flushes==0
 elif mode=='off':assert plot.calls==[] and len(truth._traces)==0
 else:
  assert plot.flushes==2
  assert len(truth._traces)==60
  assert len(plot.markers)==2
  assert max(map(len,plot.calls))<=61


def test_invalid_trace_mode_rejected():
 with pytest.raises(ValueError):AirSimTruth(None,traces='invalid')

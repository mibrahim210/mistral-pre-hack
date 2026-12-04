"""Fail-closed measurement reduction: no null ACKs or incomplete maxima."""
import csv,json,math,sys,pathlib,statistics,os
from datetime import datetime,timezone
OUT=pathlib.Path(os.environ.get('M8_VERIFY_OUT',str(pathlib.Path(__file__).parent)))

def utc(s):return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()
def reduce(label):
 events=json.loads((OUT/f'live-verify-{label}-events.json').read_text())
 with (OUT/f'live-verify-{label}-samples.csv').open(newline='',encoding='utf-8-sig') as sample_file:
  rows=list(csv.DictReader(sample_file))
 hover=json.loads((OUT/f'live-verify-{label}-hover.json').read_text())['true_ned']
 def event(name):
  found=[e for e in events if e['event']==name]
  if len(found)!=1:raise ValueError(f'{label}: expected exactly one {name}, got {len(found)}')
  return found[0]
 drift=utc(event('disturbance_started')['wall_ts'])
 def finite_state(r):
  try:return not r['error'] and all(math.isfinite(float(r[k])) for k in ['true_n','true_e','separation_m'])
  except (ValueError,TypeError,KeyError):return False
 valid=[r for r in rows if finite_state(r)]
 errors=[]
 if event('disturbance_started')['detail'].get('ok') is not True:errors.append('bridge did not accept disturbance start')
 if not valid:raise ValueError('no valid state samples')
 times=[utc(r['utc']) for r in valid]
 if times[0]>utc(event('run_started')['wall_ts'])+1.5:errors.append('sampler started after replay start')
 if times[-1]<drift+60:errors.append('missing coverage through drift +60 s')
 gaps=[b-a for a,b in zip(times,times[1:])]
 if max(gaps,default=0)>1.5:errors.append('valid-sample gap >1.5 s')
 if any(r['disturbance_error'] for r in rows):errors.append('disturbance error in sampled state')
 def disp(r):return math.hypot(float(r['true_n'])-hover[0],float(r['true_e'])-hover[1])
 def at(seconds):
  r=min(valid,key=lambda r:abs(utc(r['utc'])-drift-seconds));delta=utc(r['utc'])-drift-seconds
  if abs(delta)>1.5:
   errors.append(f'no sample within 1.5 s of +{seconds}')
   return {'status':'unavailable','nearest_sample_offset_s':delta}
  return {'m':disp(r),'sample_offset_s':delta}
 decision=event('approved' if label=='A' else 'rejected')
 metrics={'run_id':event('disturbance_started')['run_id'],'alert_to_proposal_s':utc(event('proposed')['wall_ts'])-utc(event('alert_raised')['wall_ts']),
 'decision_minus_drift_s':utc(decision['wall_ts'])-drift,'samples':len(rows),'valid_samples':len(valid),'failed_samples':len(rows)-len(valid),
 'max_valid_gap_s':max(gaps,default=0),'coverage_after_drift_s':times[-1]-drift,
 'observed_max_separation_m':max(float(r['separation_m']) for r in valid if r['separation_m']),
 'observed_max_horizontal_displacement_m':max(map(disp,valid)),
 'displacement_plus30':at(30),'displacement_plus60':at(60),
 'cpu_mean_pct':statistics.mean(float(r['cpu_pct']) for r in rows),'cpu_max_pct':max(float(r['cpu_pct']) for r in rows)}
 if label=='A':
  for ev,key in [('ack_accepted','ack_ms'),('mode_observed','observed_ms')]:
   value=event(ev)['detail'].get(key)
   if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:raise ValueError(f'missing finite {key} in {ev}.detail')
   metrics[key]=value
  t=utc(event('mode_observed')['wall_ts']);r=min(valid,key=lambda r:abs(utc(r['utc'])-t))
  if abs(utc(r['utc'])-t)<=1.5 and all(r.get(k) not in (None,'') for k in ['velocity_n','velocity_e','velocity_d']):
   metrics['velocity_near_mode_observation']={k:r[k] for k in ['utc','velocity_n','velocity_e','velocity_d']}
  else:metrics['velocity_near_mode_observation']={'status':'unavailable'}
 else:
  if any(e['event'] in ['dispatching','ack_accepted','mode_observed'] for e in events):errors.append('reject run dispatched a command')
  metrics.update(ack_ms='N/A: rejected; no dispatch',observed_ms='N/A: rejected; no dispatch')
 bridge=[]
 for log in sorted(pathlib.Path(os.environ.get('M8_VERIFY_LOGS',str(OUT.parent/'logs'))).glob('bridge-*.jsonl')):
  records=[json.loads(line) for line in log.read_text().splitlines()]
  starts=[i for i,e in enumerate(records) if e.get('event')=='disturbance_started' and e.get('run_id')==metrics['run_id']]
  for start in starts:
   for e in records[start:]:
    if bridge and e.get('event')=='disturbance_started':break
    bridge.append(e)
    if e.get('event')=='disturbance_restored':break
 steps=[e['metres'] for e in bridge if e.get('event')=='disturbance_step']
 metrics['ramp_steps']=len(steps);metrics['ramp_max_m']=max(steps,default=0)
 metrics['restore_observed']=any(e.get('event')=='disturbance_restored' for e in bridge)
 if steps!=[x*0.5 for x in range(1,31)]:errors.append('bridge log does not confirm all 30 steps to 15 m')
 if any(e.get('event')=='disturbance_error' for e in bridge):errors.append('bridge disturbance_error')
 if not metrics['restore_observed']:errors.append('restore not confirmed in bridge log')
 metrics['complete']=not errors;metrics['errors']=errors
 # An incomplete run may expose observed lower bounds, never a purported full maximum.
 if not errors:
  metrics['max_separation_m']=metrics.pop('observed_max_separation_m')
  metrics['max_horizontal_displacement_m']=metrics.pop('observed_max_horizontal_displacement_m')
 return metrics
if __name__=='__main__':
 try:
  value=reduce(sys.argv[1]);(OUT/f'live-verify-{sys.argv[1]}-summary.json').write_text(json.dumps(value,indent=2));print(json.dumps(value,indent=2));sys.exit(0 if value['complete'] else 2)
 except Exception as exc:print('INCOMPLETE:',str(exc));sys.exit(2)

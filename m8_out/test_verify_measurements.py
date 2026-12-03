import csv,json,tempfile,unittest,pathlib,importlib.util
spec=importlib.util.spec_from_file_location('measure',pathlib.Path(__file__).with_name('verify_measurements.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from datetime import datetime,timezone,timedelta
class MeasurementChecks(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name);m.OUT=self.root/'m8_out';m.OUT.mkdir();(self.root/'logs').mkdir();self.t=datetime(2026,1,1,tzinfo=timezone.utc)
  self.events=[{'event':e,'run_id':'r','wall_ts':(self.t+timedelta(seconds=s)).isoformat(),'detail':d} for e,s,d in [('run_started',-25,{}),('alert_raised',-20,{}),('proposed',-10,{}),('approved',-9,{}),('ack_accepted',-8,{'ack_ms':27.7}),('mode_observed',-8,{'observed_ms':248.8}),('disturbance_started',0,{'ok':True})]]
  self.rows=[{'utc':(self.t+timedelta(seconds=i)).isoformat(),'true_n':i/10,'true_e':0,'true_d':-20,'error':'','disturbance_error':'','separation_m':min(15,i/2),'cpu_pct':50} for i in range(-25,62)]
  self.bridge=[{'event':'disturbance_started','run_id':'r'}]+[{'event':'disturbance_step','metres':x/2} for x in range(1,31)]+[{'event':'disturbance_restored'}]
 def write(self):
  (m.OUT/'live-verify-A-events.json').write_text(json.dumps(self.events));(m.OUT/'live-verify-A-hover.json').write_text(json.dumps({'true_ned':[0,0,-20]}))
  with (m.OUT/'live-verify-A-samples.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=self.rows[0]);w.writeheader();w.writerows(self.rows)
  (self.root/'logs/bridge-test.jsonl').write_text('\n'.join(map(json.dumps,self.bridge)))
 def test_reads_timings_from_event_details(self):
  self.write();x=m.reduce('A');self.assertTrue(x['complete']);self.assertEqual(x['ack_ms'],27.7);self.assertEqual(x['observed_ms'],248.8);self.assertEqual(x['max_separation_m'],15)
 def test_missing_ack_fails_instead_of_null(self):
  next(e for e in self.events if e['event']=='ack_accepted')['detail']={};self.write()
  with self.assertRaisesRegex(ValueError,'ack_ms'):m.reduce('A')
 def test_truncated_coverage_never_claims_full_maximum(self):
  self.rows=self.rows[:40];self.write();x=m.reduce('A');self.assertFalse(x['complete']);self.assertNotIn('max_separation_m',x);self.assertNotIn('m',x['displacement_plus60'])
 def test_failed_ramp_never_claims_full_maximum(self):
  self.bridge=self.bridge[:6]+[{'event':'disturbance_error','error':'stale identity'},{'event':'disturbance_restored'}];self.write();x=m.reduce('A');self.assertFalse(x['complete']);self.assertNotIn('max_separation_m',x)
if __name__=='__main__':unittest.main()

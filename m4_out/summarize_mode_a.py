"""Summarize measured simulator data; does not send flight commands."""
import csv
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parent
run = root / 'attempt4-mode-a-run6'
rows = list(csv.DictReader((run/'drift.csv').open(newline='')))
config = json.loads((run/'experiment_config.json').read_text())
events = json.loads((run/'mode_changes.json').read_text())
resources = json.loads((root/'attempt4_mode_a_flight6_resources.json').read_text(encoding='utf-8-sig'))
state = json.loads((root/'attempt4_final_state.json').read_text())

def stats(values):
    values = list(values)
    return dict(min=min(values), mean=sum(values)/len(values), max=max(values))

phases = {}
for phase in dict.fromkeys(r['phase'] for r in rows):
    data = [r for r in rows if r['phase'] == phase]
    phases[phase] = dict(
        samples=len(data), first_utc=data[0]['utc'], last_utc=data[-1]['utc'],
        modes=dict(Counter(r['actual_mode'] for r in data)),
        rc3_pwm=dict(Counter(r['rc3_input_pwm'] for r in data)),
        true_height_above_launch_m=stats(config['ground_z']-float(r['true_d']) for r in data),
        relative_altitude_m=stats(float(r['relative_alt_m']) for r in data),
        fused_separation_m=stats(float(r['separation_horizontal_m']) for r in data),
        raw_gps_separation_m=stats(float(r['raw_separation_horizontal_m']) for r in data),
        first_true_ned=[float(data[0][k]) for k in ('true_n','true_e','true_d')],
        last_true_ned=[float(data[-1][k]) for k in ('true_n','true_e','true_d')],
        last_fused_separation_m=float(data[-1]['separation_horizontal_m']),
        last_raw_gps_separation_m=float(data[-1]['raw_separation_horizontal_m']))
baseline = [r for r in rows if r['phase']=='baseline'][-1]
ramp = [r for r in rows if r['phase']=='glitch_ramp'][-1]
displacement = math.hypot(float(ramp['true_n'])-float(baseline['true_n']),
                          float(ramp['true_e'])-float(baseline['true_e']))
latencies = []
for e in events:
    if 'mode' not in e:
        continue
    sent = datetime.fromisoformat(e['sent_utc'])
    latencies.append(dict(mode=e['mode'], sent_utc=e['sent_utc'],
        ack_utc=e['ack_utc'], observed_utc=e['observed_utc'], ack_result=e['ack_result'],
        ack_latency_utc_ms=(datetime.fromisoformat(e['ack_utc'])-sent).total_seconds()*1000,
        observed_latency_utc_ms=(datetime.fromisoformat(e['observed_utc'])-sent).total_seconds()*1000,
        original_monotonic_ack_s=e['ack_latency_s'],
        original_monotonic_observed_s=e['heartbeat_latency_s']))
metrics = {
    'cpu_percent': [r['cpu_percent'] for r in resources],
    'gpu_percent': [float(r['gpu_percent_memory_used_total_mib'].split(',')[0]) for r in resources],
    'gpu_vram_mib': [float(r['gpu_percent_memory_used_total_mib'].split(',')[1]) for r in resources],
    'unreal_working_set_mib': [r['unreal_working_set_bytes']/2**20 for r in resources]}
summary = dict(decision='Mode A', samples=len(rows), phases=phases,
    true_horizontal_displacement_during_ramp_m=displacement,
    mode_latencies=latencies,
    latency_method='UTC timestamp differences; original GetTickCount64 data has 15.625 ms resolution. Future runs use perf_counter.',
    resources=dict(samples=len(resources), first_time=resources[0]['time'],
                   last_time=resources[-1]['time'], metrics={k:stats(v) for k,v in metrics.items()}),
    final_state=state,
    note='LAND contacted raised BP_DaisyTop_Rotating_536 scenery and disarmed; not a landing on the original terrain plane.')
for r in rows:
    for k in ('true_n','true_e','true_d','reported_n','reported_e','separation_horizontal_m'):
        if not math.isfinite(float(r[k])):
            raise ValueError(f'Non-finite measured data: {k}')
(root/'mode_a_summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False)+'\n')
print(json.dumps(summary, indent=2, allow_nan=False))

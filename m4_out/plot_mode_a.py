"""Plot measured Mode A samples. Run with Ubuntu-22.04's installed Matplotlib."""
import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parent
run = root/'attempt4-mode-a-run6'
rows = list(csv.DictReader((run/'drift.csv').open(newline='')))
data = [r for r in rows if r['phase'] in ('baseline','glitch_ramp','alt_hold')]
base = [r for r in data if r['phase']=='baseline'][-1]
t = [float(r['elapsed_s'])-float(base['elapsed_s']) for r in data]
true = [float(r['true_n'])-float(base['true_n']) for r in data]
reported = [float(r['reported_n'])-float(base['reported_n']) for r in data]
sep = [float(r['separation_horizontal_m']) for r in data]
raw = [float(r['raw_separation_horizontal_m']) for r in data]
ramp = [i for i,r in enumerate(data) if r['phase']=='glitch_ramp']
fig, ax = plt.subplots(1,2,figsize=(12,4.6))
ax[0].plot(t,true,color='#c62828',linewidth=2.5,label='True position (AirSim)')
ax[0].plot(t,reported,color='#1565c0',linewidth=2.5,label='Reported position (fused)')
ax[0].set_ylabel('North change from baseline (m)')
ax[0].set_title('Drone drifts while LOITER holds reported position')
ax[1].plot(t,sep,color='#1565c0',linewidth=2.5,label='True vs GLOBAL_POSITION_INT')
ax[1].plot(t,raw,color='#424242',linestyle='--',linewidth=1.6,label='True vs GPS_RAW_INT')
ax[1].set_ylabel('Horizontal separation (m)')
ax[1].set_title('Measured divergence under the GPS offset ramp')
for a in ax:
    a.axvspan(t[ramp[0]],t[ramp[-1]],color='#eeeeee',zorder=-1)
    a.set_xlabel('Seconds from end of baseline')
    a.grid(alpha=0.25)
    a.legend(loc='best',fontsize=9)
fig.suptitle('M4 — measured ArduCopter SITL / AirSim GPS response',fontsize=14)
fig.text(0.5,0.01,'Shaded: 30 steps of 0.5 m offset; altitude held near 20 m. Fused position is distinct from raw GPS.',ha='center',fontsize=9)
fig.tight_layout(rect=(0,0.04,1,0.94))
fig.savefig(root/'drift_plot.png',dpi=150)
fig.savefig(root/'drift_plot.svg')
print(root/'drift_plot.png')

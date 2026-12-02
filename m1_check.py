"""
M1 check: parse ONE real Jammertest RINEX file and plot it.

Usage (Python 3.10+):
    pip install georinex xarray matplotlib pyarrow      (pandas, numpy already present)
    python m1_check.py data/raw/JT25_xxx.25o --gt-start 2025-09-16T10:05:00 --gt-end 2025-09-16T10:15:00

--gt-start / --gt-end : ground-truth interference window, in the SAME time scale as the RINEX
                        epochs (RINEX observation times are usually GPS time; GPS = UTC + 18 s).
--meas                : C/N0 observable to use (default S1C; the script lists alternatives).
--out-dir             : output folder (default ./m1_out), so nothing is written into the dataset.
Outputs: <out-dir>/<file>_m1.png (plot) and <file>_m1.parquet (1 Hz table), plus a printed report.
"""
import georinex as gr
import matplotlib.pyplot as plt
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")


def read_header(path: Path) -> dict:
    """Read the RINEX header lines we care about, without parsing the body."""
    info = {"version": None, "interval": None,
            "obs_types": {}, "first_obs": None}
    opener = open
    if path.suffix == ".gz":
        import gzip
        opener = gzip.open
    with opener(path, "rt", errors="replace") as f:
        last_sys = None
        for line in f:
            label = line[60:].strip()
            if label == "RINEX VERSION / TYPE":
                info["version"] = line[:9].strip()
            elif label == "INTERVAL":
                info["interval"] = float(line[:10])
            elif label == "TIME OF FIRST OBS":
                info["first_obs"] = " ".join(
                    line[:43].split()) + " " + line[48:51].strip()
            elif label == "SYS / # / OBS TYPES":
                if line[0] != " ":
                    last_sys = line[0]
                    info["obs_types"][last_sys] = line[7:60].split()
                elif last_sys:
                    info["obs_types"][last_sys] += line[7:60].split()
            elif label == "END OF HEADER":
                break
    return info


def read_epoch_times(path: Path) -> pd.DatetimeIndex:
    """Every epoch the receiver wrote, from the raw RINEX 3 '>' record lines.
    georinex drops epochs with no selected observable, so presence must come from the file itself."""
    opener = open
    if path.suffix == ".gz":
        import gzip
        opener = gzip.open
    times = []
    with opener(path, "rt", errors="replace") as f:
        in_header = True
        for line in f:
            if in_header:
                in_header = "END OF HEADER" not in line
                continue
            if line.startswith(">"):
                p = line[1:].split()
                times.append(f"{p[0]}-{int(p[1]):02d}-{int(p[2]):02d} "
                             f"{int(p[3]):02d}:{int(p[4]):02d}:{float(p[5]):06.3f}")
    return pd.DatetimeIndex(pd.to_datetime(times)).floor("1s").unique()


def ramp_report(df: pd.DataFrame, gt_start, gt_end) -> str:
    """How fast does C/N0 fall at the start of the ground-truth window? Decides scenario choice."""
    s = df["avg_cn0"].rolling("5s").mean()
    before = s[gt_start - pd.Timedelta("60s"): gt_start]
    during = s[gt_start: gt_end]
    if before.dropna().empty or during.dropna().empty:
        return "Ramp: not enough data around the ground-truth window."
    base, trough = before.median(), during.quantile(0.05)
    drop = base - trough
    if drop < 3:
        return (f"Ramp: no clear C/N0 drop ({drop:.1f} dB). Possible spoofing or weak interference; "
                "check cn0_std and sat_count instead.")
    t10 = during[during < base - 0.1 * drop].index.min()
    t90 = during[during < base - 0.9 * drop].index.min()
    if pd.isna(t10) or pd.isna(t90):
        return f"Ramp: drop of {drop:.1f} dB, but the 10%/90% crossings were not found."
    ramp_s = (t90 - t10).total_seconds()
    kind = "STEP onset (lead time will be ~0 s)" if ramp_s < 5 else "GRADUAL onset (good for forecasting)"
    return (f"Ramp: baseline {base:.1f} -> trough {trough:.1f} dB-Hz (drop {drop:.1f} dB); "
            f"10%->90% in {ramp_s:.0f} s => {kind}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rinex", type=Path)
    ap.add_argument("--meas", default="S1C")
    ap.add_argument("--gt-start")
    ap.add_argument("--gt-end")
    ap.add_argument("--out-dir", type=Path, default=Path("m1_out"),
                    help="where the plot and parquet go (never next to the dataset file)")
    a = ap.parse_args()
    a.out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Header: does the file even have C/N0?
    hdr = read_header(a.rinex)
    print(f"RINEX version : {hdr['version']}")
    print(f"Interval      : {hdr['interval']} s")
    print(f"First obs     : {hdr['first_obs']}")
    for sys_, types in hdr["obs_types"].items():
        snr = [t for t in types if t.startswith("S")]
        print(
            f"System {sys_}     : {len(types)} observables, C/N0 (S*) = {snr}")
    if not any(a.meas in t for t in hdr["obs_types"].values()):
        sys.exit(
            f"STOP: {a.meas} not in this file. Re-run with --meas set to one of the S* codes above.")

    # 2. Load only the C/N0 observable for GPS + Galileo (fast).
    obs = gr.load(a.rinex, use={"G", "E"}, meas=[a.meas])
    # rows = epochs, cols = satellites
    cn0 = obs[a.meas].to_pandas()
    cn0.index = pd.to_datetime(cn0.index)
    print(f"Epochs loaded : {len(cn0)}  satellites seen: {cn0.shape[1]}")

    # 3. Per-epoch features. Empty C/N0 stays empty (never 0).
    per_epoch = pd.DataFrame({
        "avg_cn0": cn0.mean(axis=1),
        "min_cn0": cn0.min(axis=1),
        "cn0_std": cn0.std(axis=1),
        "sat_count": cn0.notna().sum(axis=1).astype(float),
    })

    # 4. 1 Hz grid over the file's full span.
    #    gap    = the receiver wrote no epoch in that second (from the raw '>' lines);
    #    no_obs = an epoch exists but has no usable G/E observable (georinex dropped it or it is empty).
    epochs = read_epoch_times(a.rinex)
    grid = pd.date_range(epochs.min(), epochs.max(), freq="1s")
    df = per_epoch.resample("1s").agg({"avg_cn0": "mean", "min_cn0": "min",
                                       "cn0_std": "mean", "sat_count": "max"}).reindex(grid)
    present = pd.Series(grid.isin(epochs), index=grid)
    df["gap"] = (~present).astype("uint8")
    no_obs = present & (df["sat_count"].isna() | (df["sat_count"] == 0))
    df["no_obs"] = no_obs.astype("uint8")
    # zero usable satellites, a fact; C/N0 stays empty
    df.loc[no_obs, "sat_count"] = 0.0
    df.loc[df["gap"] == 1, "sat_count"] = np.nan
    print(f"Raw epochs    : {len(epochs)} written by the receiver")

    # 5. Report.
    dur = (df.index[-1] - df.index[0]).total_seconds()
    print("\n--- M1 report ---")
    print(
        f"Span          : {df.index[0]} -> {df.index[-1]}  ({dur/60:.1f} min, {len(df)} rows at 1 Hz)")
    print(f"Gap seconds   : {int(df['gap'].sum())} ({df['gap'].mean():.1%})")
    print(
        f"No-obs seconds: {int(df['no_obs'].sum())} ({df['no_obs'].mean():.1%})")
    print(f"avg C/N0      : median {df['avg_cn0'].median():.1f}, min {df['avg_cn0'].min():.1f}, "
          f"max {df['avg_cn0'].max():.1f} dB-Hz")
    print(
        f"Satellites    : median {df['sat_count'].median():.0f}, min {df['sat_count'].min():.0f}")

    gt_start = pd.Timestamp(a.gt_start) if a.gt_start else None
    gt_end = pd.Timestamp(a.gt_end) if a.gt_end else None
    if gt_start is not None and gt_end is not None:
        if gt_end < df.index[0] or gt_start > df.index[-1]:
            print(
                "WARNING: ground-truth window is outside the file span. Check time scale (GPS vs UTC vs local).")
        else:
            print(ramp_report(df, gt_start, gt_end))

    # 6. Plot: 3 panels, ground-truth window shaded, gaps marked.
    fig, ax = plt.subplots(3, 1, figsize=(13, 8), sharex=True)
    ax[0].plot(df.index, df["avg_cn0"], lw=1, label="avg C/N0")
    ax[0].plot(df.index, df["min_cn0"], lw=0.8, alpha=0.6, label="min C/N0")
    ax[0].set_ylabel("dB-Hz")
    ax[0].legend(loc="lower left")
    ax[1].plot(df.index, df["sat_count"], lw=1)
    ax[1].set_ylabel("satellites")
    ax[2].plot(df.index, df["cn0_std"], lw=1)
    ax[2].set_ylabel("C/N0 spread")
    for axis in ax:
        if gt_start is not None and gt_end is not None:
            axis.axvspan(gt_start, gt_end, alpha=0.15, label="ground truth")
        gaps = df.index[df["gap"] == 1]
        if len(gaps):
            axis.plot(gaps, [axis.get_ylim()[0]] *
                      len(gaps), "|", ms=6, alpha=0.5)
    ax[0].set_title(f"M1: {a.rinex.name} ({a.meas})")
    fig.tight_layout()
    png = a.out_dir / (a.rinex.stem + "_m1.png")
    fig.savefig(png, dpi=120)

    out = a.out_dir / (a.rinex.stem + "_m1.parquet")
    df.reset_index(names="ts").to_parquet(out, index=False)
    print(f"\nSaved plot -> {png}\nSaved table -> {out}")


if __name__ == "__main__":
    main()

import pandas as pd
runs = {
  "2.1.1": ("m1_out/JT25_2.1.1_S_MF_m1.parquet", "2025-09-17 07:00:18", "2025-09-17 07:22:00"),
  "1.8.1": ("m1_out/JT25_1.8.1_J_MF_m1.parquet", "2025-09-15 14:30:18", "2025-09-15 15:45:18"),
}
for name, (path, start, end) in runs.items():
    df = pd.read_parquet(path).set_index("ts")
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    pre = df[:start - pd.Timedelta("1s")]
    base_sats = pre["sat_count"].median()
    cn0_5s = df["avg_cn0"].rolling("5s").mean()
    low = (df["sat_count"] < 0.8 * base_sats).astype(int)
    sustained = low.rolling("10s").min() == 1          # below 80% for 10 s in a row
    hit = sustained[start:end]
    t = hit[hit].index.min()
    print(f"--- {name} ---")
    print(f"pre-roll: {len(pre)} s, baseline sats {base_sats:.0f}, "
          f"baseline C/N0 {pre['avg_cn0'].median():.1f} dB-Hz")
    if pd.isna(t):
        print("satellite count never stayed below 80% of baseline in the window")
    else:
        t0 = t - pd.Timedelta("9s")
        print(f"sats first below 80% (sustained 10 s) at {t0}; "
              f"5 s C/N0 there = {cn0_5s.asof(t0):.1f} dB-Hz; "
              f"{(t0 - start).total_seconds():.0f} s after window start")
    w = df[start:end]
    capture = w[(w["avg_cn0"] > pre["avg_cn0"].median() + 5) & (w["sat_count"] <= 5)]
    print(f"possible capture seconds (C/N0 > baseline+5 dB with <=5 sats): {len(capture)}")

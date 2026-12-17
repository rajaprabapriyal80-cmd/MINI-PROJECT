"""Generates synthetic purchase_orders.csv (no real data)."""
import numpy as np, pandas as pd
rng = np.random.default_rng(42)
# supplier: (orders, p_on_time, reject_rate, base_price)
prof = {"Apex Components": (40, .95, .010, 52), "BrightEdge Industrial": (38, .82, .025, 47),
        "Cobalt Supply Co": (36, .70, .050, 44), "Delta Fasteners": (32, .90, .020, 49),
        "Evergreen Packaging": (30, .60, .035, 45), "Fusion Metals": (1, 1.0, .0, 58)}
rows, n = [], 1
for s, (k, pot, rej, price) in prof.items():
    for _ in range(k):
        od = pd.Timestamp("2026-07-01") + pd.Timedelta(days=int(rng.integers(0, 85)))
        exp = od + pd.Timedelta(days=int(rng.integers(7, 21)))
        late = 0 if rng.random() < pot else int(rng.integers(1, 9))
        rec = exp + pd.Timedelta(days=late - int(rng.integers(0, 3) if late == 0 else 0))
        u = int(rng.integers(50, 500))
        rows.append([f"PO{n:04d}", s, od.date(), exp.date(), rec.date(), u,
                     int(rng.binomial(u, rej)), round(price * rng.uniform(.95, 1.05), 2)]); n += 1
df = pd.DataFrame(rows, columns=["po_id","supplier","order_date","expected_date","received_date",
                                 "units_ordered","units_rejected","unit_price"])
# 8 recent orders not yet received (blank received_date / units_rejected)
idx = rng.choice(df.index[df.supplier != "Fusion Metals"], 8, replace=False)
df.loc[idx, ["order_date", "expected_date"]] = [[pd.Timestamp("2026-11-25").date(), pd.Timestamp("2026-12-20").date()]] * 8
df.loc[idx, ["received_date", "units_rejected"]] = np.nan
df = df.sample(frac=1, random_state=1).reset_index(drop=True)
df.to_csv("data/purchase_orders.csv", index=False)
print(len(df), "rows")

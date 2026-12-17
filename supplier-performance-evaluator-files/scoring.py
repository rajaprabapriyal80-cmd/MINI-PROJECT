"""Supplier scoring. All numbers are computed with pandas - the LLM never ranks or counts."""
import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ["po_id", "supplier", "order_date", "expected_date", "received_date",
                    "units_ordered", "units_rejected", "unit_price"]
WEIGHTS = {"delivery": 0.40, "quality": 0.35, "cost": 0.25}

FORMULA_TEXT = """
**Overall score (0-100) = 0.40 x Delivery + 0.35 x Quality + 0.25 x Cost**

- **Delivery score** = on-time rate x 100, where on-time rate = received orders delivered on/before `expected_date` / received orders
- **Quality score** = (1 - rejection rate) x 100, where rejection rate = total `units_rejected` / total `units_ordered` (received orders)
- **Cost score** = min-max scaled average price across suppliers: cheapest = 100, most expensive = 0
  (average price is unit-weighted: sum(price x units) / sum(units))
- Orders **not yet received** are excluded from delivery and quality metrics (reported as *pending*).
- Ranking = sort by overall score, highest first. **AI never changes the ranking.**
"""


class DataError(ValueError):
    """Raised for a wrong or empty input file."""


def load_and_validate(df: pd.DataFrame):
    """Validate columns, coerce types, drop unusable rows. Returns (clean_df, notes)."""
    if df is None or df.empty:
        raise DataError("The file is empty. Please upload a CSV with purchase-order rows.")
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise DataError(f"Missing required column(s): {', '.join(missing)}. "
                        f"Expected: {', '.join(REQUIRED_COLUMNS)}.")
    df = df[REQUIRED_COLUMNS]
    for c in ["order_date", "expected_date", "received_date"]:
        df[c] = pd.to_datetime(df[c], errors="coerce")
    for c in ["units_ordered", "units_rejected", "unit_price"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["supplier"] = df["supplier"].astype(str).str.strip()

    n0 = len(df)
    received = df["received_date"].notna()
    bad = (
        df["supplier"].isin(["", "nan"]) | df["order_date"].isna() | df["expected_date"].isna()
        | df["units_ordered"].isna() | (df["units_ordered"] <= 0)
        | df["unit_price"].isna() | (df["unit_price"] < 0)
        | (received & (df["units_rejected"].isna() | (df["units_rejected"] < 0)
                       | (df["units_rejected"] > df["units_ordered"])))
        | (received & (df["received_date"] < df["order_date"]))
    )
    clean = df[~bad].reset_index(drop=True)
    notes = []
    if bad.sum():
        notes.append(f"{int(bad.sum())} of {n0} rows were skipped because of invalid or missing values.")
    if clean.empty:
        raise DataError("No valid rows remain after validation. Check dates and numeric columns.")
    return clean, notes


def compute_scorecard(df: pd.DataFrame) -> pd.DataFrame:
    """Per-supplier metrics + weighted score + rank. Suppliers with no received orders are unscored."""
    d = df.copy()
    d["value"] = d["unit_price"] * d["units_ordered"]
    base = d.groupby("supplier").agg(total_orders=("po_id", "count"),
                                     total_units=("units_ordered", "sum"),
                                     total_value=("value", "sum"))
    base["avg_unit_price"] = base["total_value"] / base["total_units"]

    rec = d[d["received_date"].notna()].copy()
    rec["on_time"] = rec["received_date"] <= rec["expected_date"]
    rec["days_late"] = (rec["received_date"] - rec["expected_date"]).dt.days.clip(lower=0)
    r = rec.groupby("supplier").agg(received_orders=("po_id", "count"),
                                    on_time_orders=("on_time", "sum"),
                                    units_received=("units_ordered", "sum"),
                                    units_rejected=("units_rejected", "sum"),
                                    avg_days_late=("days_late", "mean"))
    sc = base.join(r, how="left")
    sc["received_orders"] = sc["received_orders"].fillna(0).astype(int)
    sc["pending_orders"] = sc["total_orders"] - sc["received_orders"]
    sc["on_time_rate"] = sc["on_time_orders"] / sc["received_orders"].replace(0, np.nan)
    sc["rejection_rate"] = sc["units_rejected"] / sc["units_received"].replace(0, np.nan)

    scored = sc["received_orders"] > 0
    sc["delivery_score"] = sc["on_time_rate"] * 100
    sc["quality_score"] = (1 - sc["rejection_rate"]) * 100
    pmin, pmax = sc.loc[scored, "avg_unit_price"].min(), sc.loc[scored, "avg_unit_price"].max()
    if scored.any() and pmax > pmin:
        sc["cost_score"] = (pmax - sc["avg_unit_price"]) / (pmax - pmin) * 100
    else:
        sc["cost_score"] = 100.0  # all prices equal (or single supplier): no cost differentiation
    sc.loc[~scored, "cost_score"] = np.nan
    sc["score"] = (WEIGHTS["delivery"] * sc["delivery_score"] + WEIGHTS["quality"] * sc["quality_score"]
                   + WEIGHTS["cost"] * sc["cost_score"])
    sc = sc.sort_values("score", ascending=False, na_position="last")
    sc["rank"] = sc["score"].rank(ascending=False, method="min")
    sc["avg_days_late"] = sc["avg_days_late"].fillna(0)
    return sc.reset_index()


def overall_stats(sc: pd.DataFrame) -> dict:
    """Aggregates for the supplier-base summary (computed in pandas)."""
    s = sc[sc["score"].notna()]
    return {
        "suppliers_total": int(len(sc)), "suppliers_scored": int(len(s)),
        "orders_total": int(sc["total_orders"].sum()), "orders_pending": int(sc["pending_orders"].sum()),
        "avg_score": round(float(s["score"].mean()), 1) if len(s) else None,
        "avg_on_time_pct": round(float(s["on_time_rate"].mean() * 100), 1) if len(s) else None,
        "avg_rejection_pct": round(float(s["rejection_rate"].mean() * 100), 2) if len(s) else None,
        "top_supplier": s.iloc[0]["supplier"] if len(s) else None,
        "bottom_supplier": s.iloc[-1]["supplier"] if len(s) else None,
    }

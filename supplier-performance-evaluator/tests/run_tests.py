"""Offline tests (no API calls). Run: python tests/run_tests.py  -> writes test-log.md"""
import io, sys, json
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scoring import *
import llm

COLS = REQUIRED_COLUMNS
def mk(rows): return pd.DataFrame(rows, columns=COLS)
HAND = mk([  # A and B from the README hand calculation
 ["1","A","2026-05-01","2026-05-10","2026-05-09",100,2,10],["2","A","2026-06-01","2026-06-10","2026-06-12",200,10,12],
 ["3","A","2026-07-01","2026-07-10","2026-07-10",100,0,11],
 ["4","B","2026-05-01","2026-05-10","2026-05-10",100,0,14],["5","B","2026-06-01","2026-06-10","2026-06-09",100,5,16]])
def sc_of(df): return compute_scorecard(load_and_validate(df)[0]).set_index("supplier")
def raises(f):
    try: f()
    except DataError: return True
    return False

def t_sample_loads():
    df, _ = load_and_validate(pd.read_csv("data/purchase_orders.csv")); return len(df) >= 150
def t_missing_col(): return raises(lambda: load_and_validate(pd.read_csv("data/purchase_orders.csv").drop(columns=["unit_price"])))
def t_empty_df(): return raises(lambda: load_and_validate(pd.DataFrame()))
def t_header_only(): return raises(lambda: load_and_validate(pd.read_csv(io.StringIO(",".join(COLS) + "\n"))))
def t_wrong_file(): return raises(lambda: load_and_validate(pd.read_csv(io.StringIO("a,b\n1,2\n"))))
def t_one_order():
    s = sc_of(mk([["1","S1","2026-01-01","2026-01-10","2026-01-09",10,0,5],["2","S2","2026-01-01","2026-01-10","2026-01-12",10,1,6],
                  ["3","S2","2026-02-01","2026-02-10","2026-02-10",10,0,6]]))
    return s.loc["S1","received_orders"] == 1 and s.loc["S1","score"] == s.loc["S1","score"]
def t_pending():
    s = sc_of(mk([["1","S","2026-01-01","2026-01-10","2026-01-09",10,0,5],["2","S","2026-02-01","2026-02-10",None,10,None,5]]))
    return s.loc["S","pending_orders"] == 1 and s.loc["S","on_time_rate"] == 1.0 and s.loc["S","rejection_rate"] == 0
def t_only_pending():
    s = sc_of(mk([["1","S","2026-01-01","2026-01-10",None,10,None,5],["2","T","2026-01-01","2026-01-10","2026-01-10",10,0,5]]))
    return pd.isna(s.loc["S","score"]) and pd.isna(s.loc["S","rank"]) and s.loc["T","rank"] == 1
def t_weights(): return abs(sum(WEIGHTS.values()) - 1) < 1e-9
def t_hand_A():
    a = sc_of(HAND).loc["A"]  # 2/3 on time, 12/400 rejected, 4500/400 price -> cost 100
    return (abs(a.on_time_rate-2/3)<1e-9 and abs(a.rejection_rate-.03)<1e-9 and abs(a.avg_unit_price-11.25)<1e-9
            and abs(a.score-(0.4*66.6666667+0.35*97+0.25*100))<0.01)
def t_hand_B():
    b = sc_of(HAND).loc["B"]  # 100% on time, 5/200 rejected, 3000/200 price -> cost 0
    return abs(b.avg_unit_price-15)<1e-9 and abs(b.score-74.125)<0.01
def t_invalid_rows():
    df, notes = load_and_validate(mk([["1","S","2026-01-01","2026-01-10","2026-01-09",10,0,5],["2","S","2026-01-01","2026-01-10","2026-01-09",10,99,5]]))
    return len(df) == 1 and len(notes) == 1
def t_rank_by_score():
    sc = compute_scorecard(load_and_validate(pd.read_csv("data/purchase_orders.csv"))[0]); s = sc.dropna(subset=["score"])
    return list(s["score"]) == sorted(s["score"], reverse=True) and list(s["rank"]) == sorted(s["rank"])
def t_headers_norm():
    d = HAND.rename(columns=lambda c: " " + c.upper() + " "); return len(load_and_validate(d)[0]) == 5
def t_equal_prices():
    s = sc_of(mk([["1","A","2026-01-01","2026-01-10","2026-01-10",10,0,5],["2","B","2026-01-01","2026-01-10","2026-01-10",10,0,5]]))
    return (s["cost_score"] == 100).all()
def t_prompt_no_raw():
    sc = compute_scorecard(load_and_validate(pd.read_csv("data/purchase_orders.csv"))[0]); row = sc.iloc[0]
    p = llm.review_prompt(row, overall_stats(sc), "x"); return "PO0" not in p and "received_date" not in p and len(p) < 2500
def t_review_json_ok(): return llm.parse_review(json.dumps({"strengths":["a"],"issues":["b"]}))["issues"] == ["b"]
def t_review_json_bad():
    try: llm.parse_review("not json")
    except llm.LLMError: return True
    return False
def t_no_key():
    import os; os.environ.pop("GROQ_API_KEY", None)
    if llm.get_api_key(): return True  # key present in env: skip
    try: llm.call_groq("hi")
    except llm.LLMError as e: return "GROQ_API_KEY" in str(e)
    return False
def t_no_hardcoded_key():
    return "gsk_" not in "".join(p.read_text(encoding="utf-8") for p in Path(".").glob("*.py"))

TESTS = [("Sample CSV loads (>=150 rows)",t_sample_loads),("Missing column -> clear error",t_missing_col),
 ("Empty DataFrame -> clear error",t_empty_df),("Header-only CSV -> clear error",t_header_only),("Wrong file (a,b columns) -> error",t_wrong_file),
 ("EDGE: supplier with one order is scored",t_one_order),("EDGE: order not yet received excluded + counted pending",t_pending),
 ("EDGE: supplier with only pending orders is unranked",t_only_pending),("Weights sum to 1",t_weights),
 ("Hand check Supplier A (score 85.62)",t_hand_A),("Hand check Supplier B (score 74.13)",t_hand_B),
 ("Invalid rows (rejected > ordered) skipped with note",t_invalid_rows),("Rank strictly follows coded score",t_rank_by_score),
 ("Column names normalised (case/spaces)",t_headers_norm),("Equal prices -> no divide-by-zero",t_equal_prices),
 ("Prompt contains no raw CSV rows",t_prompt_no_raw),("Valid AI JSON accepted",t_review_json_ok),("Invalid AI JSON rejected",t_review_json_bad),
 ("Missing API key -> clear message",t_no_key),("No hardcoded API key in code",t_no_hardcoded_key)]
out = ["# Test Log", "", "## A. Automated offline tests (`python tests/run_tests.py`)", "", "| # | Test | Result |", "|---|------|--------|"]
fails = 0
for i, (n, f) in enumerate(TESTS, 1):
    try: ok = bool(f())
    except Exception as e: ok = False; n += f" (error: {e})"
    fails += not ok; out.append(f"| {i} | {n} | {'PASS' if ok else 'FAIL'} |"); print(i, n, "PASS" if ok else "FAIL")
Path("test-log.md").write_text("\n".join(out) + "\n\n" + Path("tests/llm_manual_log.md").read_text())
sys.exit(1 if fails else 0)

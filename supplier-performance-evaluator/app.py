import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

import llm
from scoring import FORMULA_TEXT, WEIGHTS, DataError, compute_scorecard, load_and_validate, overall_stats

SAMPLE = Path(__file__).parent / "data" / "purchase_orders.csv"
st.set_page_config(page_title="Supplier Performance Evaluator", page_icon="📦", layout="wide")
st.title("📦 Supplier Performance Evaluator")
st.caption("Scores suppliers on delivery, quality and cost with a coded formula. "
           f"AI (Groq · {llm.MODEL}) only writes the review text.")

with st.sidebar:
    st.header("Scoring formula")
    st.markdown(FORMULA_TEXT)
    st.table(pd.DataFrame({"Component": [k.title() for k in WEIGHTS], "Weight": [f"{v:.0%}" for v in WEIGHTS.values()]}))
    st.success("Groq API key found") if llm.get_api_key() else st.warning("No GROQ_API_KEY set - AI features disabled")

# ---------- 1. Upload ----------
st.subheader("1. Upload purchase orders")
up = st.file_uploader("purchase_orders.csv", type="csv")
use_sample = st.checkbox("Use the sample dataset (data/purchase_orders.csv)", value=up is None and SAMPLE.exists())

raw, source = None, None
try:
    if up is not None:
        raw, source = pd.read_csv(up), up.name
    elif use_sample:
        raw, source = pd.read_csv(SAMPLE), "sample"
except pd.errors.EmptyDataError:
    st.error("The uploaded file is empty.")
    st.stop()
except Exception as e:
    st.error(f"Could not read the file as CSV: {e}")
    st.stop()
if raw is None:
    st.info("Upload a CSV or tick the sample option to begin.")
    st.stop()

try:
    df, notes = load_and_validate(raw)
except DataError as e:
    st.error(str(e))
    st.stop()
for n in notes:
    st.warning(n)
st.dataframe(df.head(50), width="stretch")
st.caption(f"{len(df)} valid rows · {df['supplier'].nunique()} suppliers · "
           f"{int(df['received_date'].isna().sum())} orders not yet received")

# ---------- 2. Scorecard ----------
sc = compute_scorecard(df)
stats = overall_stats(sc)
scored = sc[sc["score"].notna()].copy()
st.subheader("2. Supplier scorecard (ranked by coded score)")
if scored.empty:
    st.error("No supplier has a received order yet, so no scores can be computed.")
    st.stop()
show = sc[["rank", "supplier", "score", "delivery_score", "quality_score", "cost_score", "on_time_rate",
           "rejection_rate", "avg_unit_price", "total_orders", "received_orders", "pending_orders"]].copy()
show["on_time_rate"] *= 100
show["rejection_rate"] *= 100
show = show.rename(columns={"on_time_rate": "on_time_%", "rejection_rate": "rejection_%"})
st.dataframe(show.style.format({c: "{:.1f}" for c in ["score", "delivery_score", "quality_score", "cost_score", "on_time_%"]}
                               | {"rejection_%": "{:.2f}", "avg_unit_price": "{:.2f}", "rank": "{:.0f}"}, na_rep="n/a"),
             width="stretch", hide_index=True)
if (sc["received_orders"] == 1).any():
    st.info("Suppliers with only one received order have low statistical confidence.")
if sc["score"].isna().any():
    st.info("Suppliers with no received orders are listed but not ranked.")

c1, c2 = st.columns(2)
with c1:
    st.markdown("**Overall score**")
    st.bar_chart(scored.set_index("supplier")["score"])
with c2:
    st.markdown("**Component scores**")
    st.bar_chart(scored.set_index("supplier")[["delivery_score", "quality_score", "cost_score"]])
c3, c4 = st.columns(2)
with c3:
    st.markdown("**On-time rate (%)**")
    st.bar_chart((scored.set_index("supplier")["on_time_rate"] * 100))
with c4:
    st.markdown("**Rejection rate (%) and average price**")
    st.bar_chart((scored.set_index("supplier")["rejection_rate"] * 100))
st.markdown("**Average unit price**")
st.bar_chart(scored.set_index("supplier")["avg_unit_price"])

# ---------- 3. AI ----------
st.subheader("3. AI review notes, email and summary")
st.caption("The AI receives only aggregated metrics per supplier, never the raw CSV, and cannot change the ranking.")
key = hashlib.md5(pd.util.hash_pandas_object(df).values.tobytes()).hexdigest()
if st.session_state.get("data_key") != key:
    st.session_state.update(data_key=key, reviews=None, email=None, summary=None, errors=[])

if st.button("✨ Generate AI content", type="primary", disabled=not llm.get_api_key()):
    reviews, errors = {}, []
    peers = "\n".join(f"{r.supplier}: score {r.score:.1f}" for r in scored.itertuples())
    with st.spinner("Writing review notes..."):
        for _, row in scored.iterrows():
            try:
                reviews[row["supplier"]] = llm.generate_review(row, stats, peers)
            except llm.LLMError as e:
                errors.append(f"Review for {row['supplier']}: {e}")
    low = scored.iloc[-1]
    with st.spinner("Drafting email and summary..."):
        try:
            st.session_state.email = llm.call_groq(llm.email_prompt(low, stats), max_tokens=600)
        except llm.LLMError as e:
            st.session_state.email = None
            errors.append(f"Email: {e}")
        try:
            table = scored[["supplier", "score"]].round(1).to_csv(index=False)
            st.session_state.summary = llm.call_groq(llm.summary_prompt(stats, table), max_tokens=350)
        except llm.LLMError as e:
            st.session_state.summary = None
            errors.append(f"Summary: {e}")
    st.session_state.reviews, st.session_state.errors = reviews, errors

for e in st.session_state.get("errors") or []:
    st.error(e)

if st.session_state.get("summary"):
    st.markdown("#### Supplier base summary")
    st.write(st.session_state.summary)

reviews = st.session_state.get("reviews")
if reviews:
    st.markdown("#### Review notes")
    md = ["# Quarterly Supplier Review Notes\n"]
    for _, row in scored.iterrows():
        r = reviews.get(row["supplier"])
        if not r:
            continue
        with st.expander(f"#{int(row['rank'])} {row['supplier']} - {row['score']:.1f}/100"):
            st.markdown("**Strengths**\n" + "\n".join(f"- {x}" for x in r["strengths"]))
            st.markdown("**Issues**\n" + "\n".join(f"- {x}" for x in r["issues"]))
        md.append(f"## #{int(row['rank'])} {row['supplier']} - {row['score']:.1f}/100\n\n**Strengths**\n"
                  + "\n".join(f"- {x}" for x in r["strengths"]) + "\n\n**Issues**\n"
                  + "\n".join(f"- {x}" for x in r["issues"]) + "\n")
    st.download_button("⬇️ Download review notes (.md)", "\n".join(md), "review_notes.md", "text/markdown")

if st.session_state.get("email"):
    st.markdown(f"#### Improvement email - lowest-scoring supplier ({scored.iloc[-1]['supplier']})")
    st.text_area("Draft", st.session_state.email, height=300)
    st.download_button("⬇️ Download email draft (.txt)", st.session_state.email, "improvement_email.txt")

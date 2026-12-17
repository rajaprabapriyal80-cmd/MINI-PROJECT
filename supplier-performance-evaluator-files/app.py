
import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

import llm
from scoring import (
    FORMULA_TEXT,
    WEIGHTS,
    DataError,
    compute_scorecard,
    load_and_validate,
    overall_stats,
)

# ---------------- PAGE CONFIGURATION ----------------

st.set_page_config(
    page_title="Supplier Performance Evaluator",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Supplier Performance Evaluator")
st.caption(
    "Evaluate supplier performance using delivery, quality and cost metrics. "
    "AI generates review notes, emails and summaries without changing scores."
)

SAMPLE = Path(__file__).parent / "data" / "purchase_orders.csv"

# ---------------- SESSION STATE ----------------

for key in ["reviews", "email", "summary", "errors", "data_key"]:
    if key not in st.session_state:
        st.session_state[key] = None if key != "errors" else []

# ---------------- SIDEBAR ----------------

with st.sidebar:
    st.header("📊 Scoring Formula")
    st.markdown(FORMULA_TEXT)

    st.subheader("Scoring Weights")

    weights_df = pd.DataFrame({
        "Component": [str(k).title() for k in WEIGHTS],
        "Weight": [f"{v:.0%}" for v in WEIGHTS.values()]
    })

    st.table(weights_df)

    if llm.get_api_key():
        st.success("Groq API key connected")
    else:
        st.warning(
            "GROQ_API_KEY not found. AI features are disabled."
        )

# ---------------- 1. UPLOAD DATA ----------------

st.subheader("1. Upload Purchase Orders")

uploaded_file = st.file_uploader(
    "Upload purchase_orders.csv",
    type=["csv"]
)

use_sample = st.checkbox(
    "Use sample dataset",
    value=uploaded_file is None and SAMPLE.exists()
)

raw = None

try:
    if uploaded_file is not None:
        raw = pd.read_csv(uploaded_file)

    elif use_sample and SAMPLE.exists():
        raw = pd.read_csv(SAMPLE)

except pd.errors.EmptyDataError:
    st.error("The uploaded CSV file is empty.")
    st.stop()

except Exception as e:
    st.error(f"Unable to read CSV file: {e}")
    st.stop()

if raw is None:
    st.info("Please upload a CSV file or select the sample dataset.")
    st.stop()

# ---------------- VALIDATE DATA ----------------

try:
    df, notes = load_and_validate(raw)

except DataError as e:
    st.error(f"Data validation failed: {e}")
    st.stop()

except Exception as e:
    st.error(f"Unexpected data processing error: {e}")
    st.stop()

for note in notes:
    st.warning(note)

if df.empty:
    st.error("No valid purchase order records found.")
    st.stop()

st.success("Purchase order data loaded successfully.")

st.dataframe(
    df.head(50),
    width="stretch"
)

st.caption(
    f"{len(df)} valid rows | "
    f"{df['supplier'].nunique()} suppliers | "
    f"{int(df['received_date'].isna().sum())} pending orders"
)

# ---------------- 2. SCORECARD ----------------

st.subheader("2. Supplier Performance Scorecard")

try:
    sc = compute_scorecard(df)
    stats = overall_stats(sc)

except Exception as e:
    st.error(f"Unable to calculate supplier scores: {e}")
    st.stop()

scored = sc[sc["score"].notna()].copy()

if scored.empty:
    st.warning(
        "No received orders are available. "
        "Supplier scores cannot be calculated."
    )
    st.stop()

# Prepare display table

show = sc[
    [
        "rank",
        "supplier",
        "score",
        "delivery_score",
        "quality_score",
        "cost_score",
        "on_time_rate",
        "rejection_rate",
        "avg_unit_price",
        "total_orders",
        "received_orders",
        "pending_orders"
    ]
].copy()

show["on_time_rate"] *= 100
show["rejection_rate"] *= 100

show = show.rename(columns={
    "on_time_rate": "on_time_%",
    "rejection_rate": "rejection_%"
})

st.dataframe(
    show.style.format(
        {
            "score": "{:.1f}",
            "delivery_score": "{:.1f}",
            "quality_score": "{:.1f}",
            "cost_score": "{:.1f}",
            "on_time_%": "{:.1f}",
            "rejection_%": "{:.2f}",
            "avg_unit_price": "{:.2f}",
            "rank": "{:.0f}"
        },
        na_rep="N/A"
    ),
    width="stretch",
    hide_index=True
)

if (sc["received_orders"] == 1).any():
    st.info(
        "Some suppliers have only one received order. "
        "Their scores have limited statistical confidence."
    )

if sc["score"].isna().any():
    st.info("Suppliers without received orders are not ranked.")

# ---------------- CHARTS ----------------

st.subheader("3. Performance Analytics")

c1, c2 = st.columns(2)

with c1:
    st.markdown("**Overall Supplier Score**")
    st.bar_chart(
        scored.set_index("supplier")[["score"]]
    )

with c2:
    st.markdown("**Component Scores**")
    st.bar_chart(
        scored.set_index("supplier")[
            ["delivery_score", "quality_score", "cost_score"]
        ]
    )

c3, c4 = st.columns(2)

with c3:
    st.markdown("**On-Time Delivery Rate (%)")
    st.bar_chart(
        (scored.set_index("supplier")["on_time_rate"] * 100)
    )

with c4:
    st.markdown("**Rejection Rate (%)")
    st.bar_chart(
        (scored.set_index("supplier")["rejection_rate"] * 100)
    )

st.markdown("**Average Unit Price**")
st.bar_chart(
    scored.set_index("supplier")[["avg_unit_price"]]
)

# ---------------- 4. AI GENERATION ----------------

st.subheader("4. AI Review Notes, Email and Summary")

st.caption(
    "AI analyzes aggregated supplier metrics only. "
    "The coded scoring formula determines all supplier rankings."
)

# Detect changes in uploaded dataset

data_hash = hashlib.md5(
    pd.util.hash_pandas_object(df, index=True).values.tobytes()
).hexdigest()

if st.session_state.data_key != data_hash:
    st.session_state.data_key = data_hash
    st.session_state.reviews = None
    st.session_state.email = None
    st.session_state.summary = None
    st.session_state.errors = []

# Generate button

if st.button(
    "✨ Generate AI Content",
    type="primary",
    disabled=not bool(llm.get_api_key()),
    width="stretch"
):

    reviews = {}
    errors = []

    peers = "\n".join(
        f"{r.supplier}: score {r.score:.1f}"
        for r in scored.itertuples()
    )

    progress = st.progress(0)

    # Generate supplier reviews

    with st.spinner("Generating supplier review notes..."):

        for index, (_, row) in enumerate(scored.iterrows()):

            try:
                reviews[row["supplier"]] = llm.generate_review(
                    row,
                    stats,
                    peers
                )

            except llm.LLMError as e:
                errors.append(
                    f"Review for {row['supplier']}: {e}"
                )

            except Exception as e:
                errors.append(
                    f"Unexpected review error for "
                    f"{row['supplier']}: {e}"
                )

            progress.progress(
                (index + 1) / (len(scored) + 2)
            )

    # Lowest-scoring supplier

    lowest_supplier = scored.iloc[-1]

    # Generate improvement email

    with st.spinner("Generating improvement email..."):

        try:
            email = llm.call_groq(
                llm.email_prompt(lowest_supplier, stats),
                max_tokens=600
            )

            st.session_state.email = email

        except Exception as e:
            st.session_state.email = None
            errors.append(f"Email generation failed: {e}")

    progress.progress(
        (len(scored) + 1) / (len(scored) + 2)
    )

    # Generate overall summary

    with st.spinner("Generating supplier summary..."):

        try:
            table = scored[
                ["supplier", "score"]
            ].round(1).to_csv(index=False)

            summary = llm.call_groq(
                llm.summary_prompt(stats, table),
                max_tokens=350
            )

            st.session_state.summary = summary

        except Exception as e:
            st.session_state.summary = None
            errors.append(f"Summary generation failed: {e}")

    st.session_state.reviews = reviews
    st.session_state.errors = errors

    progress.progress(1.0)

    if errors:
        st.warning("AI generation completed with some errors.")
    else:
        st.success("All AI content generated successfully!")

# ---------------- DISPLAY ERRORS ----------------

for error in st.session_state.errors:
    st.error(error)

# ---------------- DISPLAY SUMMARY ----------------

if st.session_state.summary:

    st.markdown("### 📋 Supplier Base Summary")

    st.write(st.session_state.summary)

# ---------------- DISPLAY REVIEWS ----------------

if st.session_state.reviews:

    st.markdown("### 📝 Supplier Review Notes")

    markdown_content = [
        "# Quarterly Supplier Review Notes\n"
    ]

    for _, row in scored.iterrows():

        supplier = row["supplier"]
        review = st.session_state.reviews.get(supplier)

        if not review:
            continue

        with st.expander(
            f"#{int(row['rank'])} {supplier} - "
            f"{row['score']:.1f}/100"
        ):

            st.markdown("**Strengths**")

            st.markdown(
                "\n".join(
                    f"- {item}"
                    for item in review.get("strengths", [])
                )
            )

            st.markdown("**Issues**")

            st.markdown(
                "\n".join(
                    f"- {item}"
                    for item in review.get("issues", [])
                )
            )

        markdown_content.append(
            f"## #{int(row['rank'])} {supplier} "
            f"- {row['score']:.1f}/100\n\n"
            f"**Strengths**\n"
            + "\n".join(
                f"- {item}"
                for item in review.get("strengths", [])
            )
            + "\n\n**Issues**\n"
            + "\n".join(
                f"- {item}"
                for item in review.get("issues", [])
            )
            + "\n"
        )

    st.download_button(
        "⬇️ Download Review Notes",
        data="\n".join(markdown_content),
        file_name="review_notes.md",
        mime="text/markdown"
    )

# ---------------- DISPLAY EMAIL ----------------

if st.session_state.email:

    st.markdown("### 📧 Supplier Improvement Email")

    st.text_area(
        "Email Draft",
        value=st.session_state.email,
        height=300
    )

    st.download_button(
        "⬇️ Download Email Draft",
        data=st.session_state.email,
        file_name="improvement_email.txt",
        mime="text/plain"
    )

# ---------------- FOOTER ----------------

st.divider()

st.caption(
    "Supplier Performance Evaluator | "
    "Python • Streamlit • Pandas • Groq AI"
)

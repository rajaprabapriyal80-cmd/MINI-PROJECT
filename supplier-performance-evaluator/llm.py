"""Groq API helpers. The LLM only writes text from pre-computed metrics."""
import json
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")  # llama-3.3-70b-versatile was shut down on Groq
PROMPT_DIR = Path(__file__).parent / "prompts"


class LLMError(RuntimeError):
    pass


def get_api_key():
    key = None
    try:
        import streamlit as st
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:
        pass
    return key or os.getenv("GROQ_API_KEY")


def load_prompt(name: str) -> str:
    return (PROMPT_DIR / name).read_text(encoding="utf-8")


def _fill(template: str, **values) -> str:
    for k, v in values.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def supplier_metrics_text(row: pd.Series) -> str:
    """Only the columns a prompt needs - never raw CSV rows."""
    return (f"Supplier: {row['supplier']}\nRank: {int(row['rank'])}\n"
            f"Overall score: {row['score']:.1f}/100\n"
            f"Delivery score: {row['delivery_score']:.1f} (on-time rate {row['on_time_rate']*100:.1f}%, "
            f"avg days late when late-or-on-time {row['avg_days_late']:.1f})\n"
            f"Quality score: {row['quality_score']:.1f} (rejection rate {row['rejection_rate']*100:.2f}%)\n"
            f"Cost score: {row['cost_score']:.1f} (avg unit price {row['avg_unit_price']:.2f})\n"
            f"Orders received: {int(row['received_orders'])}, pending: {int(row['pending_orders'])}")


def review_prompt(row, stats, peers_text):
    return _fill(load_prompt("review_note.txt"), metrics=supplier_metrics_text(row),
                 base=json.dumps(stats), peers=peers_text)


def email_prompt(row, stats):
    return _fill(load_prompt("improvement_email.txt"), metrics=supplier_metrics_text(row),
                 base=json.dumps(stats))


def summary_prompt(stats, table_text):
    return _fill(load_prompt("base_summary.txt"), base=json.dumps(stats), table=table_text)


def call_groq(prompt: str, json_mode=False, max_tokens=700) -> str:
    key = get_api_key()
    if not key:
        raise LLMError("GROQ_API_KEY not found. Add it to .streamlit/secrets.toml, .env, or Streamlit Cloud Secrets.")
    try:
        from groq import Groq
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        resp = Groq(api_key=key).chat.completions.create(
            model=MODEL, temperature=0.3, max_tokens=max_tokens + 1500,  # headroom for reasoning tokens
            extra_body={"reasoning_effort": "low"},
            messages=[{"role": "system", "content": "You are a precise, professional procurement analyst. "
                       "Use only the figures provided. Never invent numbers."},
                      {"role": "user", "content": prompt}], **kwargs)
        text = (resp.choices[0].message.content or "").strip()
    except Exception as e:  # network, auth, rate limit, etc.
        raise LLMError(f"Groq API error: {e}") from e
    if not text:
        raise LLMError("The AI returned an empty response.")
    return text


def parse_review(raw: str) -> dict:
    """Validate AI JSON: {"strengths": [str], "issues": [str]}."""
    try:
        data = json.loads(raw)
        s, i = data["strengths"], data["issues"]
        if not (isinstance(s, list) and isinstance(i, list)):
            raise ValueError
        s = [str(x).strip() for x in s if str(x).strip()]
        i = [str(x).strip() for x in i if str(x).strip()]
        if not s and not i:
            raise ValueError
        return {"strengths": s, "issues": i}
    except Exception as e:
        raise LLMError("The AI returned an invalid review format.") from e


def generate_review(row, stats, peers_text) -> dict:
    prompt = review_prompt(row, stats, peers_text)
    try:
        return parse_review(call_groq(prompt, json_mode=True))
    except LLMError as e:
        if "invalid review format" not in str(e):
            raise
        return parse_review(call_groq(prompt, json_mode=True))  # one retry for bad JSON


"""Groq API helpers.
The LLM only writes text from pre-computed supplier metrics.
"""

import json
import os
import re
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

MODEL = "openai/gpt-oss-20b"
PROMPT_DIR = Path(__file__).parent / "prompts"


class LLMError(RuntimeError):
    pass


# ---------------- API KEY ----------------

def get_api_key():
    key = None

    try:
        import streamlit as st
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:
        pass

    return key or os.getenv("GROQ_API_KEY")


# ---------------- PROMPT HELPERS ----------------

def load_prompt(name: str) -> str:
    path = PROMPT_DIR / name

    if not path.exists():
        raise LLMError(f"Prompt file not found: {name}")

    return path.read_text(encoding="utf-8")


def _fill(template: str, **values) -> str:
    for key, value in values.items():
        template = template.replace(
            "{" + key + "}",
            str(value)
        )

    return template


# ---------------- SUPPLIER METRICS ----------------

def supplier_metrics_text(row: pd.Series) -> str:

    return (
        f"Supplier: {row['supplier']}\n"
        f"Rank: {int(row['rank'])}\n"
        f"Overall score: {row['score']:.1f}/100\n"
        f"Delivery score: {row['delivery_score']:.1f}\n"
        f"On-time rate: {row['on_time_rate'] * 100:.1f}%\n"
        f"Average days late: {row['avg_days_late']:.1f}\n"
        f"Quality score: {row['quality_score']:.1f}\n"
        f"Rejection rate: {row['rejection_rate'] * 100:.2f}%\n"
        f"Cost score: {row['cost_score']:.1f}\n"
        f"Average unit price: {row['avg_unit_price']:.2f}\n"
        f"Orders received: {int(row['received_orders'])}\n"
        f"Pending orders: {int(row['pending_orders'])}"
    )


# ---------------- PROMPT GENERATION ----------------

def review_prompt(row, stats, peers_text):

    return _fill(
        load_prompt("review_note.txt"),
        metrics=supplier_metrics_text(row),
        base=json.dumps(stats, default=str),
        peers=peers_text
    )


def email_prompt(row, stats):

    return _fill(
        load_prompt("improvement_email.txt"),
        metrics=supplier_metrics_text(row),
        base=json.dumps(stats, default=str)
    )


def summary_prompt(stats, table_text):

    return _fill(
        load_prompt("base_summary.txt"),
        base=json.dumps(stats, default=str),
        table=table_text
    )


# ---------------- JSON SCHEMA ----------------

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "strengths": {
            "type": "array",
            "items": {"type": "string"}
        },
        "issues": {
            "type": "array",
            "items": {"type": "string"}
        }
    },
    "required": ["strengths", "issues"],
    "additionalProperties": False
}


# ---------------- GROQ API CALL ----------------

def call_groq(
    prompt: str,
    json_mode=False,
    max_tokens=1400,
    json_schema=None
) -> str:

    key = get_api_key()

    if not key:
        raise LLMError(
            "GROQ_API_KEY not found. Add it to "
            ".streamlit/secrets.toml or .env."
        )

    try:
        from groq import Groq

        client = Groq(api_key=key)

        kwargs = {}

        if json_schema:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "supplier_review",
                    "strict": True,
                    "schema": json_schema
                }
            }

        elif json_mode:
            kwargs["response_format"] = {
                "type": "json_object"
            }

        response = client.chat.completions.create(
            model=MODEL,

            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a professional procurement analyst. "
                        "Use only the supplied supplier metrics. "
                        "Never invent figures or supplier information. "
                        "Follow the requested output format exactly. "
                        "Be concise and complete."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],

            temperature=0.2,

            # Current Groq parameter
            max_completion_tokens=max_tokens,

            # Reduce reasoning-token consumption
            reasoning_effort="low",

            **kwargs
        )

        choice = response.choices[0]
        text = (choice.message.content or "").strip()

        if choice.finish_reason == "length":
            raise LLMError(
                f"Groq response reached its token limit "
                f"({max_tokens}). Increase the completion budget "
                f"or shorten the prompt."
            )

        if not text:
            raise LLMError(
                "Groq returned an empty response."
            )

        return text

    except LLMError:
        raise

    except Exception as e:
        raise LLMError(
            f"Groq API error: {e}"
        ) from e


# ---------------- REVIEW JSON PARSING ----------------

def parse_review(raw: str) -> dict:
    """Parse and validate supplier review JSON."""

    try:
        text = raw.strip()

        # Remove optional Markdown code fences
        text = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            text,
            flags=re.IGNORECASE
        ).strip()

        data = json.loads(text)

        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")

        strengths = data.get("strengths")
        issues = data.get("issues")

        if not isinstance(strengths, list):
            raise ValueError("Strengths must be a list.")

        if not isinstance(issues, list):
            raise ValueError("Issues must be a list.")

        strengths = [
            str(item).strip()
            for item in strengths
            if isinstance(item, str) and item.strip()
        ]

        issues = [
            str(item).strip()
            for item in issues
            if isinstance(item, str) and item.strip()
        ]

        if not strengths and not issues:
            raise ValueError("Review contains no useful content.")

        return {
            "strengths": strengths,
            "issues": issues
        }

    except Exception as e:
        raise LLMError(
            f"The AI returned an invalid review format: {e}"
        ) from e


# ---------------- GENERATE SUPPLIER REVIEW ----------------

def generate_review(row, stats, peers_text):

    prompt = review_prompt(
        row,
        stats,
        peers_text
    )

    # First attempt
    try:
        raw = call_groq(
            prompt,
            json_mode=True,
            json_schema=REVIEW_SCHEMA,
            max_tokens=1400
        )

        return parse_review(raw)

    except LLMError as first_error:

        # One retry with a shorter, explicit instruction
        retry_prompt = (
            prompt
            + "\n\nIMPORTANT OUTPUT REQUIREMENTS:\n"
            + "Return exactly one JSON object.\n"
            + 'Use keys "strengths" and "issues".\n'
            + "Both values must be arrays of strings.\n"
            + "Do not include Markdown or explanations outside JSON.\n"
            + "Keep each point concise.\n"
        )

        try:
            raw = call_groq(
                retry_prompt,
                json_mode=True,
                json_schema=REVIEW_SCHEMA,
                max_tokens=1800
            )

            return parse_review(raw)

        except LLMError as retry_error:
            raise LLMError(
                f"Review generation failed after retry. "
                f"First attempt: {first_error}. "
                f"Second attempt: {retry_error}"
            ) from retry_error

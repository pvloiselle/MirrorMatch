# utils/ai_excel_selector.py
"""
LLM-assisted *planning* for Excel parsing (deterministic execution happens in excel_loader).
- We never ask the model to produce the final fund list.
- We only ask it for a PARSING PLAN: which sheet, which columns, which rows to exclude,
  and which grouping/aliasing rules to apply.

Safe defaults:
- If no LLM is configured/allowed, we return None (loader will stay in deterministic mode).
- You can enable the LLM path by setting USE_LLM_SELECTOR=1 in the environment and
  implementing the `call_llm()` function to your provider of choice.

Public API:
    build_workbook_preview(xlsx_path) -> Dict
    plan_canonical_extraction(preview: Dict) -> Optional[Dict]
The returned plan shape:
{
  "sheet_to_use": "AA - 202113",
  "name_column": "A" | 0 | "Fund",              # header, Excel letter, or index
  "amount_column": "Asset Amounts" | "B" | 1,
  "percent_column": "Percentage" | "C" | 2,
  "participant_column": "Participant count" | "D" | 3,
  "exclude_rows_like": ["Total", "Other", "Participant Balances", "Company Stock"],
  "grouping_rules": [
      {"family": "target_date", "label": "Retirement Trusts",
       "regex": "(?i)retirement\\s*\\d{4}\\s*trust"}
  ],
  "aliases": [
      {"alias": "Stable Value Common Trust, F", "canonical": "E. Swan Kost Stable Value"}
  ],
  "confidence": 0.0..1.0,
  "rationale": "why this sheet/columns/filters"
}
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional
import os
import pandas as pd
import json
import re


def _norm(s: str) -> str:
    s = " ".join(str(s or "").split()).lower()
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def build_workbook_preview(xlsx_path: str, max_rows_per_sheet: int = 20) -> Dict[str, Any]:
    """Return a compact preview of each sheet (headers + few rows + dtype hints)."""
    preview: Dict[str, Any] = {"sheets": []}
    try:
        xl = pd.ExcelFile(xlsx_path)
    except Exception as e:
        print(f"[AI-SELECTOR][ERROR] Unable to open workbook: {e}")
        return preview

    for name in xl.sheet_names:
        try:
            df = xl.parse(name)
        except Exception as e:
            print(f"[AI-SELECTOR][WARN] Cannot parse sheet '{name}': {e}")
            continue

        if df.empty:
            continue

        # Keep a small sample to keep token size tiny.
        head = df.head(max_rows_per_sheet).fillna("").astype(str)
        sample_rows = head.to_dict(orient="records")

        # dtype signals for columns
        dtypes = {}
        for col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce")
            frac_num = float(s.notna().mean()) if len(s) else 0.0
            dtypes[str(col)] = {"likely_numeric": frac_num > 0.6, "frac_numeric": frac_num}

        preview["sheets"].append({
            "name": name,
            "headers": [str(c) for c in df.columns],
            "sample_rows": sample_rows,
            "dtypes": dtypes,
        })

    print(f"[AI-SELECTOR] Built preview for {len(preview['sheets'])} sheets")
    return preview


# ---- LLM plumbing (optional; off by default) --------------------------------

def _use_llm() -> bool:
    return os.environ.get("USE_LLM_SELECTOR", "0") == "1"


def call_llm(system_prompt: str, user_prompt: str) -> str:
    """
    Placeholder: wire this to your preferred LLM.
    Return the raw string response from the model.

    IMPORTANT: Keep outputs strictly JSON. You can enforce this in your system prompt.
    """
    raise NotImplementedError("LLM call not configured. Set USE_LLM_SELECTOR=1 and implement call_llm().")


def _default_plan_from_preview(preview: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Fallback heuristic: pick the sheet that *looks* most like a fund table
    (has 'Asset Amounts'/'Percentage' headers and a text-like first column).
    This is used when LLM is disabled or errors out.
    """
    best = None
    for sh in preview.get("sheets", []):
        headers = [h.lower() for h in sh.get("headers", [])]
        has_amt = any("asset amounts" in h or "market value" in h or "assets" in h for h in headers)
        has_pct = any("percent" in h for h in headers)
        score = 0
        score += 0.5 if has_amt else 0
        score += 0.3 if has_pct else 0
        # texty first column?
        if sh.get("sample_rows"):
            first_col = str(sh["headers"][0]) if sh["headers"] else "A"
            vals = [str(r.get(first_col, "")).strip() for r in sh["sample_rows"]]
            texty = sum(1 for v in vals if any(c.isalpha() for c in v))
            score += min(0.2, (texty / max(1, len(vals))) * 0.2)
        if not best or score > best[0]:
            best = (score, sh)

    if not best:
        return None

    sh = best[1]
    # Try to locate likely amount/pct columns
    amt = None
    pct = None
    part = None
    for i, h in enumerate(sh["headers"]):
        n = h.lower()
        if amt is None and any(k in n for k in ("asset amounts", "market value", "assets")):
            amt = h
        if pct is None and "percent" in n:
            pct = h
        if part is None and "participant" in n:
            part = h

    plan = {
        "sheet_to_use": sh["name"],
        "name_column": sh["headers"][0] if sh["headers"] else "A",
        "amount_column": amt,
        "percent_column": pct,
        "participant_column": part,
        "exclude_rows_like": ["Total", "Other", "Participant Balances", "Outstanding Loan Balance", "Forfeitures", "Plan Assets"],
        "grouping_rules": [{"family": "target_date", "label": "Retirement Trusts",
                            "regex": r"(?i)retirement\s*\d{4}\s*trust"}],
        "aliases": [],
        "confidence": min(0.9, best[0]),
        "rationale": "Heuristic selection: sheet with amount/percent columns and text-like first column.",
    }
    return plan


def plan_canonical_extraction(preview: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Returns a PARSING PLAN. If LLM disabled or fails, returns a deterministic heuristic plan.
    """
    if not preview or not preview.get("sheets"):
        print("[AI-SELECTOR] Empty preview; cannot plan.")
        return None

    if not _use_llm():
        plan = _default_plan_from_preview(preview)
        print(f"[AI-SELECTOR] LLM disabled; using heuristic plan: {json.dumps(plan, indent=2)}")
        return plan

    # Build a tight prompt (only previews)
    system_prompt = (
        "You are an analyst that inspects Excel sheet previews and returns a strict JSON plan "
        "for how to parse them into a canonical fund list. Do NOT output anything except JSON."
    )
    user_prompt = json.dumps({
        "task": "pick sheet and columns; define excludes; grouping for target-date; aliases if obvious",
        "preview": preview,
        "required_json_schema": {
            "sheet_to_use": "string",
            "name_column": "string|index",
            "amount_column": "string|index|null",
            "percent_column": "string|index|null",
            "participant_column": "string|index|null",
            "exclude_rows_like": "string[]",
            "grouping_rules": "array of {family,label,regex}",
            "aliases": "array of {alias, canonical}",
            "confidence": "0..1 number",
            "rationale": "string"
        }
    }, indent=2)

    try:
        raw = call_llm(system_prompt, user_prompt)
        plan = json.loads(raw)
        print(f"[AI-SELECTOR] LLM plan: {json.dumps(plan, indent=2)[:800]}")
        return plan
    except Exception as e:
        print(f"[AI-SELECTOR][WARN] LLM selection failed: {e}; falling back to heuristic.")
        return _default_plan_from_preview(preview)

# utils/excel_loader.py
"""
Excel loader for canonical funds with robust sheet/column detection.

Public API (used by the API layer):
  - load_canonical_funds(file_path: str) -> List[Dict[str, Any]]
  - merge_canonical_lists(lists: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]

This module prints clear debugging so you can see exactly which rows are being
treated as "funds" from Excel, including normalized forms and aliases.

Heuristic improvements:
  * Score every sheet & every column.
  * Prefer sheet names that look like fund menus (e.g., "Investment Options",
    "Investment Lineup", "Funds", "Investment Menu", "Options", "Lineup").
  * Score text values with "fund-like" keywords (Equity, Index, Bond, Growth, Value,
    Small/Mid/Large Cap, International, Trust/Trusts, Stable Value, etc.).
  * Filter out obvious non-fund boilerplate (e.g., "Time Period for Plan", "Total", "Grand Total").
  * Keep the exported structure identical to previous version.
"""

from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import re
import os

# ----------------------------
# Normalization helpers
# ----------------------------

_WS = re.compile(r'\s+')
_PUNCT = re.compile(r'[^\w\s]')

def normalize_name(s: str) -> str:
    if not isinstance(s, str):
        s = "" if s is None else str(s)
    t = s.strip().lower()
    t = _WS.sub(' ', t)
    t = _PUNCT.sub('', t)
    t = _WS.sub(' ', t).strip()
    return t

def has_letters(s: str) -> bool:
    return any(c.isalpha() for c in s)

def looks_like_fund_name(s: Any) -> bool:
    """Very light baseline heuristic: must contain letters and be > 3 chars."""
    if not isinstance(s, str):
        s = "" if s is None else str(s)
    s = s.strip()
    if len(s) < 4:
        return False
    return has_letters(s)

# ----------------------------
# Fund-ish keyword signals & stop phrases
# ----------------------------

FUNDISH_KEYWORDS = [
    # asset class / common descriptors
    "equity", "bond", "fixed income", "income", "dividend", "growth", "value", "blend",
    "large cap", "mid cap", "small cap", "smid", "index", "international", "world",
    "ex-us", "emerging", "real asset", "stable value", "treasury", "core", "plus",
    "blue chip", "balanced", "target", "lifecycle", "retirement",
    # vehicles
    "fund", "trust", "trusts", "portfolio", "strategy", "account", "managed",
]

STOP_ROW_PATTERNS = [
    r'^time period for plan\b',
    r'^(plan|participant|participants|sponsor)\b',
    r'^(summary|overview)\b',
    r'^(as of|period ending|report date)\b',
    r'^(page|sheet)\b',
    r'^(grand )?total(s)?\b',
    r'^source(s)?\b',
    r'^notes?\b',
    r'^\d{6,}$',                       # big numeric ids alone
]

STOP_HEADERS_LIKE = [
    "period", "time period", "participants", "sources", "notes", "totals",
    "date", "report", "summary", "as of", "account number", "plan number",
]

SHEET_NAME_HINTS_POSITIVE = [
    "investment options", "investment lineup", "lineup", "options", "investment menu",
    "menu", "funds", "fund lineup", "fund list", "holdings", "allocations",
]

SHEET_NAME_HINTS_NEGATIVE = [
    "plan summary", "plan sources", "cash flow", "partic", "participants", "exchanges",
    "aa -", "aa active", "aa term", "aa age", "contribution", "loan", "disbursement",
]

# ----------------------------
# Alias builder (simple heuristics)
# ----------------------------

BRAND_PREFIXES = [
    "e. swan kost", "edison", "judicious", "truckstu", "eskim", "badari", "primerio",
    "fidelity", "vanguard", "blackrock", "t. rowe price", "american funds",
]

SUFFIX_VARIANTS = [
    "fund", "index", "portfolio", "trust", "trusts", "instl", "institutional",
    "class i", "class r6", "adm", "admiral", "inv", "investor",
]

def build_alias_norms(base_norm: str) -> List[str]:
    """
    Produce a handful of alias variants (normalized) for a canonical base name.
    """
    aliases: List[str] = [base_norm]
    base_no_fund = base_norm.replace(" fund", "")

    # Add/remove common suffix variants
    for suff in SUFFIX_VARIANTS:
        aliases.append(f"{base_no_fund} {suff}".strip())

    # Brand prefixes
    for pref in BRAND_PREFIXES:
        aliases.append(f"{pref} {base_no_fund}".strip())
        aliases.append(f"{pref} {base_no_fund} fund".strip())

    # Deduplicate
    out = []
    seen = set()
    for a in aliases:
        a = normalize_name(a)
        if a and a not in seen:
            seen.add(a)
            out.append(a)
    return out

# ----------------------------
# Scoring utils
# ----------------------------

_row_stop_re = re.compile("|".join(STOP_ROW_PATTERNS), flags=re.IGNORECASE)

def _fundish_score_string(s: str) -> int:
    """
    Score a single string for fund-likeness.
    Points for presence of fundish keywords; penalties for stop phrases or colon+number boilerplate.
    """
    if not isinstance(s, str):
        s = str(s or "")
    s0 = s.strip()
    if not looks_like_fund_name(s0):
        return 0
    s_norm = s0.lower()

    # Stop phrases → immediate zero
    if _row_stop_re.search(s_norm):
        return 0

    score = 0

    # Bonus for fundish keywords
    for kw in FUNDISH_KEYWORDS:
        if kw in s_norm:
            score += 2

    # Penalties for likely boilerplate
    # e.g., "Time Period for Plan: 202113" (colon + long number)
    if ":" in s_norm and re.search(r":[^\d]*\d{5,}", s_norm):
        score -= 2
    if s_norm.startswith("time period"):
        score -= 3
    if s_norm.startswith("total"):
        score -= 2

    # If nothing fired but it has letters and > 4 chars, give small base
    if score <= 0 and len(s_norm) >= 5 and has_letters(s_norm):
        score += 1

    return max(score, 0)

def _column_fund_score(series: pd.Series) -> Tuple[int, int]:
    """
    Compute (fund_like_rows, total_rows_considered) for a column, using fundish scoring.
    """
    fund_like = 0
    total = 0
    for v in series.dropna():
        s = str(v).strip()
        sc = _fundish_score_string(s)
        if sc > 0:
            fund_like += 1
        total += 1
    return fund_like, total

def _sheet_name_affinity(sheet_name: str) -> int:
    """
    Small bump up/down based on sheet name patterns.
    """
    n = sheet_name.strip().lower()
    score = 0
    for p in SHEET_NAME_HINTS_POSITIVE:
        if p in n:
            score += 4
    for p in SHEET_NAME_HINTS_NEGATIVE:
        if p in n:
            score -= 3
    return score

def _header_affinity(header: str) -> int:
    """
    Penalize headers that look like non-fund columns.
    Bonus if header name looks like funds.
    """
    h = header.strip().lower()
    score = 0
    if any(stop in h for stop in STOP_HEADERS_LIKE):
        score -= 3
    if any(sig in h for sig in ["fund", "investment", "option", "portfolio", "strategy", "name", "product", "vehicle"]):
        score += 2
    return score

# ----------------------------
# Sheet & column selection
# ----------------------------

def pick_fund_column(df: pd.DataFrame) -> Optional[str]:
    """
    Try to find a column that likely contains the fund name using improved scoring.
    """
    best_col = None
    best_tuple = (-1, -1)  # (fund_like_rows, header_affinity)

    # Examine every column with scoring
    for c in df.columns:
        try:
            series = df[c].dropna().astype(str)
        except Exception:
            continue
        fund_like, _ = _column_fund_score(series)
        h_aff = _header_affinity(str(c))
        tup = (fund_like, h_aff)
        if tup > best_tuple:
            best_tuple = tup
            best_col = c

    # Debug print per-column decision
    print(f"[EXCEL][COLUMN] scoring:")
    for c in df.columns:
        try:
            series = df[c].dropna().astype(str)
            fund_like, total = _column_fund_score(series)
        except Exception:
            print(f"  - {c!r}: <unreadable>")
            continue
        h_aff = _header_affinity(str(c))
        print(f"  - {c!r}: fund_like_rows={fund_like}/{total} header_affinity={h_aff}")

    return best_col

def score_sheet(df: pd.DataFrame, sheet_name: str) -> Tuple[int, Optional[str]]:
    """
    Score a sheet by number of fund-like rows in its best column plus sheet-name affinity.
    Returns (score, chosen_column).
    """
    col = pick_fund_column(df)
    if col is None:
        return (0 + _sheet_name_affinity(sheet_name), None)
    try:
        series = df[col].dropna().astype(str)
    except Exception:
        return (0 + _sheet_name_affinity(sheet_name), None)

    fund_like, total = _column_fund_score(series)
    final_score = fund_like + _sheet_name_affinity(sheet_name)

    print(f"[EXCEL][SHEET] {sheet_name!r} best_col={col!r} fund_like_rows={fund_like}/{total} sheet_affinity={_sheet_name_affinity(sheet_name)} total_score={final_score}")
    return final_score, col

def choose_best_sheet(xls: pd.ExcelFile) -> Tuple[str, pd.DataFrame, Optional[str]]:
    """
    Pick the sheet that most likely lists funds.
    Returns sheet_name, dataframe, and chosen column name (if any).
    """
    scored: List[Tuple[str, int, Optional[str]]] = []
    for sheet in xls.sheet_names:
        try:
            df = xls.parse(sheet)
            score, col = score_sheet(df, sheet)
            scored.append((sheet, score, col))
        except Exception as e:
            print(f"[EXCEL][SHEET][WARN] Failed parsing {sheet!r}: {e}")

    if not scored:
        raise RuntimeError("No readable sheets found")

    # Best by score
    best_sheet, best_score, best_col = max(scored, key=lambda t: t[1])
    print(f"[EXCEL][SHEET] chosen={best_sheet!r} (score={best_score}) col={best_col!r}")
    df = xls.parse(best_sheet)
    return best_sheet, df, best_col

# ----------------------------
# Public API
# ----------------------------

def load_canonical_funds(file_path: str) -> List[Dict[str, Any]]:
    """
    Load canonical fund list from an Excel workbook. Returns a list of dicts:
      {
        'name': <original string>,
        'norm': <normalized name>,
        'aliases': [optional original aliases],
        'alias_norms': [normalized aliases],
        'sheet': <sheet name>,
        'row': <row index in sheet>,
        'source_file': <basename>
      }
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    try:
        xls = pd.ExcelFile(file_path)
    except Exception as e:
        raise RuntimeError(f"Unable to open Excel: {e}")

    sheet, df, fund_col = choose_best_sheet(xls)
    if fund_col is None:
        print("[EXCEL][WARN] No obvious fund-name column found in chosen sheet; returning empty list")
        return []

    print(f"[EXCEL] Using sheet={sheet!r}, fund_col={fund_col!r}, rows={len(df)}")

    rows: List[Dict[str, Any]] = []
    basename = os.path.basename(file_path)

    # Dump a preview for the chosen column (top 12)
    print("[EXCEL][PREVIEW] First 12 values in chosen column:")
    try:
        preview_vals = list(df[fund_col].head(12).astype(str))
    except Exception:
        preview_vals = []
    for i, v in enumerate(preview_vals, 1):
        print(f"  [{i}] {v!r} | score={_fundish_score_string(v)}")

    for idx, raw in enumerate(df[fund_col].tolist()):
        if not looks_like_fund_name(raw):
            continue
        text = str(raw).strip()
        if _row_stop_re.search(text.lower()):
            # Skip boilerplate rows (e.g., "Time Period for Plan: 202113")
            continue

        # Must be fund-ish enough by score
        if _fundish_score_string(text) <= 0:
            continue

        name = text
        norm = normalize_name(name)
        if not norm or norm.isdigit():
            continue

        alias_norms = build_alias_norms(norm)
        rows.append({
            "name": name,
            "norm": norm,
            "aliases": [],
            "alias_norms": alias_norms,
            "sheet": sheet,
            "row": int(idx),
            "source_file": basename,
        })

    # DEBUG: show exactly what we consider "funds"
    print(f"[EXCEL][DBG] Canonical funds detected: {len(rows)}")
    for i, f in enumerate(rows[:10]):
        nm = f.get("name", "")
        norm = f.get("norm", "")
        alias_norms = f.get("alias_norms", [])
        print(f"  [{i+1}] {nm!r} | norm={norm!r} | alias_norms={alias_norms}")

    # Sanity check: warn if many norms look numeric (bad column)
    numericish = sum(1 for r in rows if r["norm"].isdigit())
    if rows:
        pct = 100.0 * numericish / len(rows)
        if pct >= 50.0:
            print(f"[EXCEL][WARN] {numericish}/{len(rows)} ({pct:.0f}%) of canonical 'norm' look numeric. Likely wrong column mapping.")

    return rows

def merge_canonical_lists(lists: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Merge multiple canonical lists (from multiple Excel uploads).
    De-duplicate by norm and alias_norms.
    """
    out: List[Dict[str, Any]] = []
    seen: set = set()

    def seen_key(norm: str) -> str:
        return f"norm::{norm}"

    def seen_alias_key(alias: str) -> str:
        return f"alias::{alias}"

    for lst in lists:
        for row in lst:
            norm = row.get("norm") or ""
            alias_norms = row.get("alias_norms") or []
            keys = [seen_key(norm)] + [seen_alias_key(a) for a in alias_norms]
            if any(k in seen for k in keys):
                continue
            for k in keys:
                seen.add(k)
            out.append(row)

    print(f"[EXCEL] Merged canonical funds: {len(out)} unique")
    for i, f in enumerate(out[:10]):
        print(f"  [MERGED {i+1}] {f.get('name')!r} | norm={f.get('norm')!r}")
    return out

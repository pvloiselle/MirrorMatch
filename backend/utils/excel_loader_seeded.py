# utils/excel_loader_seeded.py
# Non-breaking helper to select the correct Excel sheet using AA page value “seeds”.
# Keeps your existing utils/excel_loader.py untouched.

from typing import List, Tuple, Dict, Any

def _norm(s: str) -> str:
    import re
    s = " ".join((str(s) or "").split()).lower()
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()

ABS_DOLLAR_TOL = 1.0  # accept +/- $1 rounding differences

def _close_num(a: float, b: float, pct_tol: float = 0.0, abs_tol: float = ABS_DOLLAR_TOL) -> bool:
    """
    Returns True if values match within absolute tolerance (default $1)
    OR within a percentage tolerance (optional).
    """
    try:
        da = float(a)
        db = float(b)
    except Exception:
        return False
    if abs(da - db) <= abs_tol:
        return True
    if pct_tol > 0:
        base = max(abs(db), 1.0)
        return abs(da - db) <= pct_tol * base
    return False


def _is_plausible_fund_name(name: str) -> bool:
    """
    Return True if a cell's text looks like a plausible fund or option name.
    We keep this as a *soft indicator*, not a filter.
    """
    if not name:
        return False
    n = name.strip().lower()
    bad_tokens = [
        "grand total", "total", "balance", "sum", "participant",
        "percentage", "period", "plan number", "loan", "forfeiture",
        "outstanding", "asset amounts", "time", "summary", "sub-total"
    ]
    if any(tok in n for tok in bad_tokens):
        return False
    # must contain at least one alphabet and space (multiword)
    return any(c.isalpha() for c in n) and " " in n and len(n) > 4


# --------------------------------------------------------------------
# (Legacy, name-first) support helpers — unchanged
# --------------------------------------------------------------------

def _score_sheet_by_value_overlap(df, fund_col: str, seeds, value_cols_hint=("Asset", "Market", "Amount")):
    """
    Given a DataFrame, a candidate fund-name column, and AA seeds [{norm, value}],
    try to find a numeric column that correlates with the seed dollar amounts.
    Returns (best_hits, best_value_col, matched_rows)
    """
    cand_value_cols = []
    for col in df.columns:
        if getattr(df[col], "dtype", None) is not None and df[col].dtype.kind in "fi":
            cand_value_cols.append(col)
        else:
            if any(k.lower() in str(col).lower() for k in value_cols_hint):
                cand_value_cols.append(col)

    name_map = {idx: _norm(val) for idx, val in df[fund_col].items()}
    row_for_norm = {}
    for idx, n in name_map.items():
        if n and n not in row_for_norm:
            row_for_norm[n] = idx

    best = (-1, None, {})
    for vcol in cand_value_cols:
        hits = 0
        matched = {}
        for s in seeds:
            ridx = row_for_norm.get(s["norm"])
            if ridx is None:
                continue
            try:
                val = df.loc[ridx, vcol]
                if val is None:
                    continue
                sval = float(val)
                # NOTE: tolerance is handled by caller; keep logic as-is (loose)
                tol = max(0.01 * s["value"], 2000.0)
                if abs(sval - s["value"]) <= tol:
                    hits += 1
                    matched[s["name"]] = {"seed": s["value"], "excel": sval, "col": vcol}
            except Exception:
                pass
        if hits > best[0]:
            best = (hits, vcol, matched)

    return best  # (hits, best_value_col, matched_rows)

def load_canonical_funds_seeded(excel_path: str, seeds: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Like your normal "load_canonical_funds", but uses AA seeds to choose:
      - which sheet to use
      - which column is the fund-name column
      - which numeric column contains market values that match the AA page
    Returns: [{'name': str, 'norm': str}, ...]
    """
    import pandas as pd

    xl = pd.ExcelFile(excel_path)

    # Header
    print(f"[EXCEL][SEED] scanning workbook: {excel_path}")
    try:
        print(f"[EXCEL][SEED] sheets ({len(xl.sheet_names)}): " + ", ".join(repr(s) for s in xl.sheet_names))
    except Exception:
        pass

    best_global = (-1, None, None, None)  # (hits, sheet_name, fund_col, value_col)
    sheets_considered = 0

    for sheet in xl.sheet_names:
        try:
            df = xl.parse(sheet).fillna("")
            sheets_considered += 1
        except Exception as e:
            print(f"[EXCEL][SEED][SKIP] sheet={sheet!r} parse error: {e}")
            continue

        text_like_cols = [c for c in df.columns if getattr(df[c], "dtype", None) == object]
        if not text_like_cols:
            print(f"[EXCEL][SEED][SHEET] {sheet!r}: no text-like columns; skipping")
            continue

        col_scores = []
        names_sets = {}
        for col in text_like_cols:
            names = [_norm(v) for v in df[col].tolist()]
            sset = set(n for n in names if n)
            names_sets[col] = sset
            hits_by_name = sum(1 for s in seeds if s["norm"] in sset)
            col_scores.append((hits_by_name, col))

        col_scores.sort(reverse=True)
        top3 = col_scores[:3]
        if top3:
            print(f"[EXCEL][SEED][SHEET] {sheet!r}: text_cols={len(text_like_cols)}; top fund-col candidates by name hits:")
            for h, c in top3:
                print(f"   - col={c!r} seed-name-hits={h}")

        if not col_scores or col_scores[0][0] == 0:
            print(f"[EXCEL][SEED][SHEET] {sheet!r}: no column contains seed names; skipping value overlap scoring")
            continue

        _, fund_col = col_scores[0]
        hits, value_col, matched = _score_sheet_by_value_overlap(df, fund_col, seeds)

        print(f"[EXCEL][SEED] sheet={sheet!r} fund_col={fund_col!r} value_match_hits={hits} value_col={value_col!r}")
        if hits > best_global[0]:
            best_global = (hits, sheet, fund_col, value_col)

    print(f"[EXCEL][SEED] sheets considered: {sheets_considered}/{len(xl.sheet_names)}")
    hits, sheet, fund_col, value_col = best_global
    if sheet is None:
        print("[EXCEL][SEED] No sheet matched seeds by values; cannot improve selection here.")
        return []

    import pandas as pd
    df = pd.read_excel(excel_path, sheet_name=sheet).fillna("")
    print(f"[EXCEL][SEED] chosen sheet={sheet!r}, fund_col={fund_col!r}, value_col={value_col!r}, rows={len(df)}")

    canon = []
    seen = set()
    for raw in df[fund_col].tolist():
        name = str(raw).strip()
        n = _norm(name)
        if not n or n in seen:
            continue
        seen.add(n)
        canon.append({"name": name, "norm": n})

    print(f"[EXCEL][SEED] canonical funds (names only): {len(canon)}")
    return canon


# --------------------------------------------------------------------
# NEW: Value-first extraction (prioritize matching numeric values, then
#      pull nearby fund names). This version brute-forces numeric hits,
#      and uses a soft label score instead of brittle hard filters.
# --------------------------------------------------------------------

def _nearest_text_in_row(df, row_idx: int, around_col_idx: int, max_offset: int = 12):
    """
    Search left/right in the same row for the nearest non-empty text cell.
    Prefer columns whose header hints at names (fund/investment/option/portfolio/strategy/product/vehicle).
    Returns (text, label_col_index, distance, header_score).
    """
    cols = list(df.columns)

    def header_score(cname: str) -> int:
        h = str(cname).lower()
        keys = ("fund", "name", "investment", "option", "portfolio", "strategy", "product", "vehicle")
        return sum(k in h for k in keys)

    candidates = []
    for offset in range(0, max_offset + 1):
        for sign in ((-1, 1) if offset != 0 else (0,)):
            ci = around_col_idx + sign * offset
            if 0 <= ci < len(cols):
                candidates.append((offset, header_score(cols[ci]), ci))

    # nearest first, then best header hint
    candidates.sort(key=lambda t: (t[0], -t[1]))

    for dist, hscore, ci in candidates:
        try:
            val = df.iloc[row_idx, ci]
        except Exception:
            continue
        if isinstance(val, str):
            s = val.strip()
            if s:
                return s, ci, dist, hscore
    return "", around_col_idx, 0, 0

def _label_score(s: str, header_score: int, distance: int) -> int:
    """
    Soft score for whether a row-neighbor text cell looks like a usable label.
    Do NOT hard-ban “total/summary”, just apply small penalties.
    """
    import string
    txt = (s or "").strip()
    if not txt:
        return -999

    has_letter = any(c.isalpha() for c in txt)
    has_space  = " " in txt
    punct_digits = sum(ch in string.punctuation or ch.isdigit() for ch in txt)
    frac_pd = punct_digits / max(len(txt), 1)

    score = 0
    if has_letter and has_space:
        score += 2
    if header_score > 0:
        score += 2
    # proximity reward (cap at 6)
    score += max(0, 6 - int(distance))

    # soft penalties
    soft_tokens = ("total", "summary", "balance", "loan", "outstanding", "grand total")
    if any(tok in txt.lower() for tok in soft_tokens):
        score -= 1
    if frac_pd > 0.6:
        score -= 2

    return score

def _numeric_like_columns(df) -> List[int]:
    """
    Return indices of columns that are likely numeric:
      - true numeric dtype, OR
      - header hints, OR
      - a fraction of cells look like money numbers.
    (Kept for compatibility; brute-force path no longer depends on this.)
    """
    import re
    cols = list(df.columns)
    out = []
    money_re = re.compile(r"^\s*\$?\(?\s*[+-]?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*\)?\s*$")
    header_keys = ("amount","market","value","asset","balance","mv","ending","current","dollar","$","val","bal")

    for i, c in enumerate(cols):
        ser = df[c]

        if getattr(ser, "dtype", None) is not None and ser.dtype.kind in "fi":
            out.append(i)
            continue

        ch = str(c).lower()
        if any(k in ch for k in header_keys):
            out.append(i)
            continue

        try:
            non_empty = ser.dropna()
            sample = non_empty.astype(str).head(200)
            if not len(sample):
                continue
            looks_money = sum(bool(money_re.match(s)) for s in sample)
            frac = looks_money / max(len(sample), 1)
            if frac >= 0.25:
                out.append(i)
        except Exception:
            pass

    return sorted(set(out))

def _bruteforce_sheet_hits(df, seeds, abs_tol=1.0, pct_tol=0.01, max_matches_per_seed=3, *, sheet_name: str = ""):
    """
    Scan *every* cell; count numeric matches for each seed.
    Return (total_hits, matches: List[Dict]) where matches include row/col & nearest name when found.

    NOTE: We now keep *all* nearby-name matches and tag them with 'name_is_plausible'
          instead of filtering them here. The caller decides whether to keep all or only plausible.
    """
    import pandas as pd
    import numpy as np

    # Try to coerce whole frame to floats where possible (keeps NaN otherwise)
    def to_float(x):
        if isinstance(x, (int, float)):
            return float(x)
        s = str(x).strip()
        if not s:
            return np.nan
        # strip $, commas, %, spaces, parentheses for negatives
        neg = s.startswith("(") and s.endswith(")")
        s2 = s.strip("()").replace(",", "").replace("$", "").replace("%", "").replace(" ", "")
        try:
            v = float(s2)
            return -v if neg else v
        except Exception:
            return np.nan

    # Column-wise map to avoid applymap FutureWarning
    float_df = df.copy()
    for c in float_df.columns:
        float_df[c] = float_df[c].map(to_float)

    total_hits = 0
    matches = []
    cols = list(df.columns)

    for seed in seeds:
        s_name = seed.get("name") or ""
        sval = float(seed.get("value") or 0.0)
        if sval == 0.0:
            continue
        found_for_seed = 0

        tol = max(abs_tol, pct_tol * max(abs(sval), 1.0))
        mask = (float_df - sval).abs() <= tol

        rs, cs = np.where(mask.values)
        for r, c in zip(rs, cs):
            # unpack tuple from nearest-text function (bugfix)
            label_text, label_ci, label_dist, label_hscore = _nearest_text_in_row(df, int(r), int(c))
            label_text = (label_text or "").strip()

            total_hits += 1

            # plausibility: soft score OR classic heuristic
            soft_score = _label_score(label_text, label_hscore, label_dist)
            plausible_flag = _is_plausible_fund_name(label_text) or (soft_score >= 4)

            matches.append({
                "seed_name": s_name,
                "seed_value": sval,
                "match_value": float_df.iat[r, c] if float_df.iat[r, c] == float_df.iat[r, c] else None,
                "sheet": sheet_name,
                "row": int(r),
                "value_col": str(cols[c]),
                "name_guess": label_text,
                "name_norm": _norm(label_text) if label_text else "",
                "name_is_plausible": bool(plausible_flag),
                "label_distance": int(label_dist),
                "label_header_score": int(label_hscore),
                "label_soft_score": int(soft_score),
            })

            found_for_seed += 1
            if found_for_seed >= max_matches_per_seed:
                break

    return total_hits, matches


def load_canonical_funds_from_values(
    excel_path: str,
    seeds: List[Dict[str, Any]],
    *,
    abs_tol: float = 1.0,
    pct_tol: float = 0.01,
    max_matches_per_seed: int = 3
) -> List[Dict[str, Any]]:
    """
    VALUE-FIRST APPROACH:
      1) Iterate every sheet.
      2) For each seed value, look for matches in *all* cells (within abs_tol/pct_tol).
      3) For each matched cell, scan left/right on the same row to pull a nearby text label.
      4) Score labels softly (distance/header/shape).
      5) Pick the sheet with the highest # of numeric matches (kept for scoring regardless of label quality).
      6) Build canonical list from accepted labels on that sheet (dedup by normalized name).

    Returns [{'name': ..., 'norm': ..., 'sheet': ..., 'row': ..., 'value_col': ...}, ...]
    """
    import pandas as pd

    xl = pd.ExcelFile(excel_path)
    print(f"[EXCEL][VALUES] scanning workbook: {excel_path}")
    print(f"[EXCEL][VALUES] seeds: {len(seeds)}")
    try:
        print(f"[EXCEL][VALUES] sheets ({len(xl.sheet_names)}): " + ", ".join(repr(s) for s in xl.sheet_names))
    except Exception:
        pass

    best = (-1, None, None)  # (hits, sheet_name, matches: List[Dict])
    for sheet in xl.sheet_names:
        try:
            df = xl.parse(sheet).fillna("")
        except Exception as e:
            print(f"[EXCEL][VALUES][SKIP] sheet={sheet!r} parse error: {e}")
            continue

        total_hits, m = _bruteforce_sheet_hits(
            df,
            seeds,
            abs_tol=abs_tol,
            pct_tol=pct_tol,
            max_matches_per_seed=max_matches_per_seed,
            sheet_name=sheet,  # stamp the sheet on every match (bugfix)
        )
        print(f"[EXCEL][VALUES] sheet={sheet!r} total value-matches={total_hits}")
        if total_hits > best[0]:
            best = (total_hits, sheet, m)

    hits, sheet, matches = best
    if hits <= 0 or sheet is None:
        print("[EXCEL][VALUES] No sheet had numeric matches within tolerance; returning empty canonical list")
        return []

    print(f"[EXCEL][VALUES] chosen sheet={sheet!r} with {hits} numeric matches; building canonical names from row-neighbor text")

    # Matches already belong to the chosen sheet
    sheet_matches = matches
    labeled = [m for m in sheet_matches if (m.get("name_guess") or "").strip()]
    plausible = [m for m in labeled if m.get("name_is_plausible")]

    plaus_ratio = (len(plausible) / max(len(labeled), 1)) if labeled else 0.0
    keep_all_labels = plaus_ratio >= 2/3

    print(f"[EXCEL][VALUES] label-plausibility: {len(plausible)}/{len(labeled)} "
          f"({plaus_ratio:.0%}) -> {'KEEP-ALL' if keep_all_labels else 'FILTER-NON-PLAUSIBLE'}")

    # Build canonical from chosen policy
    seen = set()
    canonical: List[Dict[str, Any]] = []
    for m in sheet_matches:
        nm = (m.get("name_guess") or "").strip()
        nn = (m.get("name_norm") or "").strip()
        if not nn:
            continue
        if not keep_all_labels and not m.get("name_is_plausible"):
            continue
        if nn in seen:
            continue
        seen.add(nn)
        canonical.append({
            "name": nm,
            "norm": nn,
            "sheet": m.get("sheet"),
            "row": m.get("row"),
            "value_col": m.get("value_col"),
        })

    print(f"[EXCEL][VALUES] canonical funds (names only) from value-neighborhood: {len(canonical)}")
    for i, r in enumerate(canonical, 1):
        print(f"  [{i}] {r['name']!r} | norm={r['norm']!r} | sheet={r['sheet']!r} row={r['row']} via {r['value_col']!r}")

    return canonical

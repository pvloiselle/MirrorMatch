# utils/excel_sheet_selector.py
import io
import re
from typing import Dict, Tuple, List, Any, Optional

try:
    import pandas as pd
except Exception:
    pd = None

# -------- Logging helpers --------
def _log(msg: str): print(f"[EXCEL][SELECTOR] {msg}")

def _norm(s: str) -> str:
    if s is None: return ""
    t = " ".join(str(s).split()).lower()
    t = re.sub(r"[^\w\s]", "", t)
    return re.sub(r"\s+", " ", t).strip()

def _looks_namey(s: str) -> bool:
    """Heuristic: should contain letters; avoid mostly digits/short tokens."""
    s = (s or "").strip()
    if not s: return False
    if len(s) < 4: return False
    letters = sum(c.isalpha() for c in s)
    digits  = sum(c.isdigit() for c in s)
    return letters >= digits and letters >= 2

# Header candidates (normalized)
NAME_CANDS  = {
    "name","fund name","investment option","option name","fund",
    "option","plan option","display name","investment","long name","strategy name"
}
STYLE_CANDS = {"style","vehicle","passive/active","passive_active","management","approach","category","column"}
ID_CANDS    = {"id","fund id","option id","cusip","vehicle id","share class id"}
TICK_CANDS  = {"ticker","symbol","fund ticker"}

def _read_excel(file_obj) -> Dict[str, "pd.DataFrame"]:
    if pd is None:
        raise RuntimeError("pandas not available for Excel parsing")
    if hasattr(file_obj, "file"):  # FastAPI UploadFile
        data = file_obj.file.read()
        file_obj.file.seek(0)
        return pd.read_excel(io.BytesIO(data), sheet_name=None)
    if isinstance(file_obj, (str, bytes, bytearray)):
        return pd.read_excel(file_obj, sheet_name=None)
    # file-like
    data = file_obj.read()
    try:
        file_obj.seek(0)
    except Exception:
        pass
    return pd.read_excel(io.BytesIO(data), sheet_name=None)

def _pick_col(df: "pd.DataFrame", candidates: set) -> Optional[str]:
    cols = list(df.columns)
    ncols = [_norm(c) for c in cols]
    # exact-ish
    for i, nc in enumerate(ncols):
        if nc in candidates: return cols[i]
    # contains
    for i, nc in enumerate(ncols):
        for cand in candidates:
            if cand in nc: return cols[i]
    return None

def _score_sheet(name: str, df: "pd.DataFrame", page_hints_norm: Optional[set]) -> Tuple[float, Dict[str, Any]]:
    """Return (score, details) for ranking."""
    details = {"sheet": name, "rows": 0, "name_col": None, "style_col": None,
               "id_col": None, "ticker_col": None, "namey_ratio": 0.0, "overlap": 0}
    if df is None or df.empty:
        return (0.0, details)
    df2 = df.dropna(how="all")
    details["rows"] = len(df2)

    name_col  = _pick_col(df2, NAME_CANDS)
    style_col = _pick_col(df2, STYLE_CANDS)
    id_col    = _pick_col(df2, ID_CANDS)
    tic_col   = _pick_col(df2, TICK_CANDS)
    details.update({"name_col": name_col, "style_col": style_col,
                    "id_col": id_col, "ticker_col": tic_col})

    score = 0.0

    # A) Presence of a viable name column
    if name_col:
        score += 3.0
        # Name quality
        names = [str(v) for v in df2[name_col].dropna().astype(str).tolist()[:300]]
        if names:
            namey = sum(1 for n in names if _looks_namey(n))
            ratio = namey / max(len(names), 1)
            details["namey_ratio"] = ratio
            # reward name-like content
            score += 3.0 * ratio
            # penalize if mostly numeric
            if ratio < 0.3: score -= 2.0
    else:
        # no direct name column is a big minus
        score -= 2.0

    # B) Useful secondary columns
    if style_col: score += 0.6
    if tic_col:   score += 0.4
    if id_col:    score += 0.2

    # C) Reasonable size
    if 5 <= details["rows"] <= 5000:
        score += 1.0
    elif details["rows"] > 5000:
        score += 0.5  # large, but could still be right
    else:
        score -= 0.5  # tiny sheet

    # D) Overlap with page hints (if provided)
    if page_hints_norm and name_col:
        excel_norms = {_norm(x) for x in df2[name_col].dropna().astype(str).tolist()[:800]}
        overlap = len(page_hints_norm & excel_norms)
        details["overlap"] = overlap
        # reward overlap strongly—this often disambiguates similar sheets
        score += min(overlap, 10) * 0.8

    return (score, details)

def select_best_sheet(file_obj, page_hints: Optional[List[str]] = None) -> Tuple[str, "pd.DataFrame", Dict[str, Any]]:
    """
    Inspect all sheets and select the best candidate for fund options.
    page_hints: optional list of strings from the PDF page (e.g., option names)
    Returns: (sheet_name, dataframe, debug_info)
    """
    _log(f"Scanning workbook: {getattr(file_obj, 'filename', str(file_obj))}")
    sheets = _read_excel(file_obj)
    if not sheets: raise ValueError("Workbook has no sheets")

    page_hints_norm = {_norm(s) for s in (page_hints or []) if s} or None

    scores: List[Tuple[str, float, Dict[str, Any]]] = []
    for sname, df in sheets.items():
        score, det = _score_sheet(sname, df, page_hints_norm)
        scores.append((sname, score, det))

    # Sort best-first
    scores.sort(key=lambda t: t[1], reverse=True)

    _log("Sheet ranking (best first):")
    for sname, score, det in scores[:6]:
        _log(f"  - {sname!r}: score={score:.2f} rows={det['rows']} "
             f"name_col={det['name_col']!r} style_col={det['style_col']!r} "
             f"namey={det['namey_ratio']:.2f} overlap={det['overlap']}")

    best_name, best_score, best_det = scores[0]
    _log(f"Selected sheet: {best_name!r} (score={best_score:.2f})")
    return best_name, sheets[best_name], {"scores": scores, "best": best_det}
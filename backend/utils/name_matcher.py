# utils/name_matcher.py
import re
from difflib import SequenceMatcher
from typing import List, Dict, Any, Tuple, Optional

try:
    # rapidfuzz is faster/better if available, but we fall back gracefully
    from rapidfuzz import fuzz
    HAS_RAPIDFUZZ = True
except Exception:
    HAS_RAPIDFUZZ = False

def _norm(s: str) -> str:
    if s is None: return ""
    t = " ".join(str(s).split()).lower()
    t = re.sub(r"[^\w\s]", "", t)
    return re.sub(r"\s+", " ", t).strip()

def _aliases(s: str) -> List[str]:
    """Generate light alias forms (handle '&' vs 'and', collapse vendor prefixes, etc.)."""
    s = s.strip()
    outs = set([s])

    # & ↔ and
    if "&" in s or " and " in s.lower():
        outs.add(s.replace("&", "and"))
        outs.add(s.replace("and", "&"))

    # common vendor prefix cleanup (tweak to your data)
    for pref in ["e. swan kost", "e swan kost", "eskim", "eski m", "truckstu", "badari artistico"]:
        if s.lower().startswith(pref):
            outs.add(s[len(pref):].strip())
    return list(outs)

def _score(a: str, b: str) -> float:
    if HAS_RAPIDFUZZ:
        # token_set handles word-order shuffles and abbreviations better
        return fuzz.token_set_ratio(a, b) / 100.0
    # fallback: difflib
    return SequenceMatcher(None, a, b).ratio()

def match_names(
    page_names: List[str],
    excel_names: List[str],
    strict: float = 0.92,
    soft: float = 0.78
) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """
    Fuzzy map PDF page names -> Excel names.
    Returns: (matches, page_unmatched, excel_unmatched)
      matches: [{page, excel, score}]
    """
    pageN = [(_norm(p), p) for p in page_names if p]
    excelN = [(_norm(e), e) for e in excel_names if e]

    excel_pool = {n: raw for n, raw in excelN}
    used = set()
    matches: List[Dict[str, Any]] = []

    for pn, p_raw in pageN:
        best: Tuple[Optional[str], float] = (None, 0.0)

        # try aliases on the PDF side
        cands = [pn]
        for a in _aliases(p_raw):
            cands.append(_norm(a))
        cands = list(dict.fromkeys(cands))  # dedup

        for cand in cands:
            for en, e_raw in excelN:
                sc = _score(cand, en)
                if sc > best[1]:
                    best = (en, sc)

        if best[0] and best[1] >= soft:
            matches.append({"page": p_raw, "excel": excel_pool[best[0]], "score": best[1]})
            used.add(best[0])

    # filter high-confidence vs. tentative if you want (not required)
    # matches_hi = [m for m in matches if m["score"] >= strict]

    page_unmatched = [raw for _, raw in pageN if raw not in [m["page"] for m in matches]]
    excel_unmatched = [raw for _, raw in excelN if _norm(raw) not in used]

    return matches, page_unmatched, excel_unmatched

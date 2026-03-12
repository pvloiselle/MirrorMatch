from typing import List, Dict, Any
import re


def _norm_text(s: str) -> str:
    """
    Normalize option / fund names for matching and dedupe.
    Lowercase, collapse whitespace, keep hyphens and apostrophes.
    """
    s = " ".join((s or "").split()).lower()
    s = re.sub(r"[^\w\s\-']", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _get_el_text(el: Any) -> str:
    """Safely get text content from either a DocumentElement or a dict."""
    if isinstance(el, dict):
        return str(el.get("content", "") or "")
    return str(getattr(el, "content", "") or "")


def dedupe_by_norm(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Remove duplicate funds/options by their normalized name."""
    seen = set()
    out: List[Dict[str, str]] = []
    for r in rows:
        n = r["norm"]
        if not n or n in seen:
            continue
        seen.add(n)
        out.append(r)
    return out


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------

CATEGORY_LIKE = {
    # Section / table structure
    "objective",
    "investment options",
    "asset allocation options",
    "professionally managed",
    "core options",
    "passive",
    "active",
    "capital preservation",
    "income focused",
    "inflation sensitive",
    "growth",
    "growth equity focused",
    "growth (equity focused)",
    "growth (equityfocused)",
    "non-core options",
    "non core options",
    "legend",

    # subheaders / bullets under Growth, etc
    "– us large cap",
    "- us large cap",
    "• us large cap",
    "– us small and mid cap",
    "– us smalland mid cap",
    "– world ex-us",
    "– worldex-us",

    # glidepath / lifestyle labels
    "accumulation focused",
    "retirement income focused",
}

_HEADER_KEYWORDS = {
    "capital", "preservation",
    "income", "focused", "focus",
    "inflation", "sensitive",
    "growth", "equity",
    "passive", "active",
    "retirement", "accumulation",
    "core", "options", "option",
    "asset", "allocation",
    "professionally", "managed",
    "noncore", "non", "core",
    "large", "mid", "small", "cap",
    "world", "us", "exus", "ex-us", "exus",
    "international",
}


# --- 1. HEADER METADATA (top titles, plan names, dates) -------------------

HEADER_METADATA_PATTERNS = [
    r"\bplan\b",          # "Plan (K) 401"
    r"\b401\b",           # 401(k)
    r"\bjune\b|\bmarch\b|\bsept|\bdec\b|\bjan\b|\bfeb\b|\bapr\b|\bmay\b|\bjul\b|\baug\b|\boct\b|\bnov\b",  # months
    r"\b20\d{2}\b",       # years like 2023, 2024
    r"\binc\b",           # "Inc. PVL,"
]
_header_metadata_regexes = [re.compile(p, re.IGNORECASE) for p in HEADER_METADATA_PATTERNS]


def _looks_like_header_metadata(raw_text: str) -> bool:
    """
    Return True if the text looks like plan/company/date header info
    (e.g. "Plan (K) 401", "June 30, 2023", "Inc. PVL,")
    and NOT like an investable option.
    """
    t = raw_text.strip()
    if not t:
        return True

    words = t.split()
    word_count = len(words)

    # Heuristic 1: Very short + punctuation + plan/date hints
    if ("," in t or "(" in t or ")" in t) and word_count <= 5:
        for rx in _header_metadata_regexes:
            if rx.search(t):
                return True

    # Heuristic 2: Standalone date/company style line
    for rx in _header_metadata_regexes:
        if rx.search(t):
            if word_count <= 5:
                return True

    return False


# --- 2. CATEGORY HEADERS (e.g., "Growth (Equity Focused)", "Passive") -----

def _looks_like_category_header(raw_text: str, norm_text: str) -> bool:
    """Return True if this text looks like a table section label instead of a fund."""
    if not raw_text:
        return True

    # exact match to known non-fund labels
    if norm_text in CATEGORY_LIKE:
        return True

    # leading dash / bullet
    stripped_leading = raw_text.lstrip("–-• ").strip()
    if stripped_leading != raw_text.strip():
        return True

    # short generic headers like "Income Focused"
    words_norm = norm_text.split()
    if len(words_norm) <= 3:
        if all(w.strip("()") in _HEADER_KEYWORDS for w in words_norm):
            return True

    return False


# --- 3. STRUCTURAL CATEGORIES ("Managed Accounts", etc.) ------------------

def _looks_like_structural_category(raw_text: str, norm_text: str) -> bool:
    """
    Identify top-level section headers like 'Professionally Managed' or
    'Managed Accounts' that should not be counted as funds but remain
    visible for layout/page-diff comparisons.
    """
    if not raw_text:
        return False

    lower = norm_text.lower()

    if "managed account" in lower or "professionally managed" in lower:
        return True

    # other top-level categories we may want to skip
    if "asset allocation options" in lower or "core options" in lower:
        return True

    return False


# ---------------------------------------------------------------------------
# Main extractor
# ---------------------------------------------------------------------------

def extract_ios_page(page_elements: List[Any], page_number: int) -> Dict[str, Any]:
    """
    Parse an IOS (Investment Options Summary) page into:
    {
      "page": <int>,
      "funds": [{"name": <str>, "norm": <str>}],
      "all_text": [...]
    }

    We assume pdf_utils already grouped and repaired spacing.
    """
    print(f"\n[IOS_EXTRACTOR] Incoming elements for IOS page {page_number}: {len(page_elements)} elements")
    for idx, el in enumerate(page_elements[:30]):
        text_val = _get_el_text(el)
        page_val = getattr(el, "page", None)
        if page_val is None and isinstance(el, dict):
            page_val = el.get("page")
        print(f"  [{idx}] text={repr(text_val)} page={page_val}")
    if len(page_elements) > 30:
        print(f"  ... (+{len(page_elements) - 30} more elements not shown)")

    funds: List[Dict[str, str]] = []
    all_text: List[str] = []

    for el in page_elements:
        raw_text = _get_el_text(el).strip()
        if not raw_text:
            continue

        all_text.append(raw_text)

        if not any(ch.isalpha() for ch in raw_text):
            continue

        norm_text = _norm_text(raw_text)

        # reject plan/date/company headers
        if _looks_like_header_metadata(raw_text):
            continue

        # reject structural categories like "Managed Accounts"
        if _looks_like_structural_category(raw_text, norm_text):
            continue

        # reject section headers
        if _looks_like_category_header(raw_text, norm_text):
            continue

        # reject super-short all-caps labels like "A"
        if len(raw_text) <= 2 and raw_text.isupper():
            continue

        funds.append({"name": raw_text, "norm": norm_text})

    deduped_funds = dedupe_by_norm(funds)

    block: Dict[str, Any] = {
        "page": page_number,
        "funds": deduped_funds,
        "all_text": list(dict.fromkeys(all_text)),
    }

    print(f"[IOS_EXTRACTOR] page {page_number} -> {len(deduped_funds)} unique fund entries")
    for i, f_obj in enumerate(deduped_funds[:20]):
        print(f"   FUND[{i}] {f_obj}")
    if len(deduped_funds) > 20:
        print(f"   ... (+{len(deduped_funds) - 20} more funds)")
    print("[IOS_EXTRACTOR] done\n")

    return block

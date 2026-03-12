from fastapi import FastAPI, UploadFile, File, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional, Dict, Any
import tempfile
import shutil
import os
import sys
import time
import uuid
from dotenv import load_dotenv

# Add backend directory to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

load_dotenv()

from utils.pdf_utils import extract_pages_structured, extract_elements_only
from analyzers.page_classifier import PageClassifier
from models import DocumentComparisonResult, PageReviewResult
# from utils.ai_batch_analyzer import AIBatchAnalyzer

# Optional: AA extractor for asset allocation data
try:
    from analyzers.aa_extractor import extract_asset_allocation_page  # type: ignore
except Exception:
    extract_asset_allocation_page = None

# Optional: Excel loaders for canonical fund validation
try:
    from utils.excel_loader_seeded import load_canonical_funds_from_values  # type: ignore
except Exception:
    load_canonical_funds_from_values = None

try:
    from utils.excel_loader import load_canonical_funds, merge_canonical_lists  # type: ignore
except Exception:
    load_canonical_funds = None
    merge_canonical_lists = None

try:
    from utils.excel_loader_seeded import load_canonical_funds_seeded  # type: ignore
except Exception:
    load_canonical_funds_seeded = None

app = FastAPI(title="Document Comparison API", version="2.0.0")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Safe helpers for debugging/logging ----------

def _safe_get(obj: Any, key: str, default=None):
    """Safely get attribute or dict key from possibly-None, dict, or object."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)

def _safe_page(diff: Any):
    """Best-effort extraction of a page number from a raw or normalized diff."""
    if diff is None:
        return None

    # Prefer normalized keys first
    for elem_key in ("newElement", "originalElement"):
        elem = _safe_get(diff, elem_key)
        page = _safe_get(elem, "page")
        if page is not None:
            return page

    # Fall back to analyzer raw keys
    for elem_key in ("draft_element", "previous_element"):
        elem = _safe_get(diff, elem_key)
        page = _safe_get(elem, "page")
        if page is not None:
            return page

    # Fall back to page lists/ints passed through analyzers
    for pages_key in ("draft_pages", "previous_pages"):
        pages_val = _safe_get(diff, pages_key)
        if isinstance(pages_val, list) and pages_val:
            return pages_val[0]
        if isinstance(pages_val, int):
            return pages_val

    return None

# ---------- EXTRA DEBUG HELPERS (ADDED; non-breaking) ----------

def _dbg_rect(el):
    """Return a tiny dict of page + bbox for logging."""
    if not el:
        return None
    pos = _safe_get(el, 'position', {})
    return {
        'page': _safe_get(el, 'page'),
        'x': _safe_get(pos, 'x'),
        'y': _safe_get(pos, 'y'),
        'w': _safe_get(pos, 'width'),
        'h': _safe_get(pos, 'height'),
    }

def _dbg_page_dims(page_dims_map: Dict[int, Dict[str, Any]], page_num: Optional[int]):
    """Return the page dimensions as the frontend will receive them."""
    if page_num is None:
        return {}
    d = page_dims_map.get(page_num, {})
    return {
        'width': d.get('width'),
        'height': d.get('height'),
        'cropLeft': d.get('cropLeft', d.get('crop_left', 0)),
        'cropBottom': d.get('cropBottom', d.get('crop_bottom', 0)),
        'rotation': d.get('rotation', 0),
    }

# --- NEW: Page-number error prioritization (dedupe per page) -----------------
def _prioritize_page_number_errors(diffs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    If a page has both 'duplicate_page_number' and any other page-number error,
    keep ONLY the duplicate and drop the others. Also keep only ONE duplicate item
    per page (choose the bottom-most then right-most).
    """

    PAGE_ERR_TYPES = {
        'duplicate_page_number',
        'page_number_sequence_error',
        'missing_page_number',
        'unexpected_page_number',
    }

    # Helper: get (x,y) from any available element on the diff
    def get_xy(d: Dict[str, Any]):
        el = (
            _safe_get(d, 'draft_element')
            or _safe_get(d, 'newElement')
            or _safe_get(d, 'originalElement')
            or _safe_get(d, 'previous_element')
        )
        pos = _safe_get(el, 'position')
        x = _safe_get(pos, 'x') if pos is not None else None
        y = _safe_get(pos, 'y') if pos is not None else None
        return (x, y)

    # Group page-number-related diffs by page
    by_page: Dict[int, List[Dict[str, Any]]] = {}
    for d in diffs or []:
        t = str(_safe_get(d, 'type', '') or '')
        if t not in PAGE_ERR_TYPES:
            continue
        p = _safe_page(d)
        if p is None:
            continue
        by_page.setdefault(int(p), []).append(d)

    to_drop: set = set()

    for p, items in by_page.items():
        dups = [d for d in items if _safe_get(d, 'type') == 'duplicate_page_number']
        others = [d for d in items if _safe_get(d, 'type') != 'duplicate_page_number']

        if dups:
            # Choose one winning duplicate by bottom-most then right-most
            def sort_key(d):
                x, y = get_xy(d)
                # Use -y, -x so largest y/x wins
                return (-(y or -1e9), -(x or -1e9))

            winner = sorted(dups, key=sort_key)[0]
            for d in dups:
                if d is not winner:
                    to_drop.add(id(d))
            # Drop all other page-number errors on same page
            for d in others:
                to_drop.add(id(d))

    # Return filtered list preserving original order
    return [d for d in diffs or [] if id(d) not in to_drop]

# --- NEW: Intra-doc footer duplicate page-number detection -------------------
def _find_duplicate_footer_numbers_on_draft_pages(draft_pages_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Scan each draft page for multiple numeric elements in the footer band.
    Policy:
      - Use BasePageAnalyzer footer band and numeric token policy (txt.isdigit())
      - If more than one footer-number-like element exists on a page, flag each
        secondary item as a 'duplicate_page_number' layout issue.
    Returns raw difference dicts compatible with AIBatchAnalyzer formatting.
    """
    try:
        from analyzers.base_analyzer import BasePageAnalyzer  # local import to avoid cycles
    except Exception:
        return []

    base = BasePageAnalyzer()
    diffs: List[Dict[str, Any]] = []

    RIGHT_X_RATIO_MIN = 0.90  # rightmost 10%
    BOTTOM_Y_RATIO_MIN = 0.95 # bottom 5% of page height

    for page_data in draft_pages_data or []:
        try:
            elements = page_data.get('elements', [])
            page_no = page_data.get('page_number')
            page_w = page_data.get('page_width') or page_data.get('pageWidth') or 0.0
            page_h = page_data.get('page_height') or page_data.get('pageHeight') or 0.0
            if not page_w:
                # conservative fallback width to avoid over-flagging
                page_w = 800.0
            if not page_h:
                page_h = 612.0

            # Collect numeric footer candidates: list of (element, value, x, y)
            cands_all = base._footer_numbers(elements)
            # Filter to bottom-right region only (by element center-x and center-y)
            cands: List[tuple] = []
            for (el, val, x, y) in cands_all:
                try:
                    pos = getattr(el, 'position', None)
                    ew = float(getattr(pos, 'width', 0.0) or 0.0)
                    eh = float(getattr(pos, 'height', 0.0) or 0.0)
                except Exception:
                    ew = 0.0
                    eh = 0.0
                cx = float(x) + (ew / 2.0)
                cy = float(y) + (eh / 2.0)
                if cx >= float(page_w) * RIGHT_X_RATIO_MIN and cy >= float(page_h) * BOTTOM_Y_RATIO_MIN:
                    cands.append((el, val, float(x), float(y)))

            if len(cands) <= 1:
                continue

            # Select primary (bottom-most, then right-most in bottom-right policy)
            cands.sort(key=lambda it: (-it[3], -it[2]))
            primary = cands[0]

            # For each additional candidate, create a raw diff anchored to that element
            total = len(cands)
            for (el, val, x, y) in cands[1:]:
                diffs.append({
                    'type': 'duplicate_page_number',
                    'category': 'layout',  # normalized to 'position' by AI formatter
                    'raw_difference': (
                        f'Multiple page-number-like elements detected in bottom-right footer area (bottom 5% & right 10%) on page {page_no}. '
                        f'Found {total} items; duplicate shows "{val}" at approx (x={x:.1f}, y={y:.1f}).'
                    ),
                    'draft_element': el,
                    'previous_element': None,
                })
        except Exception:
            # Never break overall analysis due to a single page error
            continue

    if diffs:
        print(f"[FOOTER][DUPLICATES] Found {len(diffs)} duplicate page-number items across pages.")
    return diffs

# --- NEW: Excel sanity helpers (non-breaking; used only for logging) ---

def _mostly_numeric(s: str) -> bool:
    s = (s or "").strip()
    if not s:
        return False
    digits = sum(c.isdigit() for c in s)
    alnum = sum(c.isalnum() for c in s)
    return alnum > 0 and (digits / max(alnum, 1)) > 0.7  # >70% digits

def _norm_text(s: str) -> str:
    import re
    s = " ".join((s or "").split()).lower()
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()

# --- NEW: AA (Asset Allocation - annual change) helpers ------------------------

def _aa_extract_value_seeds(elements):
    """
    From an 'asset_allocation_annual_change' page's draft elements, pull pairs like:
      <Fund Name>  <current_$>  <current_%>  <prior_$>  <prior_%>
    Return list of {'name': original_text, 'norm': normalized, 'value': float_dollars}
    We purposely ignore categories like 'TOTAL PLAN', 'Core Options – Passive', etc.
    """
    import re

    MONEY = re.compile(r"^\$?\s*([0-9][0-9,]*)(\.\d+)?\s*$")
    PCT   = re.compile(r"^\s*\d{1,3}\.\d\s*$")

    def norm(s: str) -> str:
        s = " ".join((s or "").split()).lower()
        s = re.sub(r"[^\w\s\-–]", "", s)  # keep dash for 'Core Options – Passive'
        s = re.sub(r"\s+", " ", s).strip()
        return s

    # headers/categories to skip when treated as “names”
    SKIP = {
        "total plan",
        "asset allocation options",
        "core options – passive",
        "core options - passive",
        "core options – active",
        "core options - active",
        "non-core options",
        "stock",
        "excludes loan balances",
        "excludes planlevel accounts forfeitures and loan balances",
    }

    tokens = [getattr(el, "content", "").strip() for el in (elements or []) if getattr(el, "content", None)]
    out = []

    i = 0
    while i < len(tokens) - 4:
        t_name = tokens[i]
        t1 = tokens[i+1] if i+1 < len(tokens) else ""
        t2 = tokens[i+2] if i+2 < len(tokens) else ""
        t3 = tokens[i+3] if i+3 < len(tokens) else ""
        t4 = tokens[i+4] if i+4 < len(tokens) else ""

        m1 = MONEY.match(t1); p1 = PCT.match(t2)
        m2 = MONEY.match(t3); p2 = PCT.match(t4)

        n = norm(t_name)
        if n and n not in SKIP and m1 and p1 and m2 and p2:
            dollars = float(str(m1.group(1)).replace(",", ""))
            out.append({"name": t_name, "norm": n, "value": dollars})
            i += 5
            continue

        i += 1

    print(f"[AA][SEEDS] extracted {len(out)} funds with current values")
    for j, r in enumerate(out[:10], 1):
        print(f"  [{j}] {r['name']}  -> ${r['value']:,}")

    return out

# NEW: Build a *shared* AA array (list of {page, rows}) and cache it on app.state
def _build_aa_pages_structured(draft_pages_data: List[Dict[str, Any]], aa_pages: List[int]) -> List[Dict[str, Any]]:
    """
    Calls analyzers.aa_extractor.extract_asset_allocation_page for each AA page and
    returns a normalized list of blocks: [{ 'page': int, 'rows': [...] }, ...].

    Supports multiple extractor signatures:
      - extract_asset_allocation_page(elements, page_num, page_height=...)
      - extract_asset_allocation_page(elements, page_num)
      - extract_asset_allocation_page(elements)
    And multiple return shapes:
      - {'page': <int>, 'rows': [...]}
      - {'rows': [...]}  (page inferred)
      - ([...])          (rows only; page inferred)
      - (<page>, [...])  (tuple)
    """
    out: List[Dict[str, Any]] = []
    if not aa_pages:
        return out

    if extract_asset_allocation_page is None:
        print("[AA][CACHE] aa_extractor not available; skipping AA shared array build.")
        return out

    for pd in draft_pages_data:
        pn = pd.get("page_number")
        if pn not in aa_pages:
            continue

        elems = pd.get("elements", [])
        page_h = pd.get("page_height", None)

        result = None
        # Try most informative signature first, gracefully fallback
        try:
            result = extract_asset_allocation_page(elems, pn, page_height=page_h)
        except TypeError:
            try:
                result = extract_asset_allocation_page(elems, pn)
            except TypeError:
                result = extract_asset_allocation_page(elems)

        # ---- Normalize result into {'page': pn, 'rows': [...]}
        block: Dict[str, Any] = {"page": pn, "rows": []}

        if isinstance(result, dict):
            rows = result.get("rows")
            page_from_result = result.get("page")
            if isinstance(page_from_result, int):
                block["page"] = page_from_result
            if isinstance(rows, list):
                block["rows"] = rows
            else:
                # some extractors may use another key or return rows directly inside dict
                # best-effort: find first list value
                for v in result.values():
                    if isinstance(v, list):
                        block["rows"] = v
                        break

        elif isinstance(result, (list, tuple)):
            if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], list):
                # (page, rows)
                if isinstance(result[0], int):
                    block["page"] = result[0]
                block["rows"] = result[1]
            elif isinstance(result, list):
                # rows only
                block["rows"] = result

        # Keep only non-empty rows
        if block["rows"]:
            # Debug: show which funds we captured for this AA page
            try:
                fund_names = []
                for r in block["rows"]:
                    nm = r.get("norm") or r.get("name")
                    if nm:
                        fund_names.append(str(nm).strip())
                preview = ", ".join(fund_names[:8])
                suffix = "" if len(fund_names) <= 8 else f" ... (+{len(fund_names) - 8} more)"
                print(f"[AA][CACHE][ROWS] page {block['page']}: rows={len(block['rows'])} names={preview}{suffix}")
            except Exception as e:
                print(f"[AA][CACHE][ROWS][WARN] page {block.get('page')}: could not list names ({e})")
            out.append(block)
        else:
            print(f"[AA][CACHE][WARN] page {pn}: extractor returned no rows or unrecognized shape ({type(result).__name__})")

    return out


def _cache_last_aa_extract(aa_blocks: List[Dict[str, Any]]):
    """
    Store the AA blocks in app.state so other analyzers/routes can reuse them.
    Structure:
      app.state.last_aa_extract = {
        'built_at': <epoch seconds>,
        'pages': [35, 36, ...],
        'rows_by_page': { 35: [...], 36: [...], ... },
        'total_rows': <int>
      }
    """
    rows_by_page: Dict[int, List[Dict[str, Any]]] = {}
    total = 0
    pages = []
    for b in aa_blocks or []:
        p = b.get("page")
        r = b.get("rows") or []
        if isinstance(p, int) and isinstance(r, list):
            rows_by_page[p] = r
            total += len(r)
            pages.append(p)

    app.state.last_aa_extract = {
        "built_at": time.time(),
        "pages": sorted(pages),
        "rows_by_page": rows_by_page,
        "total_rows": total,
    }

    print(f"[AA][CACHE] built shared AA array from pages={sorted(pages)} total_rows={total}")

# Page types that need individual AI analysis
# INDIVIDUAL_AI_PAGES = {
#     'expense_ratio',
#     'asset_returns_page',
#     'yearly_asset_returns',
#     'manager_rankings_vs_peers'
# }

class DifferenceCollector:
    def __init__(self):
        self.all_differences = []

    def add_differences(self, differences):
        """Add differences from any page analyzer"""
        # Debug: catch None early
        if differences is None:
            return
        for i, d in enumerate(differences):
            if d is None:
                continue
        self.all_differences.extend([d for d in differences if d is not None])

    async def finalize_with_batch_ai(self):
        """Process all differences with batch AI and return formatted differences"""
        if self.all_differences:
            from utils.ai_batch_analyzer import AIBatchAnalyzer
            ai_batch_analyzer = AIBatchAnalyzer()
            return await ai_batch_analyzer.analyze_differences(self.all_differences)
        else:
            return []

def save_temp_file(upload_file: UploadFile) -> str:
    """Save uploaded file to temporary location."""
    suffix = os.path.splitext(upload_file.filename)[1]
    temp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    with open(temp.name, "wb") as f:
        shutil.copyfileobj(upload_file.file, f)
    return temp.name

def cleanup_temp_files(*file_paths: str):
    """Clean up temporary files."""
    for path in file_paths:
        try:
            if os.path.exists(path):
                os.unlink(path)
        except Exception:
            pass

def classify_document_pages(pages_data: List[Dict], document_name: str) -> Dict[int, str]:
    """Classify all pages in a document and return page type mapping."""
    classifier = PageClassifier()
    page_types = {}

    print(f"\n=== CLASSIFYING {document_name} PAGES ===")
    for page_data in pages_data:
        page_elements = page_data['elements']
        if page_elements:
            page_type = classifier.classify_page(page_elements)
            page_types[page_data['page_number']] = page_type
    
    print(f"=== PAGE CLASSIFICATION SUMMARY ({document_name}) ===")
    for page_num, page_type in sorted(page_types.items()):
        print(f"  Page {page_num}: {page_type}")

    return page_types

def match_pages_by_type(draft_page_types: Dict[int, str],
                       previous_page_types: Dict[int, str]) -> Dict[str, Dict]:
    """Match pages between documents based on their types."""
    matches = {}

    # Group pages by type for each document
    draft_by_type = {}
    previous_by_type = {}

    for page, page_type in draft_page_types.items():
        if page_type not in draft_by_type:
            draft_by_type[page_type] = []
        draft_by_type[page_type].append(page)

    for page, page_type in previous_page_types.items():
        if page_type not in previous_by_type:
            previous_by_type[page_type] = []
        previous_by_type[page_type].append(page)

    # Debug removed: page matching summary
    for page_type in set(list(draft_by_type.keys()) + list(previous_by_type.keys())):
        draft_count = len(draft_by_type.get(page_type, []))
        previous_count = len(previous_by_type.get(page_type, []))

        if draft_count > 0 and previous_count > 0:
            matches[page_type] = {
                'draft_pages': draft_by_type[page_type],
                'previous_pages': previous_by_type[page_type],
                'matched_pairs': list(zip(draft_by_type[page_type], previous_by_type[page_type]))
            }
        elif draft_count > 0:
            matches[page_type] = {
                'draft_pages': draft_by_type[page_type],
                'previous_pages': [],
                'status': 'added_pages'
            }
        elif previous_count > 0:
            matches[page_type] = {
                'draft_pages': [],
                'previous_pages': previous_by_type[page_type],
                'status': 'removed_pages'
            }

    return matches

async def analyze_page_by_type(page_type: str, draft_page_nums: List[int],
                              previous_page_nums: List[int],
                              draft_pages_data: List[Dict],
                              previous_pages_data: List[Dict],
                              quarter_info: Optional[Dict] = None,
                              draft_page_types: Optional[Dict[int, str]] = None,
                              # NEW (non-breaking): optional canonical funds passed only to relevant analyzers
                              canonical_funds: Optional[List[Dict[str, Any]]] = None,
                              # NEW (non-breaking): pass entire draft doc so IOS analyzer can see AA pages
                              all_draft_pages: Optional[List[Dict[str, Any]]] = None
                              ) -> List[Dict]:
    """Analyze differences for a specific page type using type-specific analyzers."""

    # Debug removed: analyzing page type

    # Extract elements from the specified pages
    draft_page_elements = []
    previous_page_elements = []

    for page_num in draft_page_nums:
        for page_data in draft_pages_data:
            if page_data['page_number'] == page_num:
                draft_page_elements.extend(page_data['elements'])
                break

    for page_num in previous_page_nums:
        for page_data in previous_pages_data:
            if page_data['page_number'] == page_num:
                previous_page_elements.extend(page_data['elements'])
                break

    # Route to page-specific analyzers
    if page_type == 'title_page':
        from analyzers.title_page_analyzer import TitlePageAnalyzer
        analyzer = TitlePageAnalyzer()
        return await analyzer.analyze(
            draft_page_elements, previous_page_elements,
            draft_page_nums, previous_page_nums,
            quarter_info=quarter_info
        )

    elif page_type == 'table_of_contents':
        from analyzers.table_of_contents_analyzer import TableOfContentsAnalyzer
        analyzer = TableOfContentsAnalyzer()

        # For TOC, we need to pass all document pages for cross-reference validation
        all_draft_pages_elements_only = [page_data['elements'] for page_data in draft_pages_data]

        return await analyzer.analyze(
            draft_page_elements, previous_page_elements,
            draft_page_nums, previous_page_nums,
            title_page_quarter_info=quarter_info,
            page_classifications=draft_page_types,  # Fix: pass draft_page_types directly
            all_document_pages=all_draft_pages_elements_only
        )

    # elif page_type == 'expense_ratio':
    #     from analyzers.expense_ratio_analyzer import ExpenseRatioAnalyzer
    #     analyzer = ExpenseRatioAnalyzer()
    #     return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    # elif page_type == 'asset_allocation_pie_chart':
    #     from analyzers.pie_chart_analyzer import PieChartAnalyzer
    #     analyzer = PieChartAnalyzer()
    #     return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    elif page_type == 'asset_returns_page':
        from analyzers.asset_returns_analyzer import AssetReturnsAnalyzer
        analyzer = AssetReturnsAnalyzer()
        return await analyzer.analyze(
            draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums,
            all_draft_pages=draft_pages_data,
            draft_page_types=draft_page_types,
            quarter_info=quarter_info,
            all_previous_pages=previous_pages_data,
        )

    elif page_type == 'yearly_asset_returns':
        from analyzers.yearly_returns_analyzer import YearlyReturnsAnalyzer
        analyzer = YearlyReturnsAnalyzer()
        return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    elif page_type == 'manager_rankings_vs_peers':
        from analyzers.manager_rankings_analyzer import ManagerRankingsAnalyzer
        analyzer = ManagerRankingsAnalyzer()
        return await analyzer.analyze(
            draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums,
            quarter_info=quarter_info
        )

    # elif page_type == 'asset_allocation_annual_change':
    #     from analyzers.allocation_change_analyzer import AllocationChangeAnalyzer
    #     analyzer = AllocationChangeAnalyzer()
    #     return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    elif page_type == 'investment_options_summary':
        # NOTE: This analyzer can optionally use canonical_funds if provided (Excel-backed checks).
        # Keep import path exactly as in your codebase to avoid breaking changes.
        from analyzers.investment_options_analyzer import InvestmentOptionsAnalyzer

        # --- NEW (non-breaking): precheck overlap (for logging only) ---
        if canonical_funds:
            source = os.environ.get("EXCEL_CANON_SOURCE", "unknown")
            print(f"[EXCEL][CANON] using canonical funds from: {source}; count={len(canonical_funds)}")

            # Build quick page-hints set from draft IOS page elements (string content only)
            page_texts = [
                getattr(el, "content", "") for el in draft_page_elements
                if getattr(el, "content", None)
            ]
            page_norms = {_norm_text(t) for t in page_texts if t}
            excel_norms = { _safe_get(cf, "norm") for cf in canonical_funds if _safe_get(cf, "norm") }
            overlap = len(page_norms & excel_norms)
            print(f"[EXCEL][PRECHECK] IOS page↔Excel overlap: {overlap} of {len(excel_norms)} canonical names")

            # Warn if names look numeric
            names = [_safe_get(cf, "name", "") for cf in canonical_funds]
            numeric_like = sum(1 for n in names if _mostly_numeric(n) or len(n) < 4)
            total = len(names)
            if total:
                frac = numeric_like / total
                if frac > 0.6:
                    print(f"[EXCEL][WARN] {numeric_like}/{total} ({frac:.0%}) canonical 'names' look numeric/invalid. "
                          f"Check Excel loader column mapping.")

        analyzer = InvestmentOptionsAnalyzer()
        # NEW (non-breaking): pass all_draft_pages + draft_page_types so IOS analyzer
        # can look at ALL AA pages, not just the IOS page itself.
        return await analyzer.analyze(
            draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums,
            canonical_funds=canonical_funds,
            all_draft_pages=draft_pages_data if all_draft_pages is None else all_draft_pages,
            draft_page_types=draft_page_types,
            quarter_info=quarter_info
        )

    # elif page_type == 'market_environment_content':
    #     from analyzers.market_environment_analyzer import MarketEnvironmentAnalyzer
    #     analyzer = MarketEnvironmentAnalyzer()
    #     return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    elif page_type == 'section_header':
        from analyzers.section_header_analyzer import SectionHeaderAnalyzer
        analyzer = SectionHeaderAnalyzer()
        return await analyzer.analyze(draft_page_elements, previous_page_elements, draft_page_nums, previous_page_nums)

    else:
        # Skip unknown page types or pages without specific analyzers yet
        print(f"   Skipping {page_type} - no specific analyzer implemented")
        return []

@app.post("/api/compare", response_model=DocumentComparisonResult)
async def compare_documents(
    file1: UploadFile = File(..., description="Draft document to review"),
    file2: UploadFile = File(..., description="Previous quarter reference document"),
    document_type: Optional[str] = Form("financial_report"),
    analysis_mode: Optional[str] = Form("page_type_analysis"),
    quarter: Optional[int] = Form(2, description="Quarter number (1-4)"),
    year: Optional[int] = Form(2023, description="Year")
):
    """
    Perform intelligent document comparison using page type classification.
    """
    start_time = time.time()

    # Create quarter info dictionary
    quarter_info = {
        "quarter": quarter,
        "year": year
    }

    # Debug removed: review start

    # Validate file types
    if not all(f.filename.lower().endswith('.pdf') for f in [file1, file2]):
        raise HTTPException(status_code=400, detail="Both files must be PDF documents")

    # Save uploaded files temporarily
    draft_path = save_temp_file(file1)
    previous_quarter_path = save_temp_file(file2)

    try:
        # Extract structured elements from both documents
        # Debug removed: extracting elements
        draft_pages_data = extract_pages_structured(draft_path)
        previous_quarter_pages_data = extract_pages_structured(previous_quarter_path)

        # Debug removed: page count

        # Classify pages by type
        draft_page_types = classify_document_pages(draft_pages_data, "DRAFT")
        previous_page_types = classify_document_pages(previous_quarter_pages_data, "PREVIOUS")

        # --- NEW: Build & cache a shared AA array (so any analyzer can reuse it) ---
        aa_pages = [p for p, t in draft_page_types.items() if t == 'asset_allocation_annual_change']
        print(f"[AA][BUILD] Found {len(aa_pages)} AA pages in draft: {aa_pages}")
        aa_blocks = _build_aa_pages_structured(draft_pages_data, aa_pages)
        print(f"[AA][BUILD] Built {len(aa_blocks)} AA blocks with total rows: {sum(len(b.get('rows', [])) for b in aa_blocks)}")
        if aa_blocks:
            _cache_last_aa_extract(aa_blocks)
            # --- NEW: Populate AA shared cache for analyzers ---
            from analyzers.aa_shared import set_shared
            rows_by_page = {b['page']: b['rows'] for b in aa_blocks if 'page' in b and 'rows' in b}
            set_shared(rows_by_page)
        else:
            # Still clear any prior cache to avoid stale reads
            app.state.last_aa_extract = {
                "built_at": time.time(), "pages": [], "rows_by_page": {}, "total_rows": 0
            }
            from analyzers.aa_shared import clear_shared
            clear_shared()
            print("[AA][CACHE] no AA pages found; cache cleared.")

        # Match pages by type
        page_matches = match_pages_by_type(draft_page_types, previous_page_types)

        # Initialize difference collector
        difference_collector = DifferenceCollector()


        # Analyze differences by page type using specialized analyzers
        for page_type, match_info in page_matches.items():
            if page_type == 'unknown':
                continue  # Skip unknown pages

            draft_pages_of_type = match_info.get('draft_pages', [])
            previous_pages_of_type = match_info.get('previous_pages', [])

            # Add differences for this page type (no Excel on this endpoint)
            type_differences = await analyze_page_by_type(
                page_type, draft_pages_of_type, previous_pages_of_type,
                draft_pages_data, previous_quarter_pages_data,
                quarter_info=quarter_info,
                draft_page_types=draft_page_types,
                canonical_funds=None,  # explicit None
                all_draft_pages=draft_pages_data  # NEW (non-breaking): so IOS analyzer can inspect AA pages
            )

            # Add all differences to collector for batch AI processing
            difference_collector.add_differences(type_differences)
            # Debug removed: differences added

        # --- NEW: Add intra-document footer duplicate page-number checks ---
        footer_dup_diffs = _find_duplicate_footer_numbers_on_draft_pages(draft_pages_data)
        if footer_dup_diffs:
            difference_collector.add_differences(footer_dup_diffs)

        # Debug removed: batch AI analysis
        # --- NEW: Prioritize page-number errors (dedupe per page) ---
        difference_collector.all_differences = _prioritize_page_number_errors(difference_collector.all_differences)
        # Finalize all differences with batch AI analysis
        all_differences = await difference_collector.finalize_with_batch_ai()

        # ---------- Generate page dimensions map for frontend ----------
        page_dimensions: Dict[int, Dict[str, Any]] = {}
        for page_data in draft_pages_data:
            # Always provide width/height as before
            entry = {
                'width': page_data['page_width'],
                'height': page_data['page_height'],
            }
            # NEW (non-breaking): include optional crop/rotation metadata if present.
            # Frontend can use these with zero-safe defaults to correct overlay alignment on cropped pages.
            # We accept multiple possible key names to match whatever pdf_utils provides.
            crop_left  = _safe_get(page_data, 'crop_left',  _safe_get(page_data, 'cropLeft',  0))
            crop_bottom= _safe_get(page_data, 'crop_bottom',_safe_get(page_data, 'cropBottom',0))
            rotation   = _safe_get(page_data, 'rotation',   0)

            # Only attach if non-zero or explicitly provided.
            entry['cropLeft'] = float(crop_left or 0)
            entry['cropBottom'] = float(crop_bottom or 0)
            entry['rotation'] = int(rotation or 0)

            # If MediaBox/CropBox details are available, pass them through (optional).
            for k_src, k_dst in [
                ('mediaBox', 'mediaBox'),
                ('cropBox', 'cropBox'),
                ('media_box', 'mediaBox'),
                ('crop_box', 'cropBox'),
            ]:
                val = _safe_get(page_data, k_src)
                if val is not None:
                    entry[k_dst] = val

            page_dimensions[page_data['page_number']] = entry

        # ---------- Robust debug: identify None/empty diffs and print pages + positions ----------
        # Debug removed: difference inspection

        processing_time = time.time() - start_time

        # Calculate confidence score based on number of analyzed pages
        total_analyzed_pages = sum(1 for page_type in page_matches.keys() if page_type != 'unknown')
        confidence_score = min(0.95, 0.7 + (total_analyzed_pages * 0.05))

        # Generate simple summary from differences
        critical_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'critical'])
        high_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'high'])
        medium_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'medium'])
        low_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'low'])

        overall_summary = (
            f"Q{quarter} {year} document review complete. "
            f"Found {len(all_differences)} differences: {critical_count} critical, "
            f"{high_count} high priority, {medium_count} medium priority, {low_count} low priority."
        )

        key_insights = []
        if critical_count > 0:
            key_insights.append(f"{critical_count} critical issues require immediate attention")
        if high_count > 0:
            key_insights.append(f"{high_count} high priority issues should be reviewed")

        risk_areas = []
        critical_page_types = set()
        for d in all_differences:
            if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'critical':
                if _safe_get(d, 'originalElement'):
                    critical_page_types.add(f"Page {_safe_get(_safe_get(d, 'originalElement'), 'page')}")
                elif _safe_get(d, 'newElement'):
                    critical_page_types.add(f"Page {_safe_get(_safe_get(d, 'newElement'), 'page')}")

        for page_ref in critical_page_types:
            risk_areas.append(f"Critical issues found on {page_ref}")

        result = DocumentComparisonResult(
            differences=all_differences,
            overallSummary=overall_summary,
            keyInsights=key_insights if key_insights else ["No critical issues found"],
            riskAreas=risk_areas if risk_areas else ["No high-risk areas identified"],
            processingTime=processing_time,
            confidenceScore=confidence_score,
            pageDimensions=page_dimensions
        )

        # Debug removed: review complete
        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Page-type document review failed: {str(e)}")

    finally:
        # Clean up temporary files
        cleanup_temp_files(draft_path, previous_quarter_path)

@app.post("/api/review-with-backup", response_model=DocumentComparisonResult)
async def review_with_backup_files(
    draft: UploadFile = File(..., description="Draft document"),
    previous_quarter: UploadFile = File(..., description="Previous quarter document"),
    backup_files: List[UploadFile] = File(..., description="Backup files (Excel, PDFs)"),
    quarter: Optional[int] = Form(2, description="Quarter number (1-4)"),
    year: Optional[int] = Form(2023, description="Year")
):
    """
    Comprehensive financial review including backup file validation.
    Note: This endpoint will be updated to use page classification in the future.
    """
    # For now, redirect to the new compare endpoint
    # return await compare_documents(draft, previous_quarter, quarter=quarter, year=year)

    # NEW (non-breaking): The endpoint now *augments* compare with Excel-backed validation when backup files contain Excel.
    start_time = time.time()

    # Create quarter info dictionary
    quarter_info = {
        "quarter": quarter,
        "year": year
    }

    print(f"📄 Page-Type Based Review (with backups): {draft.filename} (draft) vs {previous_quarter.filename} (previous quarter)")
    print(f"📅 Quarter: Q{quarter} {year}")
    print(f"📎 Backup files received: {len(backup_files)}")

    # Validate file types for the two required PDFs
    if not all(f.filename.lower().endswith('.pdf') for f in [draft, previous_quarter]):
        raise HTTPException(status_code=400, detail="Draft and previous quarter must be PDF documents")

    # ---- Save uploaded files temporarily ----
    draft_path = save_temp_file(draft)
    previous_quarter_path = save_temp_file(previous_quarter)
    backup_paths: List[str] = []
    excel_paths: List[str] = []

    # NEW (non-breaking): save backups and detect Excel files
    try:
        for f in backup_files or []:
            p = save_temp_file(f)
            backup_paths.append(p)
            if (f.filename or "").lower().endswith((".xlsx", ".xls")):
                excel_paths.append(p)
    except Exception as e:
        print(f"[EXCEL][WARN] Unable to save backup files: {e}")

    try:
        # ---- Extract structured elements and classify FIRST (so we can build seeds) ----
        print("\n📄 Extracting elements from documents...")
        draft_pages_data = extract_pages_structured(draft_path)
        previous_quarter_pages_data = extract_pages_structured(previous_quarter_path)

        print(f"Draft: {len(draft_pages_data)} pages, Previous Quarter: {len(previous_quarter_pages_data)} pages")

        # ---- Classify pages by type ----
        draft_page_types = classify_document_pages(draft_pages_data, "DRAFT")
        previous_page_types = classify_document_pages(previous_quarter_pages_data, "PREVIOUS")

        # DEBUG: Print all page classifications
        print("\n[DEBUG] Draft page classifications:")
        for pg, ptype in sorted(draft_page_types.items()):
            print(f"  Page {pg}: {ptype}")

        # ---- Build AA seeds from draft (if present) ----
        aa_seed_values: List[Dict[str, Any]] = []
        aa_pages: List[int] = []
        try:
            aa_pages = [p for p, t in draft_page_types.items() if t == 'asset_allocation_annual_change']
            if aa_pages:
                aa_elements = []
                for pd in draft_pages_data:
                    if pd['page_number'] in aa_pages:
                        aa_elements.extend(pd['elements'])
                        break
                aa_seed_values = _aa_extract_value_seeds(aa_elements)
        except Exception as e:
            print(f"[AA][SEEDS][WARN] Failed to extract AA seeds: {e}")

        # ---- NEW: Build & cache a shared AA array (so analyzers can reuse it) ----
        print(f"[AA][BUILD] Found {len(aa_pages)} AA pages in draft: {aa_pages}")
        aa_blocks = _build_aa_pages_structured(draft_pages_data, aa_pages)
        print(f"[AA][BUILD] Built {len(aa_blocks)} AA blocks with total rows: {sum(len(b.get('rows', [])) for b in aa_blocks)}")
        if aa_blocks:
            _cache_last_aa_extract(aa_blocks)
            # --- Populate AA shared cache for analyzers ---
            from analyzers.aa_shared import set_shared
            rows_by_page = {b['page']: b['rows'] for b in aa_blocks if 'page' in b and 'rows' in b}
            set_shared(rows_by_page)
        else:
            app.state.last_aa_extract = {
                "built_at": time.time(), "pages": [], "rows_by_page": {}, "total_rows": 0
            }
            from analyzers.aa_shared import clear_shared
            clear_shared()
            print("[AA][CACHE] no AA pages found; cache cleared.")

        # ---- Load canonical funds from Excel backups (value-first default) ----
        canonical_funds = None
        excel_source = "none"

        if excel_paths:
            lists = []

            # 1) VALUE-FIRST (default)
            if load_canonical_funds_from_values:
                for p in excel_paths:
                    try:
                        lst = load_canonical_funds_from_values(p, aa_seed_values, abs_tol=1.0, pct_tol=0.01)
                        print(f"[EXCEL][VALUES] {os.path.basename(p)} -> {len(lst)} funds")
                        if lst:
                            lists.append(lst)
                            excel_source = "values"
                    except Exception as e:
                        print(f"[EXCEL][VALUES][WARN] {os.path.basename(p)}: {e}")

            # 2) SEEDED fallback
            if not lists and load_canonical_funds_seeded:
                for p in excel_paths:
                    try:
                        lst = load_canonical_funds_seeded(p, aa_seed_values)
                        print(f"[EXCEL][SEED] {os.path.basename(p)} -> {len(lst)} funds")
                        if lst:
                            lists.append(lst)
                            excel_source = "seeded"
                    except Exception as e:
                        print(f"[EXCEL][SEED][WARN] {os.path.basename(p)}: {e}")

            # 3) LEGACY fallback
            if not lists and load_canonical_funds and merge_canonical_lists:
                for p in excel_paths:
                    try:
                        lst = load_canonical_funds(p)
                        print(f"[EXCEL][LEGACY] {os.path.basename(p)} -> {len(lst)} funds")
                        if lst:
                            lists.append(lst)
                            excel_source = "legacy"
                    except Exception as e:
                        print(f"[EXCEL][LEGACY][WARN] {os.path.basename(p)}: {e}")

            if lists and merge_canonical_lists:
                canonical_funds = merge_canonical_lists(lists)
                print(f"[EXCEL][CANON] source={excel_source} count={len(canonical_funds)}")
                os.environ["EXCEL_CANON_SOURCE"] = excel_source
        else:
            print("[EXCEL] No Excel backups provided; skipping Excel cross-checks.")

        # ---- Match pages by type ----
        page_matches = match_pages_by_type(draft_page_types, previous_page_types)

        # ---- Initialize difference collector ----
        difference_collector = DifferenceCollector()

        # ---- Analyze differences by page type using specialized analyzers ----
        for page_type, match_info in page_matches.items():
            if page_type == 'unknown':
                continue  # Skip unknown pages

            draft_pages_of_type = match_info.get('draft_pages', [])
            previous_pages_of_type = match_info.get('previous_pages', [])

            # --- NEW: Per-page iteration to attach errors to specific pages ---
            # Pair draft pages with previous pages by position (e.g., 1st draft with 1st previous, etc.)
            max_pages = max(len(draft_pages_of_type), len(previous_pages_of_type))
            for idx in range(max_pages):
                draft_pg = draft_pages_of_type[idx] if idx < len(draft_pages_of_type) else None
                prev_pg = previous_pages_of_type[idx] if idx < len(previous_pages_of_type) else None

                # Skip if both are missing (shouldn't happen, but be safe)
                if draft_pg is None and prev_pg is None:
                    continue

                draft_pgs = [draft_pg] if draft_pg is not None else []
                prev_pgs = [prev_pg] if prev_pg is not None else []

                # --- Special logging for IOS with Excel (keep as-is for this iteration) ---
                if page_type == 'investment_options_summary' and canonical_funds and draft_pg is not None:
                    page_texts = []
                    for pd in draft_pages_data:
                        if pd['page_number'] == draft_pg:
                            for el in pd['elements']:
                                if getattr(el, "content", None):
                                    page_texts.append(el.content)
                            break
                    page_norms = {_norm_text(t) for t in page_texts if t}
                    excel_norms = { _safe_get(cf, "norm") for cf in canonical_funds if _safe_get(cf, "norm") }
                    overlap = len(page_norms & excel_norms)
                    print(f"[EXCEL][PRECHECK] IOS page {draft_pg}↔Excel overlap: {overlap} of {len(excel_norms)} canonical names")

                # Analyze this single page (or page pair)
                type_differences = await analyze_page_by_type(
                    page_type, draft_pgs, prev_pgs,
                    draft_pages_data, previous_quarter_pages_data,
                    quarter_info=quarter_info,
                    draft_page_types=draft_page_types,
                    canonical_funds=canonical_funds,
                    all_draft_pages=draft_pages_data
                )

                # Add all differences to collector for batch AI processing
                difference_collector.add_differences(type_differences)
                page_label = f"pages {draft_pg}/{prev_pg}" if draft_pg and prev_pg else f"page {draft_pg or prev_pg}"
                print(f"   -> {page_type} {page_label}: Added {len(type_differences)} differences")

        # --- NEW: Add intra-document footer duplicate page-number checks ---
        footer_dup_diffs = _find_duplicate_footer_numbers_on_draft_pages(draft_pages_data)
        if footer_dup_diffs:
            difference_collector.add_differences(footer_dup_diffs)

        print(f"\n🤖 Processing batch AI analysis...")
        # --- NEW: Prioritize page-number errors (dedupe per page) ---
        difference_collector.all_differences = _prioritize_page_number_errors(difference_collector.all_differences)
        # Finalize all differences with batch AI analysis
        all_differences = await difference_collector.finalize_with_batch_ai()

        # ---------- Generate page dimensions map for frontend ----------
        page_dimensions: Dict[int, Dict[str, Any]] = {}
        for page_data in draft_pages_data:
            # Always provide width/height as before
            entry = {
                'width': page_data['page_width'],
                'height': page_data['page_height'],
            }
            # NEW (non-breaking): include optional crop/rotation metadata if present.
            crop_left  = _safe_get(page_data, 'crop_left',  _safe_get(page_data, 'cropLeft',  0))
            crop_bottom= _safe_get(page_data, 'crop_bottom',_safe_get(page_data, 'cropBottom',0))
            rotation   = _safe_get(page_data, 'rotation',   0)
            entry['cropLeft'] = float(crop_left or 0)
            entry['cropBottom'] = float(crop_bottom or 0)
            entry['rotation'] = int(rotation or 0)
            for k_src, k_dst in [
                ('mediaBox', 'mediaBox'),
                ('cropBox', 'cropBox'),
                ('media_box', 'mediaBox'),
                ('crop_box', 'cropBox'),
            ]:
                val = _safe_get(page_data, k_src)
                if val is not None:
                    entry[k_dst] = val
            page_dimensions[page_data['page_number']] = entry

        # ---------- Robust debug: identify None/empty diffs and print pages + positions ----------
        print(f"\n📊 Found {len(all_differences or [])} total differences across all page types")
        for i, diff in enumerate(all_differences or []):
            if diff is None:
                print(f"[API] ⚠️ Difference #{i} is None")
                continue

            try:
                diff_id = (
                    _safe_get(diff, "id")
                    or _safe_get(diff, "diff_id")
                    or f"idx-{i}"
                )
                page = _safe_page(diff)

                ne = _dbg_rect(_safe_get(diff, "newElement") or _safe_get(diff, "draft_element"))
                oe = _dbg_rect(_safe_get(diff, "originalElement") or _safe_get(diff, "previous_element"))

                pd_dbg = _dbg_page_dims(page_dimensions, page)

                print(f"[API] diff={diff_id} page={page} type={_safe_get(diff,'type')} cat={_safe_get(diff,'category')}")
                print(f"      new.pos={ne}  orig.pos={oe}")
                print(f"      pageDims={pd_dbg}")

                # Warn if no elements present under any expected key
                has_any_elem = any(
                    _safe_get(diff, k) is not None
                    for k in ("newElement", "originalElement", "draft_element", "previous_element")
                )
                if not has_any_elem:
                    print(f"[API] ⚠️ Difference {diff_id} has no element objects: {repr(diff)[:300]}")

            except Exception as e:
                preview = repr(diff)[:500]
                print(f"[API] ❌ Error inspecting diff #{i}: {e}. Raw: {preview}")

        processing_time = time.time() - start_time

        # Calculate confidence score based on number of analyzed pages
        total_analyzed_pages = sum(1 for page_type in page_matches.keys() if page_type != 'unknown')
        confidence_score = min(0.95, 0.7 + (total_analyzed_pages * 0.05))

        # Generate simple summary from differences
        critical_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'critical'])
        high_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'high'])
        medium_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'medium'])
        low_count = len([d for d in all_differences if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'low'])

        overall_summary = (
            f"Q{quarter} {year} document review complete. "
            f"Found {len(all_differences)} differences: {critical_count} critical, "
            f"{high_count} high priority, {medium_count} medium priority, {low_count} low priority."
        )

        key_insights = []
        if critical_count > 0:
            key_insights.append(f"{critical_count} critical issues require immediate attention")
        if high_count > 0:
            key_insights.append(f"{high_count} high priority issues should be reviewed")

        risk_areas = []
        critical_page_types = set()
        for d in all_differences:
            if _safe_get(_safe_get(d, 'aiAnalysis'), 'significance') == 'critical':
                if _safe_get(d, 'originalElement'):
                    critical_page_types.add(f"Page {_safe_get(_safe_get(d, 'originalElement'), 'page')}")
                elif _safe_get(d, 'newElement'):
                    critical_page_types.add(f"Page {_safe_get(_safe_get(d, 'newElement'), 'page')}")

        for page_ref in critical_page_types:
            risk_areas.append(f"Critical issues found on {page_ref}")

        result = DocumentComparisonResult(
            differences=all_differences,
            overallSummary=overall_summary,
            keyInsights=key_insights if key_insights else ["No critical issues found"],
            riskAreas=risk_areas if risk_areas else ["No high-risk areas identified"],
            processingTime=processing_time,
            confidenceScore=confidence_score,
            pageDimensions=page_dimensions
        )

        print(f"✅ Page-type based review (with backups) complete in {processing_time:.2f}s")
        return result

    except Exception as e:
        print(f"❌ Error during page-type review with backups: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Page-type document review with backups failed: {str(e)}")

    finally:
        # Clean up temporary files
        cleanup_temp_files(draft_path, previous_quarter_path, *backup_paths)

@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "message": "Document comparison API is running"}

# NEW: quick debug endpoint to fetch the most recent AA extract built during any run
@app.get("/api/aa-latest")
async def aa_latest():
    """
    Returns the last built AA shared array.
    Structure:
      {
        "built_at": 1730680000.123,
        "pages": [35, 36],
        "total_rows": 30,
        "rows_by_page": { "35": [...], "36": [...] }
      }
    """
    cache = getattr(app.state, "last_aa_extract", None)
    if not cache:
        return {"pages": [], "rows_by_page": {}, "total_rows": 0, "built_at": None}
    # JSON-safe: convert int keys to str for rows_by_page
    rbp = cache.get("rows_by_page", {})
    rbp_json: Dict[str, Any] = {str(k): v for k, v in rbp.items()}
    return {
        "built_at": cache.get("built_at"),
        "pages": cache.get("pages", []),
        "total_rows": cache.get("total_rows", 0),
        "rows_by_page": rbp_json
    }

@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "message": "Page-Type Based Document Comparison API",
        "version": "2.0.0",
        "endpoints": {
            "compare": "/api/compare - Intelligent page-type based document comparison",
            "review_with_backup": "/api/review-with-backup - Comparison that also ingests Excel/PDF backups",
            "aa_latest": "/api/aa-latest - Return the latest shared AA array",
            "health": "/api/health - Health check"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)

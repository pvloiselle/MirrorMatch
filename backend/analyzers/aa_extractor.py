from typing import List, Dict, Any, Optional, Tuple
import re
import json
import math

# Master debug toggle for this module.
DEBUG_AA_EXTRACTOR = True
HEADER_NORMS = {
    "total plan",
    "asset allocation options",
    "core options passive",
    "core options active",
    "non core options",
    "non-core options",
}


def _dbg_print(msg: str):
    """Utility so we don't repeat the if-check everywhere."""
    if DEBUG_AA_EXTRACTOR:
        print(msg)


# -------------------------
# Normalization helpers
# -------------------------

def _norm_text(s: str) -> str:
    s = " ".join((s or "").split()).lower()
    # allow hyphens and apostrophes because they're meaningful in fund names
    s = re.sub(r"[^\w\s\-']", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# -------------------------
# Value parsing helpers
# -------------------------

_money_re = re.compile(
    r"""
    ^\s*
    \$?              # optional dollar sign
    \(?              # possible open paren for negatives
    [+-]?
    \d{1,3}          # first group of up to 3 digits
    (?:,\d{3})*      # any number of ,### groups
    (?:\.\d+)?       # optional decimal
    \)?              # possible close paren for negatives
    \s*$
    """,
    re.VERBOSE,
)

_pct_re = re.compile(r"^\s*[+-]?\d{1,3}(?:\.\d+)?\s*%?\s*$")


def _maybe_money(val: str) -> Optional[float]:
    """
    Return float if the text looks like a dollar-ish number, else None.
    Handles ($12,345.67) style negatives, commas, $, %, etc.
    """
    if not isinstance(val, str):
        # if it's already numeric-like, just try float()
        try:
            return float(val)
        except Exception:
            return None

    txt = val.strip()
    if not _money_re.match(txt):
        return None

    neg = txt.startswith("(") and txt.endswith(")")
    core = txt.strip("()").replace(",", "").replace("$", "").strip()
    try:
        num = float(core)
        if neg:
            num = -num
        return num
    except Exception:
        return None


def _maybe_pct(val: str) -> Optional[float]:
    """
    Return float percent value if it looks percentage-y, else None.
    "4.37" or "4.37%" -> 4.37
    """
    if not isinstance(val, str):
        try:
            # already numeric-like
            return float(val)
        except Exception:
            return None

    txt = val.strip().replace("%", "")
    if not _pct_re.match(txt):
        return None
    try:
        return float(txt)
    except Exception:
        return None


# -------------------------
# Fund-name helpers
# -------------------------

def _is_vintage_token(token: str) -> bool:
    """Detect 4-digit vintage years (e.g., 2025, 2030) used in TDF names."""
    if not token:
        return False
    core = token.strip("()")
    if not core.isdigit() or len(core) != 4:
        return False
    try:
        year = int(core)
        return 1900 <= year <= 2100
    except Exception:
        return False


# -------------------------
# Geometry helpers
# -------------------------

def _get_el_pos(el: Any) -> Dict[str, float]:
    """
    Gracefully pull {x,y,width,height} out of either:
    - a DocumentElement with a Position dataclass
    - a dict with a "position" dict
    We now explicitly handle dataclass-style .position.x, etc.
    """
    # get the 'position' obj or dict
    if isinstance(el, dict):
        pos = el.get("position", {}) or {}
    else:
        pos = getattr(el, "position", {}) or {}

    out: Dict[str, float] = {}

    # Case 1: dict-like position
    if isinstance(pos, dict):
        for k in ("x", "y", "width", "height"):
            v = pos.get(k)
            if v is not None:
                try:
                    out[k] = float(v)
                except Exception:
                    pass
        return out

    # Case 2: object-like position (e.g. dataclass Position(x=..., y=...))
    for k in ("x", "y", "width", "height"):
        if hasattr(pos, k):
            try:
                out[k] = float(getattr(pos, k))
            except Exception:
                pass

    return out


def _get_el_text(el: Any) -> str:
    """Gracefully get .content from either a DocumentElement or dict."""
    if isinstance(el, dict):
        return str(el.get("content", "") or "")
    return str(getattr(el, "content", "") or "")


# -------------------------
# Table region detection
# -------------------------

def _looks_like_table_row_label(text_norm: str) -> bool:
    """
    Heuristic for: "does this look like an AA table row label / fund name?"
    We use this to decide where the real table starts vertically.

    We consider:
    - "total plan"
    - things containing "retirement"
    - "asset allocation options"
    - things that end in trust / value / index / stock / bond / income / fund / core plus / stable value / equity / plus bond / market index / company stock
    """
    if not text_norm:
        return False

    if "total plan" in text_norm:
        return True
    if "asset allocation options" in text_norm:
        return True
    if "retirement" in text_norm:
        return True
    if "in retirement" in text_norm:
        return True
    if "retirement income" in text_norm:
        return True
    if "lifetime" in text_norm:
        return True

    ENDING_KEYWORDS = (
        " trust",
        " value",
        " index",
        " stock",
        " bond",
        " income",
        " fund",
        " core plus",
        " stable value",
        " equity",
        " plus bond",
        " market index",
        " company stock",
        " lifetime",
        " retirement",
    )
    for kw in ENDING_KEYWORDS:
        if text_norm.endswith(kw):
            return True

    return False


def _compute_table_start_y(page_elements: List[Any]) -> Optional[float]:
    """
    Find the earliest Y at which the *actual holdings table* starts.
    Strategy:
      - Look at all elements whose text looks like a real table row label
        (TOTAL PLAN, Retirement 2045 Trust, Stable Value, etc.)
      - Take the minimum y among those
      - Use that as table_start_y
    """
    candidate_y_vals: List[float] = []

    for el in page_elements:
        txt_raw = _get_el_text(el)
        txt_norm = _norm_text(txt_raw)
        if not txt_norm:
            continue

        if _looks_like_table_row_label(txt_norm):
            pos = _get_el_pos(el)
            y = pos.get("y")
            if isinstance(y, (int, float)):
                candidate_y_vals.append(float(y))

    if not candidate_y_vals:
        return None

    start_y = min(candidate_y_vals)
    return start_y


def _filter_elements_to_table_region(page_elements: List[Any]) -> List[Any]:
    """
    Returns only the elements that fall within the body of the AA table:
    - at/after table_start_y
    - before footer region (we drop ~bottom 5%)

    If we cannot determine table_start_y, we fall back to returning everything.
    """
    _dbg_print(f"[AA_EXTRACTOR][FILTER] Called _filter_elements_to_table_region with {len(page_elements)} elements")
    _dbg_print(f"[AA_EXTRACTOR][FILTER] ==== ALL ELEMENTS DUMP ====")
    for idx, el in enumerate(page_elements):
        txt = _get_el_text(el)
        pos = _get_el_pos(el)
        _dbg_print(f"  [{idx}] text='{txt}' x={pos.get('x')} y={pos.get('y')}")
    _dbg_print(f"[AA_EXTRACTOR][FILTER] ==== END ALL ELEMENTS ====")
    
    # DEBUG: First check for ANY text containing "pvl"
    any_pvl = [el for el in page_elements if "pvl" in _get_el_text(el).lower()]
    if any_pvl:
        _dbg_print(f"[AA_EXTRACTOR][PVL] Found {len(any_pvl)} elements containing 'pvl' (any text)")
        for el in any_pvl:
            pos = _get_el_pos(el)
            _dbg_print(f"   text='{_get_el_text(el)}' y={pos.get('y')}")
    
    # DEBUG: track PVL Company Stock through filtering
    pvl_elements = [el for el in page_elements if "pvl" in _get_el_text(el).lower() and "company" in _get_el_text(el).lower()]
    if pvl_elements:
        _dbg_print(f"[AA_EXTRACTOR][PVL] Found {len(pvl_elements)} 'PVL Company Stock' candidates before filtering")
        for el in pvl_elements:
            pos = _get_el_pos(el)
            _dbg_print(f"   PVL text='{_get_el_text(el)}' y={pos.get('y')}")
    
    table_start_y = _compute_table_start_y(page_elements)
    _dbg_print(f"[AA_EXTRACTOR] computed table_start_y={table_start_y}")

    if table_start_y is None:
        # fallback: return everything unchanged
        return page_elements

    # keep only elements whose top y >= table_start_y
    kept: List[Any] = []
    kept_y_vals: List[float] = []

    for el in page_elements:
        pos = _get_el_pos(el)
        y = pos.get("y")
        if isinstance(y, (int, float)):
            if y >= table_start_y:
                kept.append(el)
                kept_y_vals.append(float(y))
        else:
            # If we literally can't read y for this element, keep it
            kept.append(el)

    if not kept_y_vals:
        return kept

    # Compute footer cutoff (98th percentile of y among kept rows to be more inclusive)
    # Changed from 95th to 98th because bottom table rows (like "PVL Stock") were being excluded
    kept_y_vals_sorted = sorted(kept_y_vals)
    idx_98 = int(len(kept_y_vals_sorted) * 0.98)
    idx_98 = max(0, min(idx_98, len(kept_y_vals_sorted) - 1))
    footer_y = kept_y_vals_sorted[idx_98]

    final_list: List[Any] = []
    for el in kept:
        pos = _get_el_pos(el)
        y = pos.get("y")
        if isinstance(y, (int, float)):
            if y <= footer_y + 5.0:
                final_list.append(el)
        else:
            final_list.append(el)

    _dbg_print(
        f"[AA_EXTRACTOR] kept {len(final_list)} elements after region filter "
        f"(footer_y≈{footer_y})"
    )

    # DEBUG: check if PVL survived filtering
    pvl_survived = [el for el in final_list if "pvl" in _get_el_text(el).lower() and "company" in _get_el_text(el).lower()]
    if pvl_elements and not pvl_survived:
        _dbg_print(f"[AA_EXTRACTOR][PVL] ❌ PVL Company Stock was FILTERED OUT")
        for el in pvl_elements:
            pos = _get_el_pos(el)
            y = pos.get('y')
            reason = []
            if table_start_y is not None and isinstance(y, (int, float)) and y < table_start_y:
                reason.append(f"y={y} < table_start_y={table_start_y}")
            if isinstance(y, (int, float)) and y > footer_y + 5.0:
                reason.append(f"y={y} > footer_y={footer_y}")
            _dbg_print(f"   Filtered: '{_get_el_text(el)}' reasons={reason}")
    elif pvl_survived:
        _dbg_print(f"[AA_EXTRACTOR][PVL] ✅ PVL Company Stock survived filtering: {len(pvl_survived)} instance(s)")

    return final_list


# -------------------------
# Row clustering by Y
# -------------------------

def _cluster_rows_by_y(elements: List[Any], y_tol: float = 4.0) -> List[List[Any]]:
    """
    Group elements that live on (approximately) the same horizontal band,
    using their 'y' position.

    Steps:
    - sort by y, then x
    - bucket by y within y_tol
    - inside each bucket, sort by x
    """
    sortable: List[Tuple[float, float, Any]] = []
    for el in elements:
        pos = _get_el_pos(el)
        x = pos.get("x")
        y = pos.get("y")

        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            sortable.append((float(y), float(x), el))
        else:
            # elements with no coords -> shove at the end
            sortable.append((math.inf, math.inf, el))

    sortable.sort(key=lambda t: (t[0], t[1]))

    rows: List[List[Any]] = []
    if not sortable:
        return rows

    current_row: List[Any] = []
    current_y = sortable[0][0]

    for y, x, el in sortable:
        if math.isinf(y):
            # element had no usable coords; make it its own row
            if current_row:
                rows.append(current_row)
                current_row = []
            rows.append([el])
            current_y = y
            continue

        if abs(y - current_y) <= y_tol:
            current_row.append(el)
        else:
            if current_row:
                rows.append(current_row)
            current_row = [el]
            current_y = y

    if current_row:
        rows.append(current_row)

    # final left-to-right order inside each row
    sorted_rows: List[List[Any]] = []
    for row in rows:
        row_sorted = sorted(row, key=lambda el: _get_el_pos(el).get("x", float("inf")))
        sorted_rows.append(row_sorted)

    return sorted_rows


def _row_to_cols(row_elements: List[Any]) -> List[str]:
    """
    Take one clustered row and convert to left→right text cells.
    """
    cols: List[str] = []
    for el in row_elements:
        txt = _get_el_text(el).strip()
        if txt:
            cols.append(txt)
    
    # DEBUG: Show PVL-containing rows
    if any("pvl" in c.lower() for c in cols):
        _dbg_print(f"[AA_EXTRACTOR][ROW] PVL row cols: {cols}")
    
    return cols


def _tokenize_rows_layout_aware(page_elements: List[Any]) -> List[List[str]]:
    """
    Replaces the old _row_chunk_tokens:
    1. Filter to table region (cut header/footer)
    2. Cluster by y
    3. For each row cluster, pull text columns in x order
    """
    filtered = _filter_elements_to_table_region(page_elements)
    row_clusters = _cluster_rows_by_y(filtered)

    token_rows: List[List[str]] = []
    for cluster in row_clusters:
        cols = _row_to_cols(cluster)
        if cols:
            token_rows.append(cols)

    return token_rows


# -------------------------
# Main extraction
# -------------------------

def extract_asset_allocation_page(
    page_elements: List[Any],
    page_number: int
) -> Dict[str, Any]:
    """
    Parse a single Asset Allocation page into a structured form:
    {
      "page": <int>,
      "rows": [
        {
          "name": <str>,
          "norm": <str>,
          "current_value": <float or None>,
          "current_pct": <float or None>,
          "prior_value": <float or None>,
          "prior_pct": <float or None>
        },
        ...
      ],
      "all_text": [... raw strings from page ...]
    }

    Steps:
    - Detect where the actual holdings table starts (table_start_y)
    - Keep only elements in that region (and not in the footer)
    - Cluster by Y to build rows
    - Within each row, read left→right and assign:
        name | curr$ | curr% | prior$ | prior%
    """

    # --- DEBUG: incoming dump ---
    _dbg_print(f"\n[AA_EXTRACTOR] Incoming elements for AA page {page_number}: {len(page_elements)} elements")
    for idx, el in enumerate(page_elements[:30]):
        txt = _get_el_text(el)
        pos = _get_el_pos(el)
        pg = getattr(el, "page", None)
        if pg is None and isinstance(el, dict):
            pg = el.get("page")
        _dbg_print(f"  [{idx}] text={repr(txt)} page={pg} pos={pos}")
    if len(page_elements) > 30:
        _dbg_print(f"  ... (+{len(page_elements) - 30} more elements not shown)")

    # extra deep sample
    if DEBUG_AA_EXTRACTOR and page_elements:
        _dbg_print("[AA_EXTRACTOR] sample raw element[0] full repr():")
        _dbg_print(repr(page_elements[0])[:1000])
        if len(page_elements) > 1:
            _dbg_print("[AA_EXTRACTOR] sample raw element[1] full repr():")
            _dbg_print(repr(page_elements[1])[:1000])

    # --- 1. Build layout-aware token rows ---
    token_rows = _tokenize_rows_layout_aware(page_elements)

    # --- DEBUG: show raw clustered token rows (first ~15) ---
    _dbg_print(f"[AA_EXTRACTOR] page {page_number} token_rows count={len(token_rows)}")
    for i, rowcols in enumerate(token_rows[:15]):
        _dbg_print(f"   token_row[{i}]: {rowcols}")
    if len(token_rows) > 15:
        _dbg_print(f"   ... (+{len(token_rows) - 15} more token rows)")

    structured_rows: List[Dict[str, Any]] = []
    all_text: List[str] = []

    for cols in token_rows:
        all_text.extend(cols)
        if not cols:
            continue

        # Find the fund name: collect text from start of row
        # Handle cases where fund name might be split or embedded with percentages
        # Also detect if first cell has a number prefix that belongs to the previous row
        orphaned_pct: Optional[float] = None
        name_parts: List[str] = []
        raw_name_parts: List[str] = []
        name_end_idx = 0

        for i, c in enumerate(cols):
            c_stripped = c.strip()
            if not c_stripped:
                continue

            # Always collect raw name parts (unmodified)
            raw_name_parts.append(c_stripped)

            words = c_stripped.split()
            has_alpha_token = any(any(ch.isalpha() for ch in w) for w in words)
            has_vintage_token = any(_is_vintage_token(w) for w in words) if i == 0 else False
            has_terminal_tdf_token = any(w.lower() in {"lifetime", "retirement", "income", "in", "retirement income", "in retirement"} for w in words) if i == 0 else False

            # Check if cell has alphabetic content or a vintage year token (for TDFs)
            if has_alpha_token or has_vintage_token or has_terminal_tdf_token:
                # Check if first cell starts with a number (e.g., "3.1 PVL")
                # The number is likely the prior_pct from the previous row
                if i == 0 and c_stripped[0].isdigit():
                    for word in words:
                        pct = _maybe_pct(word)
                        if pct is not None and not any(ch.isalpha() for ch in word):
                            # This is an orphaned percentage belonging to previous row
                            orphaned_pct = pct
                            _dbg_print(f"[AA_EXTRACTOR][DEBUG] Detected orphaned pct {pct} in cell '{c_stripped}' (word '{word}')")
                            continue

                        include_in_name = any(ch.isalpha() for ch in word) or (i == 0 and _is_vintage_token(word))
                        if include_in_name:
                            word_clean = word.strip('()').rstrip('%,.;:')
                            if word_clean:
                                name_parts.append(word_clean)
                else:
                    # Normal case: extract alphabetic words or vintage tokens in the first cell
                    for word in words:
                        include_in_name = any(ch.isalpha() for ch in word) or (i == 0 and _is_vintage_token(word))
                        if include_in_name:
                            # Remove trailing %/punctuation and surrounding parentheses
                            word_clean = word.strip('()').rstrip('%,.;:')
                            if word_clean:
                                name_parts.append(word_clean)
                name_end_idx = i + 1
            elif name_parts:
                # Already collected some name parts and hit a pure numeric cell
                # Stop collecting (we've reached the numeric columns)
                break

        # If we found an orphaned percentage and there's a previous row, assign it
        if orphaned_pct is not None and structured_rows:
            prev_row = structured_rows[-1]
            if prev_row.get("prior_pct") is None:
                prev_row["prior_pct"] = orphaned_pct
                _dbg_print(f"[AA_EXTRACTOR][REPAIR] Assigned orphaned pct {orphaned_pct} to previous row '{prev_row['name']}'")

        if not name_parts:
            continue

        name_cell = " ".join(name_parts)
        raw_name_cell = " ".join(raw_name_parts)
        after = cols[name_end_idx:]

        numeric_bits: List[Optional[float]] = []
        pct_bits: List[Optional[float]] = []

        for cell in after:
            money_val = _maybe_money(cell)
            pct_val = _maybe_pct(cell)

            # treat obvious money first
            if money_val is not None and ("$" in cell or "," in cell or "(" in cell or ")" in cell):
                numeric_bits.append(money_val)
                continue
            if money_val is not None and pct_val is None:
                numeric_bits.append(money_val)
                continue

            if pct_val is not None:
                pct_bits.append(pct_val)
                continue
            # else ignore junk columns

        curr_val = numeric_bits[0] if len(numeric_bits) > 0 else None
        prev_val = numeric_bits[1] if len(numeric_bits) > 1 else None
        curr_pct = pct_bits[0] if len(pct_bits) > 0 else None
        prev_pct = pct_bits[1] if len(pct_bits) > 1 else None

        name_norm = _norm_text(name_cell)
        has_numeric = any(v is not None for v in (curr_val, prev_val, curr_pct, prev_pct))
        is_header = (name_norm in HEADER_NORMS) or (not has_numeric)

        row_obj = {
            "raw_name": raw_name_cell.strip(),
            "name": name_cell.strip(),
            "norm": name_norm,
            "current_value": curr_val,
            "current_pct": curr_pct,
            "prior_value": prev_val,
            "prior_pct": prev_pct,
            "is_header": is_header,
            "row_type": "header" if is_header else "fund",
        }

        structured_rows.append(row_obj)

    # Deduplicate all_text while preserving order
    all_text_unique = list(dict.fromkeys(all_text))

    page_block = {
        "page": page_number,
        "rows": structured_rows,
        "all_text": all_text_unique,
    }

    # --- DEBUG: pretty-print the full extracted array, untruncated ---
    if DEBUG_AA_EXTRACTOR:
        try:
            json_dump = json.dumps(page_block["rows"], indent=2, ensure_ascii=False)
            _dbg_print(
                f"\n[AA_EXTRACTOR] page {page_number} FULL EXTRACTED ARRAY "
                f"({len(page_block['rows'])} rows):\n{json_dump}"
            )
            _dbg_print("-" * 120)
        except Exception as e:
            _dbg_print(f"[AA_EXTRACTOR][DEBUG] Failed to pretty-print full array: {e}")

    # --- DEBUG: summary of all parsed rows ---
    _dbg_print(f"[AA_EXTRACTOR] page {page_number} -> {len(structured_rows)} AA rows parsed (FULL LIST):")
    for i, r in enumerate(structured_rows):
        _dbg_print(f"   ROW[{i}] {r}")
    _dbg_print("[AA_EXTRACTOR] done\n")

    print(f"[AA_EXTRACTOR][DEBUG] Returning page_block for page {page_number}: {len(structured_rows)} rows")
    for i, r in enumerate(structured_rows):
        print(f"   [{i}] {r}")
    return page_block
    for cols in token_rows:
        all_text.extend(cols)
        if not cols:
            continue

        # Only process rows with at least 4 elements below table_start_y
        # (table_start_y is computed earlier in _filter_elements_to_table_region)
        # We'll use the minimum y of the row elements as the row y
        row_ys = [(_get_el_pos(el).get('y')) for el in cols if isinstance(_get_el_pos(el).get('y'), (int, float))]
        row_y = min(row_ys) if row_ys else None
        # Use a global variable to store table_start_y for this page
        global _last_table_start_y
        try:
            _last_table_start_y
        except NameError:
            _last_table_start_y = None
        if row_y is not None and _last_table_start_y is not None and row_y >= _last_table_start_y and len(cols) < 4:
            _dbg_print(f"[AA_EXTRACTOR][ERROR] Row at y={row_y} has only {len(cols)} elements (below table_start_y={_last_table_start_y}): {cols}")
            continue

        # ...existing code for name extraction and row parsing...

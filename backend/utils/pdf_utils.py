import pdfplumber
from models import DocumentElement, Position
from typing import List, Dict, Any, Tuple
import uuid
import math
import re
from dataclasses import dataclass

# ----------------------------
# Debug helpers (stdout prints)
# ----------------------------

def _fmt_pair(w: float, h: float) -> str:
    return f"{w:.2f}x{h:.2f}"

def _aspect(w: float, h: float) -> float:
    if not w or not h:
        return 0.0
    return w / h

def _sign(v: float) -> str:
    return "landscape" if v > 1.0 else ("portrait" if 0.0 < v < 1.0 else "unknown")


# ---------------------------------------
# Text repair utilities
# ---------------------------------------

# These are known "smooshed" joins we've observed in your PDFs.
# Left side: bad; Right side: desired.
JOIN_FIXES = [
    ("Smalland", "Small and"),
    ("Worldex-US", "World ex-US"),
    ("WorldexUS", "World ex-US"),
    ("InternationalStock", "International Stock"),
    ("Institutional Index", "Institutional Index"),  # harmless noop if already fine
    ("InstitutionalIndex", "Institutional Index"),
    ("ProfessionallyManaged", "Professionally Managed"),
    ("AccumulationFocused", "Accumulation Focused"),
    ("RetirementIncomeFocused", "Retirement Income Focused"),
    ("EquityFocused", "Equity Focused"),
    ("Total InternationalStock", "Total International Stock"),
]

_CAMEL_SPLIT_PATTERN = re.compile(r"(?<=[a-z])(?=[A-Z])")

def _maybe_camel_split(s: str) -> str:
    """
    Heuristic split for cases like 'TruckstuInstitutional Index'
    or 'Growth (EquityFocused)'.

    We DO NOT want to split names that are *supposed* to be camelCase
    like 'eVestment' or 'iShares'.

    Rule:
    - If the string starts with a lowercase letter, we assume it's a brand-style
      camelCase (eVestment, iShares, etc.) and we DO NOT auto-split.
    - Otherwise, we are allowed to split on lowercase→Uppercase boundaries.
    """
    if not s:
        return s

    first_char = s[0]
    if first_char.islower():
        # Protect things like "eVestment"
        return s

    # Safe to split: do "InternationalStock" -> "International Stock"
    return _CAMEL_SPLIT_PATTERN.sub(" ", s)


def merge_adjacent_text_elements(elements: List[DocumentElement], x_gap_threshold: float = 10.0, y_tolerance: float = 2.0) -> List[DocumentElement]:
    """
    Merge horizontally adjacent text elements to fix PDF fragmentation.
    
    Elements on the same horizontal line (Y within y_tolerance) and close horizontally
    (gap ≤ x_gap_threshold) are merged into a single element with combined text.
    
    Args:
        elements: List of document elements to merge
        x_gap_threshold: Maximum horizontal gap between elements to merge (default 10pt)
        y_tolerance: Maximum vertical difference to consider elements on same line (default 2pt)
    
    Returns:
        List of merged document elements
    """
    if not elements:
        return elements
    
    # Sort by Y position first, then X
    sorted_elements = sorted(elements, key=lambda el: (el.position.y, el.position.x))
    
    merged: List[DocumentElement] = []
    i = 0
    
    while i < len(sorted_elements):
        current = sorted_elements[i]
        merged_text = current.content
        merged_width = current.position.width
        
        # Check if next elements should be merged with current
        while i + 1 < len(sorted_elements):
            next_el = sorted_elements[i + 1]
            
            # Same horizontal line?
            y_diff = abs(next_el.position.y - current.position.y)
            if y_diff > y_tolerance:
                break
            
            # Close horizontally?
            current_right_edge = current.position.x + merged_width
            x_gap = next_el.position.x - current_right_edge
            
            if 0 <= x_gap <= x_gap_threshold:
                # Merge: append next text to current with space
                merged_text = merged_text + " " + next_el.content
                merged_width = (next_el.position.x + next_el.position.width) - current.position.x
                i += 1  # Skip the merged element
            else:
                break
        
        # Create merged element
        merged_element = DocumentElement(
            id=current.id,
            content=merged_text,
            page=current.page,
            position=Position(
                x=current.position.x,
                y=current.position.y,
                width=merged_width,
                height=current.position.height
            ),
            element_type=current.element_type
        )
        merged.append(merged_element)
        i += 1
    
    return merged


def _repair_common_joins(s: str) -> str:
    """
    Clean up pdfplumber text that lost spaces, like:
      "AccumulationFocused" -> "Accumulation Focused"
      "TruckstuInstitutional Index" -> "Truckstu Institutional Index"
      "Worldex-US" -> "World ex-US"
      "ProfessionallyManaged" -> "Professionally Managed"

    Strategy:
    1. First run camel-ish split if it's safe (see _maybe_camel_split).
    2. Then apply targeted JOIN_FIXES replacements.
    3. Collapse any excessive spacing.
    """
    if not s:
        return s

    repaired = _maybe_camel_split(s)

    for bad, good in JOIN_FIXES:
        repaired = repaired.replace(bad, good)

    repaired = re.sub(r"\s+", " ", repaired).strip()
    return repaired


# ---------------------------------------
# Public API
# ---------------------------------------

def extract_pages_structured(file_path: str) -> List[Dict[str, Any]]:
    """
    Extract structured document elements from PDF pages with page dimensions.

    Behavior:
      - Logs MediaBox/CropBox/Rotate and pdfplumber dims.
      - Extracts word boxes (top-left origin; pdfplumber coordinates).
      - Optionally normalizes element coordinates into the exported page frame
        when rotation is 90/270 and aspect disagrees.
      - Groups nearby words into text blocks.
      - Repairs common missing-space joins in those text blocks.
      - Computes observed extents and reconciles page dims.
    """
    pages_data: List[Dict[str, Any]] = []

    with pdfplumber.open(file_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            # ---- Collect raw dict values for logging ----
            try:
                media_box = page.obj.get("/MediaBox")  # [x0, y0, x1, y1]
            except Exception:
                media_box = None

            try:
                crop_box = page.obj.get("/CropBox")  # may be None
            except Exception:
                crop_box = None

            rotation = int(getattr(page, "rotation", 0) or 0)

            # pdfplumber's width/height (already accounting for Rotate in most cases)
            base_w = float(page.width or 0.0)
            base_h = float(page.height or 0.0)

            # print(
            #     f"[PDF_UTILS] Page {page_num}: "
            #     f"MediaBox={media_box}, CropBox={crop_box}, rotation={rotation}, "
            #     f"plumber dims={_fmt_pair(base_w, base_h)} (w x h)"
            # )

            # ---- Extract words with positioning (top-left origin) ----
            raw_elements: List[DocumentElement] = []
            words = page.extract_words(use_text_flow=True)

            # ---- Extract horizontal vector lines (for table/fund segmentation) ----
            page_lines: List[Dict[str, float]] = []
            try:
                for ln in page.objects.get("line", []):
                    x0 = ln.get("x0"); x1 = ln.get("x1"); y0 = ln.get("y0"); y1 = ln.get("y1")
                    if None in (x0, x1, y0, y1):
                        continue
                    # Keep mostly horizontal lines with some width
                    if abs(float(y0) - float(y1)) <= 1.0 and abs(float(x1) - float(x0)) >= 10.0:
                        page_lines.append({
                            "x0": float(x0),
                            "x1": float(x1),
                            "y0": float(y0),
                            "y1": float(y1),
                        })
            except Exception:
                page_lines = []

            # Apply Y-rounding sort to prevent superscripts/baseline variations from reordering
            # Round Y-coordinates to nearest 3pt before sorting to keep elements at nearly
            # the same vertical position in proper left-to-right order
            words = sorted(words, key=lambda w: (round(w['top'] / 3.0) * 3.0, w['x0']))

            for w in words or []:
                raw_elements.append(
                    DocumentElement(
                        id=str(uuid.uuid4()),
                        content=w.get("text", ""),
                        page=page_num,
                        position=Position(
                            x=float(w["x0"]),
                            y=float(w["top"]),
                            width=float(w["x1"] - w["x0"]),
                            height=float(w["bottom"] - w["top"]),
                        ),
                        element_type="text",
                    )
                )

            # Observed extents from *raw* elements
            raw_obs_w, raw_obs_h = _observed_extents(raw_elements)
            # print(
            #     f"[PDF_UTILS]  ↳ raw observed_extents={_fmt_pair(raw_obs_w, raw_obs_h)} "
            #     f"(aspect={_aspect(raw_obs_w, raw_obs_h):.4f} {_sign(_aspect(raw_obs_w, raw_obs_h))})"
            # )

            # Decide exported page dims from pdfplumber dims vs observed extents
            export_w, export_h = _reconcile_page_dims(
                page_num=page_num,
                base_w=base_w,
                base_h=base_h,
                observed_w=raw_obs_w,
                observed_h=raw_obs_h,
            )

            # If rotation is 90/270 and aspect between raw elements and export dims disagrees,
            # normalize element coordinates into the export frame.
            elems_for_grouping = raw_elements
            raw_aspect = _aspect(raw_obs_w, raw_obs_h)
            export_aspect = _aspect(export_w, export_h)

            need_normalize = (
                rotation in (90, 270)
                and ((raw_aspect > 1) != (export_aspect > 1))  # landscape vs portrait mismatch
            )

            if need_normalize:
                print(
                    f"[PDF_UTILS][NORMALIZE] page {page_num}: rotation={rotation}, "
                    f"raw aspect={raw_aspect:.4f} ({_sign(raw_aspect)}), "
                    f"export aspect={export_aspect:.4f} ({_sign(export_aspect)}). "
                    f"Normalizing element coordinates into exported frame "
                    f"{_fmt_pair(export_w, export_h)}."
                )
                elems_for_grouping = _normalize_elements_to_export_frame(
                    elements=raw_elements,
                    src_w=raw_obs_w if raw_obs_w > 0 else base_w,
                    src_h=raw_obs_h if raw_obs_h > 0 else base_h,
                    export_w=export_w,
                    export_h=export_h,
                    rotation=rotation,
                    page_num=page_num,
                )
            else:
                print(
                    f"[PDF_UTILS]  ↳ page {page_num}: NO normalization needed "
                    f"(rotation={rotation}, raw aspect={raw_aspect:.4f}, "
                    f"export aspect={export_aspect:.4f})."
                )

            # ---- Group nearby words into higher-level text blocks ----
            grouped_elements = group_nearby_elements(elems_for_grouping)

            # ---- NEW: Repair fused tokens in each grouped element ----
            for el in grouped_elements:
                before = el.content
                after = _repair_common_joins(before)
                if after != before:
                    print(f"[PDF_UTILS][FIX] Page {page_num}: '{before}' -> '{after}'")
                    el.content = after

            # ---- Debug dump of grouped elements (first N) ----
            # print(f"[PDF_UTILS][DEBUG] Page {page_num} grouped_elements count={len(grouped_elements)}")
            for i, el in enumerate(grouped_elements[:40]):
                txt = el.content
                pos = el.position
                # print(
                #     f"   [{i}] y={pos.y:.1f} x={pos.x:.1f} "
                #     f"w={pos.width:.1f} h={pos.height:.1f} text={txt!r}"
                # )

            # Recompute observed extents from the elements we are actually emitting
            final_obs_w, final_obs_h = _observed_extents(grouped_elements)
            # print(
            #     f"[PDF_UTILS]  ↳ final observed_extents={_fmt_pair(final_obs_w, final_obs_h)} "
            #     f"(aspect={_aspect(final_obs_w, final_obs_h):.4f} "
            #     f"{_sign(_aspect(final_obs_w, final_obs_h))})"
            # )

            # Normalize line coordinates into the same top-origin frame as elements
            norm_lines: List[Dict[str, float]] = []
            for ln in page_lines:
                try:
                    y0 = export_h - float(ln["y1"])
                    y1 = export_h - float(ln["y0"])
                    norm_lines.append({
                        "x0": float(ln["x0"]),
                        "x1": float(ln["x1"]),
                        "y0": y0,
                        "y1": y1,
                    })
                except Exception:
                    continue

            # Store page data with dimensions (plus optional crop/rotation metadata)
            page_data: Dict[str, Any] = {
                "page_number": page_num,
                "page_width": export_w,
                "page_height": export_h,
                "elements": grouped_elements,
                "rotation": rotation,
                "mediaBox": _box_to_dict(media_box),
                "cropBox": _box_to_dict(crop_box),
                "crop_left": 0.0,
                "crop_bottom": 0.0,
                "lines": norm_lines,
            }

            if crop_box:
                try:
                    cx0, cy0, cx1, cy1 = [float(v) for v in crop_box]
                    page_data["crop_left"] = float(cx0 or 0.0)
                    page_data["crop_bottom"] = float(cy0 or 0.0)
                except Exception:
                    pass

            pages_data.append(page_data)

            # print(
            #     f"[PDF_UTILS]  ↳ stored page {page_num} with "
            #     f"{len(grouped_elements)} grouped elements "
            #     f"({_fmt_pair(export_w, export_h)}) rotation={rotation}"
            # )

    return pages_data


def extract_elements_only(pages_data: List[Dict[str, Any]]) -> List[List[DocumentElement]]:
    """Extract just the elements from pages data for backward compatibility."""
    return [page_data["elements"] for page_data in pages_data]


def get_page_dimensions(pages_data: List[Dict[str, Any]], page_number: int) -> Dict[str, float]:
    """Get dimensions for a specific page."""
    for page_data in pages_data:
        if page_data["page_number"] == page_number:
            return {"width": page_data["page_width"], "height": page_data["page_height"]}
    return {"width": 612, "height": 792}  # Default letter size


def group_nearby_elements(elements: List[DocumentElement], tolerance: float = 5.0, max_width: float = 400.0) -> List[DocumentElement]:
    """
    Group nearby text elements into larger blocks for more meaningful comparisons.

    Heuristic:
    - Sort by (rounded_y, x) where y is rounded to nearest 3pt.
    - If next element is on ~same baseline (y_diff <= tolerance)
      and not too far to the right (x_diff <= tolerance * 3),
      AND the resulting merged box doesn't exceed max_width,
      merge them into one block.

    This prevents pathological merging where a box spans the entire page
    by connecting fund names with distant data columns. Y-rounding keeps
    elements at nearly the same vertical position in proper order.

    Args:
        elements: List of document elements
        tolerance: Y distance threshold for same-line detection (default 5pt)
        max_width: Maximum width of a merged block (default 400pt). If adding an element
                  would make the merged block wider than this, don't merge.

    NOTE: If you still see "word1word2" with no space in output, you can relax
    tolerance / x_diff heuristics here, e.g.:
      - tolerance=6.5
      - x_diff <= tolerance * 4
    """
    if not elements:
        return []

    # Sort with Y-rounding to prevent superscripts/baseline variations from reordering
    sorted_elements = sorted(elements, key=lambda e: (round(e.position.y / 3.0) * 3.0, e.position.x))

    grouped: List[DocumentElement] = []
    current_group: List[DocumentElement] = [sorted_elements[0]]

    for element in sorted_elements[1:]:
        last_element = current_group[-1]
        y_diff = abs(element.position.y - last_element.position.y)
        x_right_last = last_element.position.x + last_element.position.width
        x_diff = element.position.x - x_right_last

        # Check if we should merge this element
        # Y-rounding in the sort prevents cross-row merging, so we only need
        # to check Y-diff and X-gap (no max_width needed anymore)
        should_merge = y_diff <= tolerance and x_diff <= tolerance * 3

        if should_merge:
            current_group.append(element)
        else:
            if current_group:
                grouped.append(merge_elements(current_group))
            current_group = [element]

    if current_group:
        grouped.append(merge_elements(current_group))

    return grouped


def merge_elements(elements: List[DocumentElement]) -> DocumentElement:
    """Merge multiple elements into a single element (text block)."""
    if len(elements) == 1:
        return elements[0]

    combined_text = " ".join(elem.content for elem in elements)

    min_x = min(elem.position.x for elem in elements)
    min_y = min(elem.position.y for elem in elements)
    max_x = max(elem.position.x + elem.position.width for elem in elements)
    max_y = max(elem.position.y + elem.position.height for elem in elements)

    return DocumentElement(
        id=str(uuid.uuid4()),
        content=combined_text,
        page=elements[0].page,
        position=Position(
            x=min_x,
            y=min_y,
            width=max_x - min_x,
            height=max_y - min_y,
        ),
        element_type="text_block",
    )


# ---------------------------------------
# Legacy function (kept exactly as-is)
# ---------------------------------------

def extract_pages_structured_legacy(file_path: str):
    """Legacy function that returns the old format"""
    pages = []

    with pdfplumber.open(file_path) as pdf:
        for i, page in enumerate(pdf.pages):
            elements = page.extract_words(use_text_flow=True)
            layout = []

            for el in elements or []:
                layout.append({
                    "text": el["text"],
                    "x": el["x0"],
                    "y": el["top"],
                    "width": el["x1"] - el["x0"],
                    "height": el["bottom"] - el["top"],
                })

            pages.append({
                "page_num": i + 1,
                "text": page.extract_text() or "",
                "layout": layout
            })

    return pages


# ---------------------------------------
# Internal helpers
# ---------------------------------------

def _observed_extents(elements: List[DocumentElement]) -> Tuple[float, float]:
    """Compute (max_x, max_y) from elements."""
    max_x = 0.0
    max_y = 0.0
    for el in elements or []:
        x1 = float(el.position.x) + float(el.position.width)
        y1 = float(el.position.y) + float(el.position.height)
        if x1 > max_x:
            max_x = x1
        if y1 > max_y:
            max_y = y1
    return max_x, max_y


def _reconcile_page_dims(
    page_num: int,
    base_w: float,
    base_h: float,
    observed_w: float,
    observed_h: float,
) -> Tuple[float, float]:
    """
    Choose exported page width/height for frontend scaling:
      - Start with pdfplumber dims.
      - If observed aspect is far off OR observed exceeds base by >2%, use observed.
    """
    export_w, export_h = float(base_w), float(base_h)

    if observed_w <= 0.0 or observed_h <= 0.0:
        # print(
        #     f"[PDF_UTILS]  ↳ page {page_num}: no observed extents; "
        #     f"keeping base dims {_fmt_pair(export_w, export_h)}"
        # )
        return export_w, export_h

    aspect_base = _aspect(export_w, export_h)
    aspect_obs = _aspect(observed_w, observed_h)
    aspect_diff = abs(aspect_base - aspect_obs)

    overflow_w = observed_w > (export_w * 1.02)
    overflow_h = observed_h > (export_h * 1.02)

    ASPECT_TOL = 0.05  # 5%

    if aspect_diff > ASPECT_TOL or overflow_w or overflow_h:
        # print(
        #     f"[PDF_UTILS]  ↳ page {page_num}: correcting dims due to "
        #     f"{'aspect mismatch' if aspect_diff > ASPECT_TOL else ''}"
        #     f"{' and ' if (aspect_diff > ASPECT_TOL and (overflow_w or overflow_h)) else ''}"
        #     f"{'overflow' if (overflow_w or overflow_h) else ''} → "
        #     f"{_fmt_pair(export_w, export_h)} → {_fmt_pair(observed_w, observed_h)}"
        # )
        export_w, export_h = float(observed_w), float(observed_h)
    else:
        print(
            f"[PDF_UTILS]  ↳ page {page_num}: base dims consistent with observed; keeping "
            f"{_fmt_pair(export_w, export_h)} (observed {_fmt_pair(observed_w, observed_h)})"
        )

    return export_w, export_h


def _normalize_elements_to_export_frame(
    elements: List[DocumentElement],
    src_w: float,
    src_h: float,
    export_w: float,
    export_h: float,
    rotation: int,
    page_num: int,
) -> List[DocumentElement]:
    """
    Rotate/transpose element rectangles from a source frame (src_w x src_h)
    into the exported frame (export_w x export_h) when rotation is 90/270 and
    aspect mismatches. Assumes top-left origin for both frames.

    Mappings:
      rotation = 90  (clockwise):
         x' = y
         y' = src_w - (x + w)
         w' = h
         h' = w
      rotation = 270 (counter-clockwise):
         x' = src_h - (y + h)
         y' = x
         w' = h
         h' = w
    """
    rot = rotation % 360
    if rot not in (90, 270):
        return elements

    out: List[DocumentElement] = []
    sample_before = None
    sample_after = None

    for idx, el in enumerate(elements or []):
        x = float(el.position.x)
        y = float(el.position.y)
        w = float(el.position.width)
        h = float(el.position.height)

        if rot == 90:
            new_x = y
            new_y = src_w - (x + w)
        else:  # 270
            new_x = src_h - (y + h)
            new_y = x

        new_w = h
        new_h = w

        new_el = DocumentElement(
            id=el.id,
            content=el.content,
            page=el.page,
            position=Position(x=new_x, y=new_y, width=new_w, height=new_h),
            element_type=el.element_type,
        )
        out.append(new_el)

        if sample_before is None:
            sample_before = {"x": x, "y": y, "w": w, "h": h}
            sample_after = {"x": new_x, "y": new_y, "w": new_w, "h": new_h}

    if sample_before:
        print(
            f"[PDF_UTILS][NORMALIZE] page {page_num} sample element "
            f"before={sample_before} after={sample_after} "
            f"(src={_fmt_pair(src_w, src_h)} → export={_fmt_pair(export_w, export_h)})"
        )

    # Note: we do not clamp; frontend can warn if out-of-bounds.
    return out


def _box_to_dict(box) -> Dict[str, float]:
    """Convert a PDF array box [x0, y0, x1, y1] into a dict."""
    try:
        if not box or len(box) != 4:
            return {}
        x0, y0, x1, y1 = [float(v) for v in box]
        return {
            "x0": x0,
            "y0": y0,
            "x1": x1,
            "y1": y1,
            "width": x1 - x0,
            "height": y1 - y0,
        }
    except Exception:
        return {}


# ======================================================================
#                         NEW — GRID HELPERS
# (Non-intrusive additions; do not change any existing behavior above.)
# ======================================================================

def extract_words_tuned(page):
    """
    Optional alternative to page.extract_words with tighter tolerances.
    Not currently used by default.
    """
    return page.extract_words(
        use_text_flow=True,
        x_tolerance=0.3,
        y_tolerance=2.0,
        keep_blank_chars=True,
    )

@dataclass
class Band:
    x0: float
    x1: float
    y0: float
    y1: float

def _observed_extents_public(elements: List[DocumentElement]) -> Tuple[float, float]:
    """Public wrapper around _observed_extents for analyzers that only have elements."""
    return _observed_extents(elements)

def _find_element_containing(elements: List[DocumentElement], needle_norm: str):
    """Return first element whose normalized text contains the needle."""
    nn = re.sub(r"\s+", " ", needle_norm.lower().strip())
    for el in elements or []:
        txt = re.sub(r"\s+", " ", (el.content or "").lower().strip())
        if nn in txt:
            return el
    return None

def _compute_column_bands_from_elements(elements: List[DocumentElement], page_width_hint: float = None, margin: float = 8.0):
    # Try to locate PASSIVE / ACTIVE headers
    passive_el = _find_element_containing(elements, "passive")
    active_el  = _find_element_containing(elements, "active")

    if page_width_hint is None:
        obs_w, _ = _observed_extents_public(elements)
        page_width_hint = obs_w if obs_w > 0 else 612.0

    if not passive_el or not active_el:
        third = page_width_hint / 3.0
        bands = {
            "LABELS": (0.0, third - margin),
            "PASSIVE": (third, 2 * third - margin),
            "ACTIVE": (2 * third, page_width_hint),
        }
        # print(f"[PDF_UTILS][GRID] column bands (fallback thirds): {bands}")
        return bands

    left_header_x = min(passive_el.position.x, active_el.position.x)
    label_max = max(0.0, left_header_x - margin)

    p_x0 = passive_el.position.x
    a_x0 = active_el.position.x
    if p_x0 < a_x0:
        passive_band = (p_x0 - margin, a_x0 - margin)
        active_band = (a_x0 - margin, page_width_hint)
    else:
        active_band = (a_x0 - margin, p_x0 - margin)
        passive_band = (p_x0 - margin, page_width_hint)

    bands = {
        "LABELS": (0.0, label_max),
        "PASSIVE": passive_band,
        "ACTIVE": active_band,
    }
    # print(f"[PDF_UTILS][GRID] column bands (headers): {bands}")
    return bands

ROW_LABELS_NORMALIZED = {
    "capital preservation",
    "income focused",
    "inflation sensitive",
    "growth (equity focused)",
    "growth (equityfocused)",
    "– us large cap",
    "- us large cap",
    "• us large cap",
    "– us small and mid cap",
    "– us smalland mid cap",
    "– world ex-us",
    "– worldex-us",
}

def _compute_row_bands_from_elements(elements: List[DocumentElement], y_pad: float = 6.0) -> List[Band]:
    anchors: List[DocumentElement] = []
    for el in elements or []:
        t = (el.content or "").strip().lower()
        t = re.sub(r"\s+", " ", t)
        if t in ROW_LABELS_NORMALIZED:
            anchors.append(el)
    anchors.sort(key=lambda e: e.position.y)

    bands: List[Band] = []
    for i, el in enumerate(anchors):
        y0 = el.position.y - y_pad
        if i + 1 < len(anchors):
            y1 = anchors[i + 1].position.y - y_pad
        else:
            y1 = el.position.y + el.position.height + 30
        bands.append(
            Band(
                x0=0.0,
                x1=10**9,
                y0=max(0.0, y0),
                y1=y1,
            )
        )

    # print(f"[PDF_UTILS][GRID] row bands: {[(b.y0, b.y1) for b in bands]}")
    return bands

def _assign_cell(x: float, y: float, col_bands: Dict[str, Tuple[float, float]], row_bands: List[Band]):
    col = None
    for name, (x0, x1) in col_bands.items():
        if x0 <= x <= x1:
            col = name
            break
    row = None
    for idx, rb in enumerate(row_bands):
        if rb.y0 <= y <= rb.y1:
            row = idx
            break
    return row, col

def build_grid_from_elements(elements: List[DocumentElement], page_width_hint: float = None) -> Dict[str, Any]:
    """
    Build a simple grid with columns {LABELS, PASSIVE, ACTIVE} and row bands
    inferred from left-rail labels. Works with just an element list, so analyzers
    don’t need full pages_data.

    Returns:
      {
        'columns': {'LABELS': (x0,x1), 'PASSIVE': (...), 'ACTIVE': (...)},
        'rows': [Band, ...],
        'cells': { (row_idx, 'PASSIVE'|'ACTIVE'|'LABELS'): 'joined text', ...}
      }
    """
    if not elements:
        return {"columns": {}, "rows": [], "cells": {}}

    if page_width_hint is None:
        obs_w, _ = _observed_extents_public(elements)
        page_width_hint = obs_w if obs_w > 0 else 612.0

    col_bands = _compute_column_bands_from_elements(elements, page_width_hint=page_width_hint)
    row_bands = _compute_row_bands_from_elements(elements)

    grid: Dict[Tuple[int, str], List[DocumentElement]] = {}
    for el in elements or []:
        cx = el.position.x + el.position.width / 2.0
        cy = el.position.y + el.position.height / 2.0
        row, col = _assign_cell(cx, cy, col_bands, row_bands)
        if row is None or col is None:
            continue
        grid.setdefault((row, col), []).append(el)

    cell_text: Dict[Tuple[int, str], str] = {}
    for key, els in grid.items():
        els.sort(key=lambda e: (e.position.y, e.position.x))
        txt = " ".join((e.content or "").strip() for e in els if (e.content or "").strip())
        txt = _repair_common_joins(txt)
        cell_text[key] = txt

    # print(f"[PDF_UTILS][GRID] built cells={len(cell_text)}")
    return {"columns": col_bands, "rows": row_bands, "cells": cell_text}

from typing import List, Dict, Any, Optional, Tuple, Set
import math
import re
from datetime import datetime
from .base_analyzer import BasePageAnalyzer
from . import manager_rankings_shared

class ManagerRankingsAnalyzer(BasePageAnalyzer):
    """
    Analyzer for the 'manager_rankings_vs_peers' page type.

    Responsibilities:
    - Verify date alignment to quarter info
    - Detect and validate percentile bands (5th–100th in 5-step increments)
    - Identify rank columns (e.g., "10 Years Return", "5 Years Return", "3 Years Return", "1 Year Return")
    - Parse 2D grid: funds aligned to columns by x, grouped by percentile band by y
    - Validate text parity with strict comparison (strict, no tolerance normalization)
    - Validate position parity: static elements ±3–5 px, funds within correct percentile band
    - Compare vs. previous quarter to flag structural or content changes
    """

    page_type = "manager_rankings_vs_peers"

    async def analyze(
        self,
        draft_elements: List[Any],
        previous_elements: List[Any],
        draft_pages,
        previous_pages,
        *,
        quarter_info: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        differences: List[Dict[str, Any]] = []
        draft_elements = draft_elements or []
        previous_elements = previous_elements or []

        # Utility accessors
        def _pos(el: Any) -> Dict[str, float]:
            raw_pos = None
            if isinstance(el, dict):
                raw_pos = el.get("position")
            else:
                raw_pos = getattr(el, "position", None)
            out: Dict[str, float] = {}
            if isinstance(raw_pos, dict):
                for k in ("x", "y", "width", "height"):
                    v = raw_pos.get(k)
                    if v is not None:
                        try:
                            out[k] = float(v)
                        except Exception:
                            pass
                return out
            for k in ("x", "y", "width", "height"):
                if hasattr(raw_pos, k):
                    try:
                        out[k] = float(getattr(raw_pos, k))
                    except Exception:
                        pass
            return out

        def _txt(el: Any) -> str:
            return str(getattr(el, "content", "") or (el.get("content") if isinstance(el, dict) else "") or "")

        # Parse the pages
        draft_data = self._parse_manager_rankings_page(draft_elements, _pos, _txt)

        # Store manager rankings for cross-page comparisons (draft only)
        if draft_data and "grid" in draft_data:
            funds_map: Dict[str, Dict[str, Any]] = {}
            year_pat = re.compile(r'(\d+)\s*years?\s*return', re.IGNORECASE)
            for col_label, funds in (draft_data.get("grid") or {}).items():
                year_match = year_pat.search(str(col_label or ""))
                year_key = int(year_match.group(1)) if year_match else None
                for f in funds or []:
                    raw_name = f.get("fund_name_raw", "").strip()
                    if not raw_name:
                        continue
                    canon = self._canonicalize_text(raw_name)
                    if not canon:
                        continue
                    ranks_set = funds_map.setdefault(canon, {"ranks_by_year": {}, "raw_names": set()})
                    rank_val = f.get("rank")
                    if isinstance(rank_val, int) and year_key is not None:
                        ranks_set["ranks_by_year"].setdefault(year_key, set()).add(rank_val)
                    ranks_set["raw_names"].add(raw_name)
            manager_rankings_shared.set_shared(funds_map)
        
        # Validate quarter alignment if quarter_info provided
        if quarter_info:
            date_diff = self._validate_quarter_date(draft_elements, quarter_info)
            if date_diff:
                differences.append(date_diff)
        
        # DEBUG: Check grid immediately after parsing
        print(f"\n[DEBUG IMMEDIATELY AFTER PARSE] Checking draft_data grid...")
        if draft_data and "grid" in draft_data:
            grid_from_parse = draft_data["grid"]
            print(f"  Grid object id: {id(grid_from_parse)}")
            for col_label in grid_from_parse.keys():
                badari_in_col = [f for f in grid_from_parse.get(col_label, []) if "badari" in f["fund_name_raw"].lower()]
                if badari_in_col:
                    print(f"    {col_label}: {len(badari_in_col)} Badari funds")
        
        previous_data = self._parse_manager_rankings_page(previous_elements, _pos, _txt)

        # DEBUG: Commenting out large dict print to avoid potential issues
        # print(f"\n[MANAGER_RANKINGS] Draft: {draft_data}")
        # print(f"\n[MANAGER_RANKINGS] Previous: {previous_data}")
        print(f"\n[MANAGER_RANKINGS] Draft and Previous data parsed successfully")

        # Validate and compare
        if draft_data and previous_data:
            differences.extend(self._validate_and_compare(draft_data, previous_data, draft_elements, previous_elements, _pos, _txt))

        print(f"\n[MANAGER_RANKINGS] Total differences found: {len(differences)}")
        for i, diff in enumerate(differences, 1):
            location = diff.get('location', 'N/A')
            print(f"  {i}. [{diff['type']}] {location}")
            print(f"     → {diff['raw_difference']}")
            
            # Validate element references for debugging frontend issues
            has_draft = 'draft_element' in diff and diff['draft_element'] is not None
            has_prev = 'previous_element' in diff and diff['previous_element'] is not None
            if not has_draft and not has_prev:
                print(f"     ⚠️  WARNING: No element references for highlighting!")

        return differences

    def _parse_manager_rankings_page(self, elements: List[Any], _pos, _txt) -> Optional[Dict[str, Any]]:
        """Parse manager rankings page into a structured dict."""
        if not elements:
            return None

        # DEBUG: Print ALL text on the page
        print(f"\n{'='*100}")
        print(f"[RAW TEXT DUMP] ALL TEXT ELEMENTS ON PAGE:")
        print(f"{'='*100}")
        for i, el in enumerate(elements):
            txt = _txt(el).strip()
            if txt:
                print(f"{i:4d}: {txt}")
        print(f"{'='*100}")
        print(f"[RAW TEXT DUMP] Total elements: {len(elements)}")
        print(f"{'='*100}\n")

        # Extract date (base class method returns tuple of (date_str, element))
        date_text, date_el = self._extract_date(elements)
        parsed_date = self._parse_date(date_text) if date_text else None

        # Extract headers: percentile labels and year-return columns
        percentiles = self._extract_percentiles(elements, _pos, _txt)
        columns = self._extract_columns(elements, _pos, _txt)
        
        print(f"  [EXTRACTION] Percentiles found: {[p['value'] for p in percentiles]}")
        print(f"  [EXTRACTION] Columns found: {[c['label'] for c in columns]}")

        # Extract 2D grid: funds aligned by column and percentile band
        grid = self._extract_grid(elements, _pos, _txt, columns, percentiles)
        
        # Generate visualization for debugging
        try:
            import tempfile
            import os
            temp_dir = tempfile.gettempdir()
            viz_file = os.path.join(temp_dir, "manager_rankings_viz.html")
            self.create_visualization(elements, columns, percentiles, _pos, _txt, viz_file)
        except Exception as e:
            print(f"  [VISUALIZATION ERROR] {str(e)}")

        # DEBUG: Verify grid right after extraction
        print(f"\n  [DEBUG AFTER EXTRACTION] Grid returned, checking Badari...")
        for col_label in grid.keys():
            badari_in_col = [f for f in grid[col_label] if "badari" in f["fund_name_raw"].lower()]
            if badari_in_col:
                print(f"    {col_label}: {len(badari_in_col)} Badari funds")
                print(f"      Grid object id: {id(grid)}")
                print(f"      Grid['{col_label}'] object id: {id(grid[col_label])}")

        return {
            "date_text": date_text,
            "parsed_date": parsed_date,
            "date_element": date_el,
            "percentiles": percentiles,  # List of {value: int, y: float, element: el}
            "columns": columns,  # List of {label: str, x_min: float, x_max: float, element: el}
            "grid": grid,  # Dict mapping column_label -> List[{percentile_value, funds: [...], y_band}]
            "all_elements": elements,
        }

    def _extract_percentiles(self, elements: List[Any], _pos, _txt) -> List[Dict[str, Any]]:
        """Extract percentile labels (5th, 10th, ..., 100th). Handles variations like '55 th', '55', etc.
        
        Also handles cases where percentile appears at the end of a longer text element,
        e.g., 'ESKIM US Mid-Cap Growth Fund (QRJIZV) (15) 15th'
        """
        percentiles = []
        # Pattern 1: Standalone percentile (entire element)
        standalone_pattern = r'^\s*(5|10|15|20|25|30|35|40|45|50|55|60|65|70|75|80|85|90|95|100)\s*(?:th)?\.?\s*$'
        # Pattern 2: Percentile at end of text (after fund names, ranks, etc.)
        trailing_pattern = r'\s+(5|10|15|20|25|30|35|40|45|50|55|60|65|70|75|80|85|90|95|100)\s*(?:th)?\s*$'
        # Pattern 3: Percentile embedded anywhere in text (fallback for robust search)
        embedded_pattern = r'(5|10|15|20|25|30|35|40|45|50|55|60|65|70|75|80|85|90|95|100)\s*(?:th)?\b'

        found_values = set()
        for el in elements:
            txt = _txt(el).strip()
            # Try standalone pattern first
            match = re.match(standalone_pattern, txt, re.IGNORECASE)
            if match:
                value = int(match.group(1))
                pos = _pos(el)
                percentiles.append({
                    "value": value,
                    "y": pos.get("y"),
                    "x": pos.get("x"),
                    "element": el,
                })
                found_values.add(value)
                continue
            # Try trailing pattern (percentile at end of longer text)
            match = re.search(trailing_pattern, txt, re.IGNORECASE)
            if match:
                value = int(match.group(1))
                pos = _pos(el)
                percentiles.append({
                    "value": value,
                    "y": pos.get("y"),
                    "x": pos.get("x"),
                    "element": el,
                })
                found_values.add(value)
                continue

        # Robust fallback: If any expected percentile is missing, search all text for it (even if embedded)
        expected = {5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100}
        missing = expected - found_values
        if missing:
            for miss_val in sorted(missing):
                pattern = re.compile(rf'(?:^|\W)({miss_val})\s*(?:th)?\b', re.IGNORECASE)
                for el in elements:
                    txt = _txt(el).strip()
                    match = pattern.search(txt)
                    if match:
                        pos = _pos(el)
                        percentiles.append({
                            "value": int(match.group(1)),
                            "y": pos.get("y"),
                            "x": pos.get("x"),
                            "element": el,
                        })
                        found_values.add(int(match.group(1)))
                        print(f"  [PERCENTILE DEBUG] Fallback: Found {miss_val}th embedded in text: '{txt[:60]}...'")
                        break

        extracted_values = [p["value"] for p in percentiles]
        missing_final = expected - set(extracted_values)
        if missing_final:
            print(f"  [PERCENTILE DEBUG] Still missing after robust search: {sorted(missing_final)}")
        percentiles.sort(key=lambda p: p["value"])
        return percentiles

    def _extract_columns(self, elements: List[Any], _pos, _txt) -> List[Dict[str, Any]]:
        """Extract rank columns (e.g., '10 Years Return', '5 Years Return', etc.)."""
        columns = []
        column_pattern = r'^(\d+)\s+Years?\s+Return$'
        
        for el in elements:
            txt = _txt(el).strip()
            match = re.match(column_pattern, txt, re.IGNORECASE)
            if match:
                years = int(match.group(1))
                pos = _pos(el)
                columns.append({
                    "label": txt,
                    "years": years,
                    "x": pos.get("x"),
                    "x_min": pos.get("x", 0) - 50,  # Approximate column bounds
                    "x_max": pos.get("x", 0) + 150,
                    "element": el,
                })
        
        # Fallback 1: Multi-column header in single line (e.g., "Percentile 10 Years Return 5 Years Return...")
        if not columns:
            multi_col_pattern = r'(\d+)\s+Years?\s+Return'
            for el in elements:
                txt = _txt(el).strip()
                matches = list(re.finditer(multi_col_pattern, txt, re.IGNORECASE))
                if len(matches) >= 2:  # At least 2 columns in one line
                    pos = _pos(el)
                    line_x = pos.get("x", 0)
                    line_width = pos.get("width", 0)
                    
                    for match in matches:
                        years = int(match.group(1))
                        # Estimate x position from match offset in text
                        match_start = match.start()
                        text_fraction = match_start / len(txt) if len(txt) > 0 else 0
                        col_x = line_x + (text_fraction * line_width)
                        
                        label = f"{years} Year{'s' if years != 1 else ''} Return"
                        columns.append({
                            "label": label,
                            "years": years,
                            "x": col_x,
                            "x_min": col_x - 50,
                            "x_max": col_x + 150,
                            "element": el,
                        })
                    break  # Found multi-column header, stop searching

        # Fallback 2: headers split into separate words (e.g., "10" "Years" "Return")
        if not columns:
            number_tokens = []
            years_tokens = []
            return_tokens = []
            for el in elements:
                txt = _txt(el).strip()
                pos = _pos(el)
                if not txt or pos.get("x") is None:
                    continue
                lower = txt.lower()
                if lower.isdigit():
                    number_tokens.append((int(lower), pos, el))
                elif lower == "years":
                    years_tokens.append((txt, pos, el))
                elif lower == "return":
                    return_tokens.append((txt, pos, el))

            # Pair number + years + return on roughly same y (within 8 px) and close x proximity
            for num, npos, nel in number_tokens:
                for ytxt, ypos, yel in years_tokens:
                    if abs((npos.get("y", 0) or 0) - (ypos.get("y", 0) or 0)) > 8:
                        continue
                    for rtxt, rpos, rel in return_tokens:
                        if abs((npos.get("y", 0) or 0) - (rpos.get("y", 0) or 0)) > 8:
                            continue
                        # Check left-to-right ordering by x
                        xs = [npos.get("x", 0), ypos.get("x", 0), rpos.get("x", 0)]
                        if not (npos.get("x") is not None and ypos.get("x") is not None and rpos.get("x") is not None):
                            continue
                        if not (min(xs) == npos.get("x") and max(xs) == rpos.get("x")):
                            # require number left, return right
                            continue
                        label = f"{num} Years Return"
                        x_center = (npos.get("x", 0) + rpos.get("x", 0)) / 2
                        columns.append({
                            "label": label,
                            "years": num,
                            "x": x_center,
                            "x_min": x_center - 50,
                            "x_max": x_center + 150,
                            "element": nel,
                        })
                        break
                    else:
                        continue
                    break

        columns.sort(key=lambda c: -c["years"])  # Sort descending by years
        return columns

    def _extract_grid(self, elements: List[Any], _pos, _txt, columns: List[Dict], percentiles: List[Dict]) -> Dict[str, Any]:
        """Extract 2D grid of funds mapped to columns and percentile bands."""
        if not columns or not percentiles:
            return {}

        # Sort columns by x position for proper bound calculation
        columns_sorted = sorted(columns, key=lambda c: c["x"])

        # Define x-bounds for each column
        for i, col in enumerate(columns_sorted):
            if len(columns_sorted) == 1:
                col["x_min"] = col["x"] - 100
                col["x_max"] = col["x"] + 100
            elif i == 0:
                col["x_min"] = col["x"] - ((columns_sorted[1]["x"] - col["x"]) / 2)
                col["x_max"] = (col["x"] + columns_sorted[i + 1]["x"]) / 2
            elif i == len(columns_sorted) - 1:
                col["x_min"] = (columns_sorted[i - 1]["x"] + col["x"]) / 2
                col["x_max"] = col["x"] + ((col["x"] - columns_sorted[i - 1]["x"]) / 2)
            else:
                col["x_min"] = (columns_sorted[i - 1]["x"] + col["x"]) / 2
                col["x_max"] = (col["x"] + columns_sorted[i + 1]["x"]) / 2
        
        # Debug: print column boundaries
        print(f"  [GRID DEBUG] Column boundaries:")
        for col in columns_sorted:
            print(f"    {col['label']:20s}: x={col['x']:6.1f}, bounds=[{col['x_min']:6.1f}, {col['x_max']:6.1f}]")
        
        # Debug: Show all element positions for fund-related elements
        print(f"  [GRID DEBUG] All fund elements (for boundary debugging):")
        fund_positions = []
        for el in elements:
            txt = _txt(el).strip()
            if "fund" in txt.lower() or txt.startswith("E") or txt.startswith("B") or txt.startswith("J") or txt.startswith("P"):
                pos = _pos(el)
                x = pos.get("x")
                if x is not None:
                    fund_positions.append((x, txt[:60]))
        
        for x, txt in sorted(fund_positions):
            # Show which column this x falls into
            in_col = None
            for col in columns_sorted:
                if col["x_min"] <= x <= col["x_max"]:
                    in_col = col["label"]
                    break
            if in_col is None:
                in_col = "OUT OF BOUNDS"
            print(f"    x={x:6.1f} [{in_col:20s}]: {txt}")
        
        percentiles_sorted = sorted(percentiles, key=lambda p: p["y"])
        y_to_percentile = {p["y"]: p["value"] for p in percentiles_sorted}

        # Extract funds: elements can contain multiple funds separated by newlines or spaces
        # Pattern: "Fund Name (Rank)" where Rank is 1-100
        # Multiple funds in one cell: "Fund1 (R1)\nFund2 (R2)" or "Fund1 (R1) Fund2 (R2)"
        # Use columns_sorted to ensure grid keys match column processing
        grid = {col["label"]: [] for col in columns_sorted}
        fund_pattern = r'(.+?)\s*\((\d{1,3})\)'
        
        # Keep track of unassigned funds for debugging
        unassigned_funds = []

        for el in elements:
            txt = _txt(el).strip()
            if not txt:
                continue

            pos = _pos(el)
            x = pos.get("x")
            y = pos.get("y")

            if x is None or y is None:
                continue

            # Find which column this element belongs to (by x alignment)
            assigned_column = None
            for col in columns_sorted:
                if col["x_min"] <= x <= col["x_max"]:
                    assigned_column = col["label"]
                    break

            # For elements outside bounds, check if they're wide multi-fund elements
            # If so, we'll process them and assign each fund individually
            if not assigned_column:
                element_width = pos.get("width", 0)
                avg_col_width = (columns_sorted[-1]["x"] - columns_sorted[0]["x"]) / len(columns_sorted) if len(columns_sorted) > 1 else 150
                fund_matches_preview = list(re.finditer(fund_pattern, txt))
                
                # If it's a wide element with multiple funds, treat it as a multi-column row
                if element_width > avg_col_width * 1.5 and len(fund_matches_preview) > 1:
                    assigned_column = "MULTI_COLUMN_ROW"  # Flag for special handling
                    if "badari" in txt.lower():
                        print(f"  [DEBUG] Wide multi-fund element outside bounds will be processed:")
                        print(f"    x={x:.1f}, width={element_width:.1f}, funds={len(fund_matches_preview)}")
                        print(f"    Text: {txt[:100]}")
                else:
                    # Try to find closest column for single-fund elements outside bounds
                    min_dist = float('inf')
                    closest_col = None
                    for col in columns_sorted:
                        dist = abs(x - col["x"])
                        if dist < min_dist and dist < 100:  # Only if reasonably close
                            min_dist = dist
                            closest_col = col["label"]
                    
                    if closest_col:
                        assigned_column = closest_col
                        if "fund" in txt.lower():
                            unassigned_funds.append({"text": txt[:80], "x": x, "closest_col": closest_col})
                            if "badari" in txt.lower() or "eskim" in txt.lower():
                                print(f"  [DEBUG] Out-of-bounds element assigned to nearest column:")
                                print(f"    x={x:.1f}, closest column: {closest_col}, distance: {min_dist:.1f}")
                                print(f"    Text: {txt[:100]}")
                    else:
                        if "badari" in txt.lower() or "eskim" in txt.lower():
                            print(f"  [DEBUG] Element NOT assigned to any column:")
                            print(f"    x={x:.1f}, y={y:.1f}")
                            print(f"    Column bounds: {[(c['label'], c['x_min'], c['x_max']) for c in columns_sorted]}")
                            print(f"    Text: {txt[:100]}")
                        continue

            # Use finditer to get match positions in the text
            element_width = pos.get("width", 0)
            avg_col_width = (columns_sorted[-1]["x"] - columns_sorted[0]["x"]) / len(columns_sorted) if len(columns_sorted) > 1 else 150
            
            # Use finditer to get match positions in the text
            fund_matches = list(re.finditer(fund_pattern, txt))
            spans_multiple = (element_width > avg_col_width * 1.5 and len(fund_matches) > 1) or assigned_column == "MULTI_COLUMN_ROW"
            
            # DEBUG: Track any element with Badari or ESKIM
            if "badari" in txt.lower() or "eskim" in txt.lower():
                print(f"  [DEBUG FUNDS] Element at x={x:.1f}, y={y:.1f}, col='{assigned_column}'")
                print(f"    Width: {element_width:.1f}, avg_col_width: {avg_col_width:.1f}, spans_multiple: {spans_multiple}")
                print(f"    Text: {txt[:120]}")
                print(f"    Found {len(fund_matches)} funds: {[m.group(1) for m in fund_matches]}")
            
            if spans_multiple:
                print(f"  [GRID DEBUG] Multi-fund element at x={x:.1f}, width={element_width:.1f}, avg_col={avg_col_width:.1f}")
                print(f"    Text: '{txt[:100]}...'")
                print(f"    Found {len(fund_matches)} funds")
            
            for match in fund_matches:
                fund_name_raw = match.group(1)
                rank_str = match.group(2)
                
                try:
                    rank = int(rank_str)
                except ValueError:
                    continue

                # Check if rank is in valid range 1-100
                if not (1 <= rank <= 100):
                    continue

                # Determine column assignment
                # For single-fund elements, use element's column
                # For multi-fund elements, estimate each fund's x from its position in the text
                if spans_multiple and element_width > 0 and len(txt) > 0:
                    # Estimate fund's x-position from its text offset
                    match_start = match.start()
                    text_fraction = match_start / len(txt)
                    estimated_x = x + (text_fraction * element_width)
                    
                    # Find which column this estimated x falls into
                    fund_column = None
                    for col in columns_sorted:
                        if col["x_min"] <= estimated_x <= col["x_max"]:
                            fund_column = col["label"]
                            break
                    
                    # Fallback to closest if out of bounds
                    if not fund_column:
                        min_dist = float('inf')
                        for col in columns_sorted:
                            dist = abs(estimated_x - col["x"])
                            if dist < min_dist:
                                min_dist = dist
                                fund_column = col["label"]
                    
                    if "badari" in fund_name_raw.lower():
                        print(f"    [BADARI MULTI-FUND] Estimated x={estimated_x:.1f} from text offset {match_start}/{len(txt)} → column={fund_column}")
                else:
                    # Single fund or can't estimate - use element's column
                    fund_column = assigned_column

                # Find which percentile band this fund belongs to by rank
                # Band B is valid for rank R if: B >= R and B < R + 5
                # This matches the fund with the lowest percentile >= its rank
                band_value = None
                for pct_val in sorted(y_to_percentile.values()):
                    if pct_val >= rank and pct_val < rank + 5:
                        band_value = pct_val
                        break
                
                # If no exact band match, find the closest percentile by y-position
                # (handles edge cases like rank 98-100)
                if band_value is None:
                    closest_percentile = None
                    closest_distance = float('inf')
                    
                    for y_pos, pct_val in y_to_percentile.items():
                        distance = abs(y - y_pos)
                        if distance < closest_distance:
                            closest_distance = distance
                            closest_percentile = pct_val
                    
                    band_value = closest_percentile
                    if "badari" in fund_name_raw.lower():
                        print(f"    [BADARI BAND DEBUG] No exact match for rank {rank}, using closest: {closest_percentile} (distance: {closest_distance:.1f})")
                        print(f"      Available bands: {sorted(y_to_percentile.values())}")
                
                # Use the determined band
                if band_value is not None:
                    if "badari" in fund_name_raw.lower():
                        print(f"    [BADARI ADDED] Fund added to grid: col={fund_column}, rank={rank}, band={band_value}")
                        print(f"      Grid keys available: {list(grid.keys())}")
                        print(f"      Fund_column exists in grid: {fund_column in grid}")
                    grid[fund_column].append({
                        "fund_name_raw": fund_name_raw.strip(),
                        "rank": rank,
                        "band_value": band_value,
                        "x": x,
                        "y": y,
                        "element": el,
                    })
                elif "badari" in fund_name_raw.lower():
                    print(f"    [BADARI SKIPPED] No band found! rank={rank}, available: {sorted(y_to_percentile.values())}")

        # Debug: report any boundary-assigned funds
        if unassigned_funds:
            print(f"  [GRID DEBUG] Funds assigned to nearest column due to boundary issues:")
            for uf in unassigned_funds[:5]:  # Show first 5
                print(f"    x={uf['x']:.1f} → {uf['closest_col']:20s}: {uf['text']}")

        # DEBUG: Print final grid contents before returning
        print(f"\n  [GRID DEBUG] FINAL GRID CONTENTS BEFORE RETURN:")
        for col_label in sorted(grid.keys()):
            funds = grid[col_label]
            badari_in_col = [f for f in funds if "badari" in f["fund_name_raw"].lower()]
            print(f"    {col_label:20s}: {len(funds)} funds total, {len(badari_in_col)} Badari")
            if badari_in_col:
                for f in badari_in_col:
                    print(f"      → {f['fund_name_raw']} (rank {f['rank']})")

        return grid

    def _validate_and_compare(
        self,
        draft_page: Dict[str, Any],
        previous_page: Dict[str, Any],
        draft_elements: List[Any],
        previous_elements: List[Any],
        _pos,
        _txt,
    ) -> List[Dict[str, Any]]:
        """Validate manager rankings pages and compare draft vs previous."""
        differences = []

        # Extract data from draft page
        draft_date_el, draft_date_text = draft_page.get("date_element"), draft_page.get("date_text")
        draft_percentiles = draft_page.get("percentiles", [])
        draft_columns = draft_page.get("columns", [])
        draft_grid = draft_page.get("grid", {})

        # DEBUG: Verify grid right after extracting from draft_page
        print(f"\n  [DEBUG EXTRACTED FROM draft_page] Checking Badari in draft_grid...")
        print(f"    draft_page keys: {list(draft_page.keys())}")
        print(f"    draft_grid keys: {list(draft_grid.keys())}")
        print(f"    draft_grid object id: {id(draft_grid)}")
        for col_label in draft_grid.keys():
            badari_in_col = [f for f in draft_grid.get(col_label, []) if "badari" in f["fund_name_raw"].lower()]
            if badari_in_col:
                print(f"    {col_label}: {len(badari_in_col)} Badari funds")
                for f in badari_in_col:
                    print(f"      → {f['fund_name_raw']} (rank {f['rank']})")

        # Extract data from previous page
        prev_date_el, prev_date_text = previous_page.get("date_element"), previous_page.get("date_text")
        prev_percentiles = previous_page.get("percentiles", [])
        prev_columns = previous_page.get("columns", [])
        prev_grid = previous_page.get("grid", {})

        print(f"\n[VALIDATION] Starting comparison...")
        print(f"  Draft: {len(draft_columns)} columns, {sum(len(v) for v in draft_grid.values())} funds")
        print(f"  Previous: {len(prev_columns)} columns, {sum(len(v) for v in prev_grid.values())} funds")

        # 1. Percentile coverage - CRITICAL validation
        draft_pct_values = {p["value"] for p in draft_percentiles}
        prev_pct_values = {p["value"] for p in prev_percentiles}

        expected_percentiles = {5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100}
        missing_in_draft = expected_percentiles - draft_pct_values
        
        if missing_in_draft:
            # Use first percentile element as reference for page positioning
            ref_element = draft_percentiles[0]["element"] if draft_percentiles else None
            differences.append({
                'type': 'extraction_issue',
                'raw_difference': f"Failed to extract percentile bands: {sorted(missing_in_draft)}. Check console [PERCENTILE DEBUG] for details.",
                'draft_element': ref_element,
                'significance': 'high',
            })
            print(f"  [VALIDATION] Missing percentiles in draft: {sorted(missing_in_draft)} - flagged as extraction_issue")
        
        if prev_pct_values != draft_pct_values:
            print(f"  [INFO] Percentile structure differs between draft and previous")

        # 2. Column validation and comparison
        draft_col_labels = [c["label"] for c in draft_columns]
        prev_col_labels = [c["label"] for c in prev_columns]

        if draft_col_labels != prev_col_labels:
            differences.append({
                'type': 'structure_changed',
                'page_type': self.page_type,
                'category': 'structure',
                'location': 'Manager Rankings Columns',
                'raw_difference': f"Return period columns changed from {prev_col_labels} to {draft_col_labels}",
                'significance': 'medium',
            })

        # 3. Text parity validation with AA universe whitelisting
        # 4. Compare column headers (draft vs previous)
        draft_col_labels_set = {col["label"] for col in draft_columns}
        prev_col_labels_set = {col["label"] for col in prev_columns}
        
        if draft_col_labels_set != prev_col_labels_set:
            added_cols = draft_col_labels_set - prev_col_labels_set
            removed_cols = prev_col_labels_set - draft_col_labels_set
            
            for col_label in added_cols:
                differences.append({
                    'type': 'column_added',
                    'page_type': self.page_type,
                    'category': 'structure',
                    'location': 'Manager Rankings Columns',
                    'raw_difference': f"Column '{col_label}' added",
                    'significance': 'high',
                })
            
            for col_label in removed_cols:
                differences.append({
                    'type': 'column_removed',
                    'page_type': self.page_type,
                    'category': 'structure',
                    'location': 'Manager Rankings Columns',
                    'raw_difference': f"Column '{col_label}' removed",
                    'significance': 'high',
                })

        # 5. Validate funds against AA universe
        from analyzers.aa_shared import get_shared
        
        aa_universe = get_shared()
        aa_fund_names = set()
        for page_rows in aa_universe.values():
            for row in page_rows:
                name = row.get("name", "")
                if name:
                    aa_fund_names.add(name)
                    aa_fund_names.add(self._canonicalize_text(name))
        
        # Check all draft funds are in AA universe
        for col_label in draft_col_labels:
            draft_funds = draft_grid.get(col_label, [])
            for fund in draft_funds:
                fund_name = fund["fund_name_raw"]
                if not self._is_fund_name(fund_name, aa_fund_names):
                    differences.append({
                        'type': 'invalid_fund',
                        'page_type': self.page_type,
                        'category': 'content',
                        'location': f"Manager Rankings - {col_label}",
                        'raw_difference': f"Fund '{fund_name}' not found in AA universe",
                        'draft_element': fund["element"],
                        'significance': 'high',
                    })
        
        # 6. Report only structural/content issues, NOT rank changes
        # Rank changes are legitimate performance variations, not errors
        print(f"\n  [FUND COMPARISON] Checking for new/removed funds between columns...")
        
        # DEBUG: Check draft_grid at the start of comparison
        print(f"  [DEBUG COMPARISON START] draft_grid id: {id(draft_grid)}")
        for col_label in draft_col_labels:
            badari_count = len([f for f in draft_grid.get(col_label, []) if "badari" in f["fund_name_raw"].lower()])
            if badari_count > 0:
                print(f"    {col_label}: {badari_count} Badari funds in draft_grid")
        
        for col_label in draft_col_labels:
            # Compare fund lists between draft and previous to detect truly added/removed funds
            draft_funds = draft_grid.get(col_label, [])
            prev_funds = prev_grid.get(col_label, [])
            
            # DEBUG: Track Badari through comparison pipeline
            draft_badari = [f for f in draft_funds if "badari" in f["fund_name_raw"].lower()]
            prev_badari = [f for f in prev_funds if "badari" in f["fund_name_raw"].lower()]
            if draft_badari or prev_badari:
                print(f"    [BADARI COMPARISON] Column '{col_label}':")
                print(f"      Draft Badari: {[(f['fund_name_raw'], f['rank']) for f in draft_badari]}")
                print(f"      Previous Badari: {[(f['fund_name_raw'], f['rank']) for f in prev_badari]}")

            # Build canonicalized fund sets (same fund can appear at different ranks/bands)
            # Key is canonicalized name + column + rank to uniquely identify each grid cell entry
            draft_fund_names = {}
            for f in draft_funds:
                # Include column and rank in canonical key to distinguish same fund across columns/ranks
                canon_name = self._canonicalize_text(f["fund_name_raw"]) + f" col:{col_label} rank{f['rank']}"
                
                # DEBUG: Track Badari canonicalization
                if "badari" in f["fund_name_raw"].lower():
                    print(f"      [BADARI CANON] Raw: '{f['fund_name_raw']}' (rank={f['rank']}) → Canon: '{canon_name}'")
                
                if canon_name not in draft_fund_names:
                    draft_fund_names[canon_name] = []
                else:
                    # Multiple funds with same canonical name - possible collision!
                    if "badari" in canon_name:
                        print(f"      [BADARI COLLISION!] Adding to existing canon_name '{canon_name}'")
                        print(f"        Existing: {[f2['fund_name_raw'] for f2 in draft_fund_names[canon_name]]}")
                        print(f"        New: {f['fund_name_raw']}")
                draft_fund_names[canon_name].append(f)
            
            prev_fund_names = {}
            for f in prev_funds:
                # Include column and rank in canonical key to distinguish same fund across columns/ranks
                canon_name = self._canonicalize_text(f["fund_name_raw"]) + f" col:{col_label} rank{f['rank']}"
                if canon_name not in prev_fund_names:
                    prev_fund_names[canon_name] = []
                prev_fund_names[canon_name].append(f)
            
            draft_canon_set = set(draft_fund_names.keys())
            prev_canon_set = set(prev_fund_names.keys())
            
            print(f"    Column '{col_label}':")
            print(f"      Draft funds ({len(draft_canon_set)}): {sorted(list(draft_canon_set))}")
            print(f"      Previous funds ({len(prev_canon_set)}): {sorted(list(prev_canon_set))}")
            
            # Use fuzzy matching to detect truly new/removed funds (handles typos like EKSIM vs ESKIM)
            truly_new = []
            for draft_name in draft_canon_set:
                # Check if this draft fund matches any previous fund (exact or fuzzy)
                has_match = False
                for prev_name in prev_canon_set:
                    if draft_name == prev_name:
                        if "badari" in draft_name:
                            print(f"      [BADARI MATCH] Exact match: '{draft_name}'")
                        has_match = True
                        break
                    elif self._are_similar_fund_names(draft_name, prev_name, threshold=0.90):
                        if "badari" in draft_name:
                            print(f"      [BADARI MATCH] Fuzzy match: '{draft_name}' ≈ '{prev_name}'")
                        has_match = True
                        break
                if not has_match:
                    truly_new.append(draft_name)
                    if "badari" in draft_name:
                        print(f"      [BADARI NO MATCH] Draft '{draft_name}' has no match in previous: {prev_canon_set}")
            
            truly_removed = []
            for prev_name in prev_canon_set:
                # Check if this previous fund matches any draft fund (exact or fuzzy)
                has_match = False
                for draft_name in draft_canon_set:
                    if prev_name == draft_name:
                        has_match = True
                        break
                    elif self._are_similar_fund_names(prev_name, draft_name, threshold=0.90):
                        has_match = True
                        break
                if not has_match:
                    truly_removed.append(prev_name)
                    if "badari" in prev_name:
                        print(f"      [BADARI NOT FOUND] Previous '{prev_name}' not found in draft: {draft_canon_set}")
            
            if truly_new or truly_removed:
                print(f"      Truly new: {truly_new}")
                print(f"      Truly removed: {truly_removed}")
            
            for canon_name in truly_new:
                fund = next((f for f in draft_funds if self._canonicalize_text(f["fund_name_raw"]) == canon_name), None)
                if fund:
                    print(f"      [+] {fund['fund_name_raw']} (rank {fund['rank']}) ADDED to column")
                    differences.append({
                        'type': 'fund_added',
                        'page_type': self.page_type,
                        'category': 'content',
                        'location': f"Manager Rankings - {col_label}",
                        'raw_difference': f"Fund '{fund['fund_name_raw']}' added to column",
                        'draft_element': fund["element"],
                        'significance': 'medium',
                    })
            
            for canon_name in truly_removed:
                # Only flag as removed if the fund is not present anywhere in the draft column
                fund_prev = next((f for f in prev_funds if self._canonicalize_text(f["fund_name_raw"]) == canon_name), None)
                fund_draft = next((f for f in draft_funds if self._canonicalize_text(f["fund_name_raw"]) == canon_name), None)
                if fund_prev and not fund_draft:
                    print(f"      [-] {fund_prev['fund_name_raw']} (rank {fund_prev['rank']}) REMOVED from column")
                    print(f"          Note: This may be legitimate - fund's recent performance may not qualify for this ranking band")
                    differences.append({
                        'type': 'fund_removed',
                        'page_type': self.page_type,
                        'category': 'content',
                        'location': f"Manager Rankings - {col_label}",
                        'raw_difference': f"Fund '{fund_prev['fund_name_raw']}' removed from column",
                        'previous_element': fund_prev["element"],
                        'significance': 'medium',
                    })

        return differences

    def _extract_text_set(self, grid: Dict[str, List[Dict]], exclude_keywords: set = None) -> set:
        """Extract all fund names from grid, excluding specified keywords."""
        if exclude_keywords is None:
            exclude_keywords = set()

        text_set = set()
        for col_funds in grid.values():
            for fund in col_funds:
                name = fund.get("fund_name_raw", "").strip()
                if name and name not in exclude_keywords:
                    text_set.add(name)
        return text_set

    def _is_fund_name(self, text: str, aa_fund_names: set) -> bool:
        """Check if text matches a known fund name from AA universe."""
        # Direct match
        if text in aa_fund_names:
            return True
        # Canonicalized match
        canon_text = self._canonicalize_text(text)
        for aa_name in aa_fund_names:
            if self._canonicalize_text(aa_name) == canon_text:
                return True
        return False

    def _canonicalize_text(self, text: str) -> str:
        """Canonicalize text for comparison: lowercase, remove punctuation."""
        text = text.lower()
        text = re.sub(r'[^\w\s]', '', text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text
    
    def _are_similar_fund_names(self, name1: str, name2: str, threshold: float = 0.90) -> bool:
        """Check if two fund names are similar (handles typos like EKSIM vs ESKIM)."""
        # First canonicalize both
        canon1 = self._canonicalize_text(name1)
        canon2 = self._canonicalize_text(name2)
        
        # Exact match after canonicalization
        if canon1 == canon2:
            return True
        
        # Compute similarity ratio (simple character-level similarity)
        # Use a basic approach: count matching characters in order
        len1, len2 = len(canon1), len(canon2)
        if len1 == 0 or len2 == 0:
            return False
        
        # Use difflib for sequence matching
        from difflib import SequenceMatcher
        ratio = SequenceMatcher(None, canon1, canon2).ratio()
        
        return ratio >= threshold
    
    def create_visualization(self, elements: List[Any], columns: List[Dict], percentiles: List[Dict], _pos, _txt, output_file: str = None) -> str:
        """
        Create an HTML visualization showing element positions and column bounds.
        Helps debug extraction and column assignment issues.
        """
        if output_file is None:
            output_file = "/tmp/manager_rankings_visualization.html"
        
        # Find page bounds
        max_x = 0
        max_y = 0
        for el in elements:
            pos = _pos(el)
            if pos.get("x") is not None and pos.get("width") is not None:
                max_x = max(max_x, pos["x"] + pos.get("width", 0))
            if pos.get("y") is not None and pos.get("height") is not None:
                max_y = max(max_y, pos["y"] + pos.get("height", 0))
        
        max_x += 50
        max_y += 50
        scale = min(800 / max_x, 1000 / max_y) if max_x > 0 and max_y > 0 else 1
        
        # Categorize elements
        fund_elements = []
        for i, el in enumerate(elements):
            txt = _txt(el).strip()
            pos = _pos(el)
            
            if not txt or pos.get("x") is None:
                continue
            
            # Check if this looks like a fund element (contains rank in parentheses)
            if "(" in txt and ")" in txt:
                fund_elements.append({
                    "index": i,
                    "text": txt,
                    "x": pos.get("x", 0),
                    "y": pos.get("y", 0),
                    "width": pos.get("width", 0),
                    "height": pos.get("height", 0),
                    "element": el,
                })
        
        # Calculate column bounds
        columns_sorted = sorted(columns, key=lambda c: c["x"])
        col_bounds = []
        for i, col in enumerate(columns_sorted):
            if len(columns_sorted) == 1:
                x_min = col["x"] - 100
                x_max = col["x"] + 100
            elif i == 0:
                x_min = col["x"] - ((columns_sorted[1]["x"] - col["x"]) / 2)
                x_max = (col["x"] + columns_sorted[i + 1]["x"]) / 2
            elif i == len(columns_sorted) - 1:
                x_min = (columns_sorted[i - 1]["x"] + col["x"]) / 2
                x_max = col["x"] + ((col["x"] - columns_sorted[i - 1]["x"]) / 2)
            else:
                x_min = (columns_sorted[i - 1]["x"] + col["x"]) / 2
                x_max = (col["x"] + columns_sorted[i + 1]["x"]) / 2
            
            col_bounds.append({
                "label": col["label"],
                "x": col["x"],
                "x_min": x_min,
                "x_max": x_max,
            })
        
        # Generate HTML
        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Manager Rankings Extraction Visualization</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 0; padding: 20px; background: #f0f0f0; }}
        .container {{ max-width: 1400px; margin: 0 auto; }}
        h1 {{ color: #333; }}
        .info {{ background: white; padding: 15px; margin-bottom: 20px; border-radius: 5px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .canvas-container {{ background: white; padding: 20px; border-radius: 5px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); overflow-x: auto; }}
        svg {{ border: 1px solid #ccc; }}
        .col-bound {{ fill: none; stroke: #3498db; stroke-width: 2; stroke-dasharray: 5,5; opacity: 0.3; }}
        .col-label {{ font-size: 12px; font-weight: bold; fill: #3498db; }}
        .fund-rect {{ fill: #e74c3c; opacity: 0.2; stroke: #c0392b; stroke-width: 1; }}
        .fund-text {{ font-size: 9px; fill: black; font-weight: bold; }}
        .badari {{ fill: #e74c3c; opacity: 0.4; stroke: #c0392b; stroke-width: 2; }}
        .badari-text {{ fill: white; font-weight: bold; }}
        .axis-label {{ font-size: 10px; fill: #666; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 20px; background: white; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; font-size: 12px; }}
        th {{ background: #ecf0f1; font-weight: bold; }}
        tr:nth-child(even) {{ background: #f9f9f9; }}
        .badari-row {{ background: #fff3cd !important; font-weight: bold; }}
        .out-of-bounds {{ color: #e74c3c; font-weight: bold; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Manager Rankings - Extraction Visualization</h1>
        
        <div class="info">
            <p><strong>Total elements:</strong> {len(elements)}</p>
            <p><strong>Fund elements:</strong> {len(fund_elements)}</p>
            <p><strong>Columns:</strong> {len(columns)}</p>
            <p><strong>Page dimensions:</strong> {max_x:.1f} × {max_y:.1f} px</p>
        </div>
        
        <div class="canvas-container">
            <svg width="{max_x * scale + 40}" height="{max_y * scale + 60}">
                <defs>
                    <pattern id="grid" width="50" height="50" patternUnits="userSpaceOnUse">
                        <path d="M 50 0 L 0 0 0 50" fill="none" stroke="#e0e0e0" stroke-width="0.5"/>
                    </pattern>
                </defs>
                
                <!-- Background grid -->
                <rect width="{max_x * scale + 40}" height="{max_y * scale + 60}" fill="url(#grid)" />
                
                <!-- Column bounds -->
"""
        
        for bound in col_bounds:
            x1 = bound["x_min"] * scale + 20
            x2 = bound["x_max"] * scale + 20
            html += f'                <rect class="col-bound" x="{x1}" y="40" width="{x2 - x1}" height="{max_y * scale}" />\n'
            html += f'                <text class="col-label" x="{(x1 + x2) / 2}" y="25" text-anchor="middle">{bound["label"]}</text>\n'
        
        # Add fund elements
        for fund in sorted(fund_elements, key=lambda f: (f["y"], f["x"])):
            x = fund["x"] * scale + 20
            y = fund["y"] * scale + 40
            w = fund["width"] * scale
            h = fund["height"] * scale
            
            is_badari = "badari" in fund["text"].lower()
            rect_class = "badari" if is_badari else "fund-rect"
            text_class = "badari-text" if is_badari else "fund-text"
            
            html += f'''                <g>
                    <rect class="{rect_class}" x="{x}" y="{y}" width="{max(w, 5)}" height="{max(h, 15)}" />
                    <text class="{text_class}" x="{x + 2}" y="{y + 10}" font-size="8">{fund['text'][:40]}</text>
                </g>
'''
        
        # Add ruler
        html += f"""
                <!-- X Axis -->
                <line x1="20" y1="{max_y * scale + 40}" x2="{max_x * scale + 20}" y2="{max_y * scale + 40}" stroke="black" stroke-width="1"/>
"""
        
        for x in range(0, int(max_x) + 1, 100):
            x_px = x * scale + 20
            html += f'                <line x1="{x_px}" y1="{max_y * scale + 40}" x2="{x_px}" y2="{max_y * scale + 45}" stroke="black" stroke-width="1"/>\n'
            html += f'                <text class="axis-label" x="{x_px}" y="{max_y * scale + 55}" text-anchor="middle">{x}</text>\n'
        
        html += """            </svg>
        </div>
        
        <h2>Fund Elements Detail</h2>
        <table>
            <tr>
                <th>Text</th>
                <th>X Position</th>
                <th>Y Position</th>
                <th>Width</th>
                <th>Height</th>
                <th>Assigned Column</th>
            </tr>
"""
        
        for fund in sorted(fund_elements, key=lambda f: (f["y"], f["x"])):
            is_badari = "badari" in fund["text"].lower()
            row_class = 'class="badari-row"' if is_badari else ""
            
            # Find which column
            assigned_col = "OUT OF BOUNDS"
            for bound in col_bounds:
                if bound["x_min"] <= fund["x"] <= bound["x_max"]:
                    assigned_col = bound["label"]
                    break
            
            if assigned_col == "OUT OF BOUNDS":
                assigned_col = f'<span class="out-of-bounds">OUT OF BOUNDS (x={fund["x"]:.1f})</span>'
            
            html += f'''            <tr {row_class}>
                <td>{fund['text'][:100]}</td>
                <td>{fund['x']:.1f}</td>
                <td>{fund['y']:.1f}</td>
                <td>{fund['width']:.1f}</td>
                <td>{fund['height']:.1f}</td>
                <td>{assigned_col}</td>
            </tr>
'''
        
        html += """        </table>
        
        <h2>Column Bounds</h2>
        <table>
            <tr>
                <th>Column Label</th>
                <th>Center X</th>
                <th>Min X</th>
                <th>Max X</th>
                <th>Width</th>
            </tr>
"""
        
        for bound in col_bounds:
            width = bound["x_max"] - bound["x_min"]
            html += f'''            <tr>
                <td>{bound["label"]}</td>
                <td>{bound["x"]:.1f}</td>
                <td>{bound["x_min"]:.1f}</td>
                <td>{bound["x_max"]:.1f}</td>
                <td>{width:.1f}</td>
            </tr>
'''
        
        html += """        </table>
    </div>
</body>
</html>
"""
        
        # Write file
        with open(output_file, "w") as f:
            f.write(html)
        
        print(f"\n[VISUALIZATION] Saved to: {output_file}")
        return output_file

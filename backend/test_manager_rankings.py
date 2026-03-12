"""
Unit tests for the Manager Rankings analyzer.
Tests grid extraction, fund matching, and comparison logic.
"""

import sys
sys.path.insert(0, '/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch')

from backend.analyzers.manager_rankings_analyzer import ManagerRankingsAnalyzer


def make_element(text, x, y):
    """Factory function to create mock elements."""
    return {
        "content": text,
        "position": {"x": x, "y": y, "width": 50, "height": 20}
    }


def _pos(el):
    """Extract position from element."""
    return el.get("position", {})


def _txt(el):
    """Extract text from element."""
    return el.get("content", "")


def test_grid_extraction():
    """Test 2D grid extraction with realistic data including multiple funds per cell."""
    print("\n[TEST 1] Grid Extraction - Multiple Funds Per Cell")
    analyzer = ManagerRankingsAnalyzer()
    
    elements = [
        # Headers
        make_element("1 Years Return", 100, 50),
        make_element("5 Years Return", 250, 50),
        # Percentiles
        make_element("5th", 50, 100),
        make_element("50th", 50, 200),
        make_element("95th", 50, 280),
        make_element("100th", 50, 300),
        # Column 1: Single fund per cell
        make_element("Fund A (5)", 95, 110),
        make_element("Fund B (50)", 100, 210),
        make_element("Fund E (95)", 102, 285),
        # Column 2: Multiple funds in single cell (separated by newline)
        # This simulates: "Fund C (2)\nFund D (4)" extracted as one element
        make_element("Fund C (2)\nFund D (4)", 245, 105),
    ]
    
    columns = analyzer._extract_columns(elements, _pos, _txt)
    percentiles = analyzer._extract_percentiles(elements, _pos, _txt)
    grid = analyzer._extract_grid(elements, _pos, _txt, columns, percentiles)
    
    print(f"  Columns detected: {len(columns)}")
    for col in columns:
        print(f"    - {col['label']} (x={col['x']})")
    
    print(f"  Percentiles detected: {len(percentiles)}")
    for pct in percentiles:
        print(f"    - {pct['value']}th (y={pct['y']})")
    
    print(f"  Grid entries:")
    total_funds = 0
    for col_label, funds in grid.items():
        print(f"    - {col_label}: {len(funds)} funds")
        for fund in funds:
            print(f"      • {fund['fund_name_raw']} (rank {fund['rank']}, band {fund['band_value']})")
        total_funds += len(funds)
    
    assert len(grid) == 2, f"Expected 2 columns, got {len(grid)}"
    # Should now extract 5 funds: Fund A, B, E from column 1, and Fund C, D from column 2
    assert total_funds == 5, f"Expected 5 funds total (including multiple per cell), got {total_funds}"
    print("  ✅ Grid extraction test PASSED")


def test_percentile_coverage():
    """Test percentile coverage validation."""
    print("\n[TEST 2] Percentile Coverage Validation")
    analyzer = ManagerRankingsAnalyzer()
    
    # Minimal set: only 5th and 100th
    elements = [
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("100th", 50, 300),
        make_element("Fund A (5)", 95, 110),
        make_element("Fund Z (100)", 100, 310),
    ]
    
    percentiles = analyzer._extract_percentiles(elements, _pos, _txt)
    columns = analyzer._extract_columns(elements, _pos, _txt)
    
    draft_page = {
        "date_text": "Q3 2024",
        "date_element": None,
        "percentiles": percentiles,
        "columns": columns,
        "grid": analyzer._extract_grid(elements, _pos, _txt, columns, percentiles),
    }
    
    previous_page = {
        "date_text": "Q3 2024",
        "date_element": None,
        "percentiles": percentiles,
        "columns": columns,
        "grid": analyzer._extract_grid(elements, _pos, _txt, columns, percentiles),
    }
    
    differences = analyzer._validate_and_compare(draft_page, previous_page, elements, elements, _pos, _txt)
    
    # Should detect missing percentiles
    missing_pct_diffs = [d for d in differences if d['type'] == 'missing_section' and 'Percentiles' in d['location']]
    
    print(f"  Detected {len(missing_pct_diffs)} percentile coverage issues")
    for diff in missing_pct_diffs:
        print(f"    - {diff['raw_difference']}")
    
    assert len(missing_pct_diffs) > 0, "Should detect missing percentiles"
    print("  ✅ Percentile coverage test PASSED")


def test_fund_name_matching():
    """Test fund name matching with AA universe."""
    print("\n[TEST 3] Fund Name Matching")
    analyzer = ManagerRankingsAnalyzer()
    
    # Test canonicalization
    test_cases = [
        ("PVL Company Stock", "pvl company stock"),
        ("Bond Fund - Class A", "bond fund class a"),
        ("International Equity (Hedged)", "international equity hedged"),
    ]
    
    for original, expected_canon in test_cases:
        canon = analyzer._canonicalize_text(original)
        print(f"  '{original}' → '{canon}'")
        assert canon == expected_canon, f"Expected '{expected_canon}', got '{canon}'"
    
    # Test fund name matching
    aa_names = {"pvl company stock", "bond fund", "international equity"}
    
    match_tests = [
        ("PVL Company Stock", True),
        ("Bond Fund", True),
        ("Unknown Fund", False),
        ("Random Text", False),
    ]
    
    print("\n  Fund name matching:")
    for fund_name, should_match in match_tests:
        result = analyzer._is_fund_name(fund_name, aa_names)
        status = "✓" if result == should_match else "✗"
        print(f"    {status} '{fund_name}': {result}")
        assert result == should_match, f"Matching failed for '{fund_name}'"
    
    print("  ✅ Fund name matching test PASSED")


def test_comparison_date_change():
    """Test date change detection."""
    print("\n[TEST 4] Date Change Detection")
    analyzer = ManagerRankingsAnalyzer()
    
    draft_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("Fund A (5)", 95, 110),
    ]
    
    previous_elements = [
        make_element("As of 6/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("Fund A (5)", 95, 110),
    ]
    
    draft_page = analyzer._parse_manager_rankings_page(draft_elements, _pos, _txt)
    previous_page = analyzer._parse_manager_rankings_page(previous_elements, _pos, _txt)
    
    differences = analyzer._validate_and_compare(draft_page, previous_page, draft_elements, previous_elements, _pos, _txt)
    
    date_diffs = [d for d in differences if 'date' in d['raw_difference'].lower()]
    
    print(f"  Detected {len(date_diffs)} date change(s)")
    for diff in date_diffs:
        print(f"    - {diff['raw_difference']}")
    
    assert len(date_diffs) > 0, "Should detect date change"
    print("  ✅ Date change detection test PASSED")


def test_comparison_rank_change():
    """Test that rank changes are NOT flagged as differences (legitimate performance variations)."""
    print("\n[TEST 5] Rank Change Detection (Should NOT be flagged)")
    analyzer = ManagerRankingsAnalyzer()
    
    draft_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("Fund A (3)", 95, 110),  # Changed from 5 to 3
    ]
    
    previous_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("Fund A (5)", 95, 110),
    ]
    
    draft_page = analyzer._parse_manager_rankings_page(draft_elements, _pos, _txt)
    previous_page = analyzer._parse_manager_rankings_page(previous_elements, _pos, _txt)
    
    differences = analyzer._validate_and_compare(draft_page, previous_page, draft_elements, previous_elements, _pos, _txt)
    
    # Rank changes should NOT generate differences (they're legitimate)
    rank_diffs = [d for d in differences if 'rank' in d['type']]
    
    print(f"  Detected {len(rank_diffs)} rank change difference(s)")
    print(f"  Total differences: {len(differences)}")
    
    assert len(rank_diffs) == 0, "Rank changes should NOT be flagged as differences"
    print("  ✅ Rank change test PASSED (correctly not flagged)")


def test_comparison_fund_movement():
    """Test that fund movement across percentile bands is NOT flagged as add/remove (legitimate rank changes)."""
    print("\n[TEST 6B] Fund Movement Across Percentile Bands (Should NOT be flagged)")
    analyzer = ManagerRankingsAnalyzer()
    
    # Same fund "Fund A" at different ranks in different quarters
    draft_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("20th", 50, 150),
        make_element("50th", 50, 200),
        make_element("Fund A (8)", 95, 110),   # Rank 8 → band 5
    ]
    
    previous_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("20th", 50, 150),
        make_element("50th", 50, 200),
        make_element("Fund A (22)", 95, 155),  # Rank 22 → band 20
    ]
    
    draft_page = analyzer._parse_manager_rankings_page(draft_elements, _pos, _txt)
    previous_page = analyzer._parse_manager_rankings_page(previous_elements, _pos, _txt)
    
    differences = analyzer._validate_and_compare(draft_page, previous_page, draft_elements, previous_elements, _pos, _txt)
    
    # Fund movement should NOT generate add/remove/rank differences (it's legitimate)
    # But it may have invalid_fund or percentile errors (test setup issue)
    fund_add_remove = [d for d in differences if d['type'] in ('fund_added', 'fund_removed')]
    rank_diffs = [d for d in differences if 'rank' in d['type']]
    
    print(f"  Detected {len(fund_add_remove)} fund added/removed difference(s)")
    print(f"  Detected {len(rank_diffs)} rank change difference(s)")
    print(f"  Total differences: {len(differences)}")
    for diff in differences:
        print(f"    - [{diff['type']}] {diff['raw_difference']}")
    
    assert len(fund_add_remove) == 0, "Fund movement should NOT be flagged as add/remove"
    assert len(rank_diffs) == 0, "Fund movement should NOT be flagged as rank changes"
    print("  ✅ Fund movement test PASSED (correctly not flagged)")


def test_comparison_fund_added_removed():
    """Test fund addition and removal detection."""
    print("\n[TEST 6] Fund Addition/Removal Detection")
    analyzer = ManagerRankingsAnalyzer()
    
    draft_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("25th", 50, 150),
        make_element("Fund A (5)", 95, 110),
        make_element("Fund C (25)", 100, 160),  # New fund
    ]
    
    previous_elements = [
        make_element("As of 9/30/2024", 100, 20),
        make_element("1 Years Return", 100, 50),
        make_element("5th", 50, 100),
        make_element("25th", 50, 150),
        make_element("Fund A (5)", 95, 110),
        make_element("Fund B (25)", 100, 160),  # Removed in draft (same percentile as Fund C, different rank)
    ]
    
    draft_page = analyzer._parse_manager_rankings_page(draft_elements, _pos, _txt)
    previous_page = analyzer._parse_manager_rankings_page(previous_elements, _pos, _txt)
    
    differences = analyzer._validate_and_compare(draft_page, previous_page, draft_elements, previous_elements, _pos, _txt)
    
    added = [d for d in differences if 'added' in d['type']]
    removed = [d for d in differences if 'removed' in d['type']]
    
    print(f"  Detected {len(added)} fund addition(s):")
    for diff in added:
        if 'Fund' in diff['raw_difference']:
            print(f"    - {diff['raw_difference']}")
    
    print(f"  Detected {len(removed)} fund removal(s):")
    for diff in removed:
        if 'Fund' in diff['raw_difference']:
            print(f"    - {diff['raw_difference']}")
    
    assert len(added) > 0, "Should detect fund addition"
    assert len(removed) > 0, "Should detect fund removal"
    print("  ✅ Fund addition/removal detection test PASSED")


def test_text_extraction_from_grid():
    """Test text set extraction from grid."""
    print("\n[TEST 7] Text Set Extraction")
    analyzer = ManagerRankingsAnalyzer()
    
    grid = {
        "1 Year": [
            {"fund_name_raw": "Fund A", "rank": 5, "band_value": 5},
            {"fund_name_raw": "Fund B", "rank": 15, "band_value": 15},
        ],
        "5 Year": [
            {"fund_name_raw": "Fund A", "rank": 3, "band_value": 5},
            {"fund_name_raw": "Fund C", "rank": 25, "band_value": 25},
        ],
    }
    
    text_set = analyzer._extract_text_set(grid)
    
    print(f"  Extracted {len(text_set)} unique fund names:")
    for name in sorted(text_set):
        print(f"    - {name}")
    
    expected = {"Fund A", "Fund B", "Fund C"}
    assert text_set == expected, f"Expected {expected}, got {text_set}"
    print("  ✅ Text set extraction test PASSED")


def run_all_tests():
    """Run all tests."""
    print("=" * 60)
    print("MANAGER RANKINGS ANALYZER - UNIT TESTS")
    print("=" * 60)
    
    try:
        test_grid_extraction()
        test_percentile_coverage()
        test_fund_name_matching()
        test_comparison_date_change()
        test_comparison_rank_change()
        test_comparison_fund_movement()
        test_comparison_fund_added_removed()
        test_text_extraction_from_grid()
        
        print("\n" + "=" * 60)
        print("✅ ALL TESTS PASSED!")
        print("=" * 60)
        return True
    except AssertionError as e:
        print(f"\n❌ TEST FAILED: {e}")
        return False
    except Exception as e:
        print(f"\n❌ UNEXPECTED ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = run_all_tests()
    exit(0 if success else 1)

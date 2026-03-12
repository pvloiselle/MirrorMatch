#!/usr/bin/env python3
"""
Debug script to trace Badari fund extraction across all columns.
Helps identify if Badari is missing due to extraction issues or legitimate data differences.
"""

import sys
import os
sys.path.insert(0, '/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch')
sys.path.insert(0, '/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch/backend')
os.chdir('/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch')

from backend.utils.pdf_utils import load_pdf_elements
from backend.analyzers.manager_rankings_analyzer import ManagerRankingsAnalyzer
import asyncio

def _pos(el):
    raw_pos = None
    if isinstance(el, dict):
        raw_pos = el.get("position")
    else:
        raw_pos = getattr(el, "position", None)
    out = {}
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

def _txt(el):
    return str(getattr(el, "content", "") or (el.get("content") if isinstance(el, dict) else "") or "")


def find_badari_in_elements(elements, label=""):
    """Find all Badari mentions in raw elements."""
    print(f"\n{'='*80}")
    print(f"Searching for Badari in raw elements {label}")
    print(f"{'='*80}")
    
    badari_elements = []
    for i, el in enumerate(elements):
        txt = _txt(el)
        if "badari" in txt.lower():
            pos = _pos(el)
            badari_elements.append({
                'index': i,
                'text': txt[:100],
                'x': pos.get('x'),
                'y': pos.get('y'),
                'width': pos.get('width'),
            })
            print(f"  [{i}] x={pos.get('x', '?'):6.1f} y={pos.get('y', '?'):6.1f} w={pos.get('width', '?'):5.1f}")
            print(f"      Text: {txt[:100]}")
    
    if not badari_elements:
        print("  (No Badari found in raw elements)")
    
    return badari_elements


async def analyze_and_report(elements, doc_name):
    """Analyze a document and report Badari extraction."""
    print(f"\n{'='*80}")
    print(f"ANALYZING: {doc_name}")
    print(f"{'='*80}")
    print(f"Total elements: {len(elements)}")
    
    # Find raw Badari mentions
    raw_badaris = find_badari_in_elements(elements, f"({doc_name})")
    
    # Parse the page
    analyzer = ManagerRankingsAnalyzer()
    data = analyzer._parse_manager_rankings_page(elements, _pos, _txt)
    
    if not data:
        print("  (Failed to parse page)")
        return
    
    print(f"\nExtracted columns:")
    for col in data['columns']:
        print(f"  - {col['label']:20s}: x={col['x']:6.1f}, bounds=[{col['x_min']:6.1f}, {col['x_max']:6.1f}]")
    
    grid = data['grid']
    print(f"\nExtracted funds by column:")
    for col_label in sorted(grid.keys()):
        funds = grid[col_label]
        print(f"  {col_label}:")
        badari_in_col = [f for f in funds if 'badari' in f['fund_name_raw'].lower()]
        if badari_in_col:
            for f in badari_in_col:
                print(f"    ✓ Badari (rank {f['rank']}, band {f['band_value']}, x={f['x']:.1f}, y={f['y']:.1f})")
        else:
            print(f"    (No Badari)")


def main():
    print("BADARI EXTRACTION DIAGNOSTIC")
    
    # Try to load test documents if they exist
    draft_path = '/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch/backend/uploads/manager_rankings_draft.pdf'
    prev_path = '/Users/peterloiselle/Downloads/post_grad_cs/MirrorMatch/backend/uploads/manager_rankings_previous.pdf'
    
    if not os.path.exists(draft_path):
        print(f"❌ Draft PDF not found: {draft_path}")
        print("   Please ensure the test PDFs are available")
        return
    
    if not os.path.exists(prev_path):
        print(f"❌ Previous PDF not found: {prev_path}")
        print("   Please ensure the test PDFs are available")
        return
    
    print("Loading PDFs...")
    try:
        draft_elements = load_pdf_elements(draft_path, page_num=35)
        print(f"✓ Loaded draft PDF (page 35): {len(draft_elements)} elements")
    except Exception as e:
        print(f"❌ Failed to load draft: {e}")
        return
    
    try:
        prev_elements = load_pdf_elements(prev_path, page_num=31)
        print(f"✓ Loaded previous PDF (page 31): {len(prev_elements)} elements")
    except Exception as e:
        print(f"❌ Failed to load previous: {e}")
        return
    
    # Analyze both
    asyncio.run(analyze_and_report(draft_elements, "Draft (Q2 2023, page 35)"))
    asyncio.run(analyze_and_report(prev_elements, "Previous (Q1 2023, page 31)"))


if __name__ == "__main__":
    main()

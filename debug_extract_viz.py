#!/usr/bin/env python3
"""
Interactive script to visualize PDF extraction for manager rankings pages.
Upload a PDF and specify which page to extract from.
"""

import sys
import os
import pdfplumber
from pathlib import Path

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from analyzers.manager_rankings_analyzer import ManagerRankingsAnalyzer

def visualize_pdf(pdf_path: str, page_num: int = 0):
    """Load a PDF and create visualization for a specific page."""
    
    if not os.path.exists(pdf_path):
        print(f"Error: File not found: {pdf_path}")
        return
    
    print(f"\n{'='*80}")
    print(f"EXTRACTING AND VISUALIZING: {pdf_path}")
    print(f"Page: {page_num}")
    print(f"{'='*80}\n")
    
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if page_num >= len(pdf.pages):
                print(f"Error: PDF has only {len(pdf.pages)} pages (0-{len(pdf.pages)-1})")
                return
            
            page = pdf.pages[page_num]

            # Try to use text lines (with positions). If positions are missing, fall back to words.
            elements = page.extract_text_lines() or []

            def has_positions(items):
                for el in items:
                    raw_pos = None
                    if isinstance(el, dict):
                        raw_pos = el.get("position")
                    else:
                        raw_pos = getattr(el, "position", None)
                    if raw_pos:
                        x = raw_pos.get("x") if isinstance(raw_pos, dict) else getattr(raw_pos, "x", None)
                        width = raw_pos.get("width") if isinstance(raw_pos, dict) else getattr(raw_pos, "width", None)
                        if x is not None and width is not None:
                            return True
                return False

            if not elements or not has_positions(elements):
                print("Fallback: using word-level extraction for positions")
                words = page.extract_words() or []
                converted = []
                for w in words:
                    x0 = w.get("x0")
                    x1 = w.get("x1")
                    top = w.get("top")
                    bottom = w.get("bottom")
                    text = w.get("text", "")
                    if x0 is None or x1 is None or top is None or bottom is None:
                        continue
                    converted.append({
                        "content": text,
                        "position": {
                            "x": float(x0),
                            "y": float(top),
                            "width": float(x1 - x0),
                            "height": float(bottom - top),
                        },
                    })
                elements = converted
            
            print(f"Total pages in PDF: {len(pdf.pages)}")
            print(f"Extracted {len(elements)} text elements from page {page_num}")
            
            # Helper functions (same as analyzer uses)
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
                            except:
                                pass
                    return out
                for k in ("x", "y", "width", "height"):
                    if hasattr(raw_pos, k):
                        try:
                            out[k] = float(getattr(raw_pos, k))
                        except:
                            pass
                return out
            
            def _txt(el):
                return str(getattr(el, "content", "") or (el.get("content") if isinstance(el, dict) else "") or "")
            
            # Extract columns and percentiles first
            analyzer = ManagerRankingsAnalyzer()
            columns = analyzer._extract_columns(elements, _pos, _txt)
            percentiles = analyzer._extract_percentiles(elements, _pos, _txt)
            
            print(f"Found {len(columns)} columns: {[c['label'] for c in columns]}")
            print(f"Found {len(percentiles)} percentiles: {[p['value'] for p in percentiles]}")
            
            # Generate visualization
            base_name = Path(pdf_path).stem
            output_file = Path(pdf_path).parent / f"{base_name}_page{page_num}_viz.html"
            analyzer.create_visualization(elements, columns, percentiles, _pos, _txt, str(output_file))
            
            print(f"\n✓ Visualization created: {output_file}")
            print(f"  Open this file in a web browser to see the extraction layout")
            print(f"\n  Column bounds (dashed lines) show where the analyzer expects each column")
            print(f"  Fund elements (colored boxes) show actual extracted positions")
            print(f"  Red boxes = Badari funds (pay special attention!)")
            print(f"\n  If a fund is outside its column's bounds, it will be assigned to the wrong column")
    
    except Exception as e:
        print(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()

def interactive_mode():
    """Interactive mode to upload and select a page."""
    print("\n" + "="*80)
    print("PDF Extraction Visualizer - Interactive Mode")
    print("="*80 + "\n")
    
    # Get PDF path
    while True:
        pdf_path = input("Enter path to PDF file (or 'quit' to exit): ").strip()
        if pdf_path.lower() == 'quit':
            return
        if os.path.exists(pdf_path):
            break
        print(f"  File not found: {pdf_path}\n")
    
    # Get page count
    try:
        with pdfplumber.open(pdf_path) as pdf:
            total_pages = len(pdf.pages)
            print(f"\n✓ PDF loaded: {total_pages} pages (0-{total_pages-1})")
    except Exception as e:
        print(f"Error reading PDF: {e}")
        return
    
    # Get page number
    while True:
        try:
            page_str = input(f"Enter page number to visualize (0-{total_pages-1}): ").strip()
            page_num = int(page_str)
            if 0 <= page_num < total_pages:
                break
            print(f"  Page must be between 0 and {total_pages-1}\n")
        except ValueError:
            print(f"  Invalid page number\n")
    
    # Visualize
    visualize_pdf(pdf_path, page_num)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        # Interactive mode
        interactive_mode()
    else:
        # Command-line mode
        pdf_path = sys.argv[1]
        page_num = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        visualize_pdf(pdf_path, page_num)

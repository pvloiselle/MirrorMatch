#!/usr/bin/env python3
"""Find which page has manager rankings data."""

import sys
import pdfplumber
import re

pdf_path = sys.argv[1] if len(sys.argv) > 1 else "backend/uploads/0fe8e822-7e9f-42e4-a058-11b5fe23cc7c_TSLA-Q2-2025-Update.pdf"

print(f"Scanning {pdf_path}...\n")

with pdfplumber.open(pdf_path) as pdf:
    print(f"Total pages: {len(pdf.pages)}\n")
    
    for page_num, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        lines = page.extract_text_lines()
        
        has_rankings = any(keyword in text.lower() for keyword in ["manager", "ranking", "return", "percentile", "1 year return"])
        has_funds = any("(" in str(line) and ")" in str(line) for line in (lines or []))
        
        if has_rankings or has_funds:
            print(f"Page {page_num}: CANDIDATE FOR RANKINGS")
            print(f"  - Has ranking keywords: {has_rankings}")
            print(f"  - Has fund elements (text with parentheses): {has_funds}")
            print(f"  - Text elements: {len(lines or [])}")
            
            # Show first few lines
            if lines:
                print(f"  - First 3 lines:")
                for i, line in enumerate(lines[:3]):
                    txt = line.get("text") if isinstance(line, dict) else (getattr(line, "text", "") if hasattr(line, "text") else str(line)[:80])
                    print(f"    {i}: {str(txt)[:80]}")
            print()

# analyzers/page_classifier.py

from typing import List, Dict
from models import DocumentElement
import re

class PageClassifier:
    def __init__(self):
        self.found_title_page = False  # Track if we've already found a title page
    
    def classify_page(self, page_elements: List[DocumentElement]) -> str:
        """Classify a page based on its content and structure"""
        
        page_num = page_elements[0].page if page_elements else "unknown"

        page_text = self._extract_page_text(page_elements)
        print(f"\n📄 Page {page_num} Content:")
        print(f"   Text: {page_text[:200]}...")  # First 200 characters
        print(f"   Total length: {len(page_text)} characters")
        print(f"   Elements: {len(page_elements)}")

        
        # Check for title page first (only if we haven't found one yet)
        if not self.found_title_page and self._is_title_page(page_elements):
            self.found_title_page = True
            print(f"📄 Page {page_num}: TITLE PAGE")
            return 'title_page'
        
        # Check for table of contents
        if self._is_table_of_contents(page_elements):
            print(f"📄 Page {page_num}: TABLE OF CONTENTS")
            return 'table_of_contents'
        
        # Check for section header page
        if self._is_section_header(page_elements):
            print(f"📄 Page {page_num}: SECTION HEADER")
            return 'section_header'
        
        if self._is_market_environment_content(page_elements):
            print(f"📄 Page {page_num}: MARKET ENVIRONMENT CONTENT")
            return 'market_environment_content'

        if self._is_investment_options_summary(page_elements):
            print(f"📄 Page {page_num}: INVESTMENT OPTIONS SUMMARY")
            return 'investment_options_summary'
        
        if self._is_manager_rankings_vs_peers(page_elements):
            print(f"📄 Page {page_num}: MANAGER RANKINGS VS PEERS")
            return 'manager_rankings_vs_peers'
        
        # Check for asset returns page
        if self._is_asset_returns_page(page_elements):
            print(f"📄 Page {page_num}: ASSET RETURNS PAGE")
            return 'asset_returns_page'

        if self._is_asset_allocation_pie_chart(page_elements):
            print(f"📄 Page {page_num}: ASSET ALLOCATION PIE CHART")
            return 'asset_allocation_pie_chart'
        
        if self._is_yearly_asset_returns_page(page_elements):
            print(f"📄 Page {page_num}: YEARLY ASSET RETURNS")
            return 'yearly_asset_returns'
        
        if self._is_executive_summary(page_elements):
            print(f"📄 Page {page_num}: EXECUTIVE SUMMARY")
            return 'executive_summary'
        
        if self._is_asset_allocation_annual_change(page_elements):
            print(f"📄 Page {page_num}: ASSET ALLOCATION ANNUAL CHANGE")
            return 'asset_allocation_annual_change'
        
        if self._is_expense_ratio_page(page_elements):
            print(f"📄 Page {page_num}: EXPENSE RATIO")
            return 'expense_ratio'
        
        # Add other page type checks here...
        
        print(f"📄 Page {page_num}: UNKNOWN")
        return 'unknown'
    
    def _is_title_page(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a title page"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Check if page contains "report" anywhere
        if 'report' not in page_text:
            return False
        
        # Look for time period indicators
        time_indicators = [
            'q1', 'q2', 'q3', 'q4', 'quarter', 'quarterly',
            'january', 'february', 'march', 'april', 'may', 'june',
            'july', 'august', 'september', 'october', 'november', 'december',
            '2023', '2024', '2025'
        ]
        
        return any(indicator in page_text for indicator in time_indicators)
    
    def _is_table_of_contents(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a table of contents page"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Must have explicit TOC title indicators
        title_indicators = ['table of contents', 'contents']
        has_toc_title = any(indicator in page_text for indicator in title_indicators)
        
        if not has_toc_title:
            return False
        
        # Now verify the structure is actually TOC-like
        return self._has_strict_toc_structure(page_elements)

    def _has_strict_toc_structure(self, page_elements: List[DocumentElement]) -> bool:
        """Detect TOC structure - lines with text followed by dots and page numbers
        
        After Y-rounding fix, TOC entries may be split across multiple elements:
        - Element 1: "Market Environment"
        - Element 2: "..............."
        - Element 3: "3"
        
        So we check for: text element + dots element + digit element on similar Y positions
        """
        
        toc_pattern_count = 0
        
        # Check both single-element and multi-element TOC patterns
        for i, element in enumerate(page_elements):
            content = element.content.strip()
            
            # Pattern 1: Single element with text + dots + number
            if len(content) > 10 and ('.' in content):
                words = content.split()
                if len(words) >= 2 and words[-1].isdigit():
                    if '.' in content:
                        toc_pattern_count += 1
                        print(f"   ✓ Found TOC pattern (single): '{content[:40]}...'")
            
            # Pattern 2: Adjacent elements forming TOC entry
            # Look for: text + dots + number across 2-3 elements on same line
            if i < len(page_elements) - 2:
                next_el = page_elements[i + 1]
                next_next_el = page_elements[i + 2]
                
                # Check if on roughly same Y position (within 5pt)
                y_diff_1 = abs(element.position.y - next_el.position.y)
                y_diff_2 = abs(next_el.position.y - next_next_el.position.y)
                
                if y_diff_1 <= 5.0 and y_diff_2 <= 5.0:
                    # Check pattern: text + dots + digit
                    has_text = len(element.content.strip()) > 3 and not element.content.strip().replace('.', '').isdigit()
                    has_dots = next_el.content.count('.') >= 3
                    has_number = next_next_el.content.strip().isdigit()
                    
                    if has_text and has_dots and has_number:
                        toc_pattern_count += 1
                        combined = f"{element.content.strip()} {next_el.content.strip()[:10]}... {next_next_el.content.strip()}"
                        print(f"   ✓ Found TOC pattern (multi): '{combined[:50]}'")
        
        print(f"   Found {toc_pattern_count} TOC patterns")
        return toc_pattern_count >= 3

    def _is_section_header(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a section header page (only one main text chunk besides page number)"""
        
        # Filter out very small elements (likely page numbers, footers, etc.)
        significant_elements = [
            elem for elem in page_elements 
            if len(elem.content.strip()) > 2 and elem.position.height > 8
        ]
        
        # Filter out elements that look like page numbers (just digits)
        non_page_number_elements = [
            elem for elem in significant_elements
            if not elem.content.strip().isdigit()
        ]
        
        # Section header should have very few text elements (1-3 main chunks)
        if len(non_page_number_elements) > 3:
            return False
        
        # Should have at least one substantial text element
        if len(non_page_number_elements) == 0:
            return False
        
        # The main text should be reasonably sized (not tiny footnote text)
        main_elements = [
            elem for elem in non_page_number_elements
            if elem.position.height > 12  # Reasonably sized text
        ]
        
        # Section header typically has 1-2 main text elements
        return 1 <= len(main_elements) <= 2
    

    def _is_market_environment_content(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a market review and outlook page with title-sized text"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Calculate average font size for comparison
        font_sizes = [elem.position.height for elem in page_elements if elem.position.height > 0]
        if not font_sizes:
            return False
        
        avg_font_size = sum(font_sizes) / len(font_sizes)
        large_font_threshold = avg_font_size * 1.3  # 30% larger than average
        
        # Look for market review variants
        market_indicators = [
            'market review', 'market environment', 'market outlook', 
            'performance summary', 'economic fundamentals', 'risk factors', 
            'regional equity returns', 'us equity factor and sector returns', 
            'equity fundamentals', 'interest rates and fixed income', 
            'monetary policy', 'alternative investment performance', 
            'valuations and yields'
        ]
        
        # Check each element for market indicators in larger font
        for element in page_elements:
            element_text = element.content.lower()
            
            # Only check elements with larger than average font size
            if element.position.height >= large_font_threshold:
                for indicator in market_indicators:
                    if indicator in element_text:
                        return True
        
        return False
    
    def _is_investment_options_summary(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is an investment options summary page"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Look for key indicators
        objective_indicators = ['objective', 'investment objective']
        has_objective = any(indicator in page_text for indicator in objective_indicators)
        
        if not has_objective:
            return False
        
        # Look for typical investment categories
        investment_categories = [
            'professionally managed',
            'capital preservation', 
            'income focused',
            'inflation sensitive',
            'growth',
            'equity focused',
            'us large cap',
            'us small',
            'mid cap',
            'world ex-us'
        ]
        
        category_count = sum(1 for category in investment_categories if category in page_text)
        
        # Look for legend indicators
        legend_indicators = ['legend', 'key', 'symbols']
        has_legend = any(indicator in page_text for indicator in legend_indicators)
        
        # Must have objective column AND multiple investment categories
        return has_objective and category_count >= 2
    

    def _is_manager_rankings_vs_peers(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a manager rankings vs peers page"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Look for the specific phrase
        ranking_indicators = [
            'manager rankings vs. peers',
            'manager rankings vs peers',
            'manager ranking vs peers',
            'manager ranking vs. peers',
            'annualized active manager rankings vs. style peers',
            'annualized active manager rankings vs Style Peers',
            'annualized active manager ranking vs. style peers',
            'annualized active manager ranking vs style peers'
        ]
        
        return any(indicator in page_text for indicator in ranking_indicators)
    
    def _is_asset_returns_page(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is an asset returns/performance page"""
        
        page_text = self._extract_page_text(page_elements).lower()

        # Exclude peer scattergram pages which sometimes share performance terms
        if "peer group scattergram" in page_text:
            return False
        
        # Must have "Performance" indicator
        performance_indicators = ['performance', 'returns', 'asset returns']
        has_performance = any(indicator in page_text for indicator in performance_indicators)
        
        if not has_performance:
            return False
        
        # Look for time period indicators
        time_periods = [
            'qtd', '3 month', '1 month', '1 year', '3 year', 
            '5 year', '7 year', '10 year', 'ytd'
        ]
        
        period_count = sum(1 for period in time_periods if period in page_text)
        
        # Must have performance label AND at least 3 time periods
        return has_performance and period_count >= 3
    
    def _is_yearly_asset_returns_page(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is a yearly asset returns page with consecutive years"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Must have performance-related content
        performance_indicators = ['performance', 'returns', 'asset returns']
        has_performance = any(indicator in page_text for indicator in performance_indicators)
        
        if not has_performance:
            return False
        
        # Look for 3+ consecutive years with only spaces between them
        # Pattern: year followed by spaces, then another year, etc.
        import re
        # More flexible pattern that handles varying amounts of whitespace
        consecutive_years_pattern = r'\b(20\d{2})(?:\s+(20\d{2})){2,}\b'
        
        matches = re.finditer(consecutive_years_pattern, page_text)
        
        for match in matches:
            # Extract all years from the match
            years_in_sequence = re.findall(r'20\d{2}', match.group())
            
            if len(years_in_sequence) >= 3:
                # Convert to integers and check if they're actually consecutive
                year_ints = [int(year) for year in years_in_sequence]
                
                # Check if the years are consecutive (e.g., 2020, 2021, 2022)
                is_consecutive = True
                for i in range(1, len(year_ints)):
                    if year_ints[i] != year_ints[i-1] + 1:
                        is_consecutive = False
                        break
                
                if is_consecutive:
                    return True
        
        return False

    

    def _is_executive_summary(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is an executive summary page"""
        
        page_text = self._extract_page_text(page_elements).lower()
        
        # Look for summary-related titles
        summary_indicators = [
            'summary', 'executive summary', 'overview', 'highlights',
            'key points', 'conclusions', 'at a glance'
        ]
        
        has_summary_title = any(indicator in page_text for indicator in summary_indicators)
        
        if not has_summary_title:
            return False
        
        # Count words (rough estimate)
        word_count = len(page_text.split())
        
        # Must have summary-type title AND substantial content (at least 200 words)
        return has_summary_title and word_count >= 200
    
    def _is_asset_allocation_pie_chart(self, page_elements: List[DocumentElement]) -> bool:
        page_text = self._extract_page_text(page_elements).lower()
        
        allocation_categories = [
            'target-date', 'target date', 'company stock', 'diversified inflation',
            'domestic equity', 'stable value', 'domestic fixed', 'international equity'
        ]
        
        # Look for category immediately followed by percentage
        import re
        category_with_percentage_count = 0
        
        for category in allocation_categories:
            # Pattern: category name followed by optional whitespace/punctuation, then percentage
            pattern = rf'{re.escape(category)}\s*[:\-]?\s*\d+(?:\.\d+)?%'
            if re.search(pattern, page_text):
                category_with_percentage_count += 1
        
        return category_with_percentage_count >= 3  # Need at least 3 categories with percentages
    

    def _is_asset_allocation_annual_change(self, page_elements: List[DocumentElement]) -> bool:
        """Detect if this is an asset allocation annual change page"""
        
        page_text = self._extract_page_text(page_elements)
        
        # Look for the unique pattern "$ % $ %"
        return "$ % $ %" in page_text


    def _is_expense_ratio_page(self, page_elements: List[DocumentElement]) -> bool:
            """Detect if this is an expense ratio page"""
            
            page_text = self._extract_page_text(page_elements)
            
            # Look for the unique peer group fee range pattern
            return "Peer Group Fee Range" in page_text and "25th 50th 75th" in page_text


    def _has_toc_structure(self, page_elements: List[DocumentElement]) -> bool:
        """Check if page has typical TOC structure (text on left, numbers on right)"""
        
        # Group elements by approximate Y position (same line)
        lines = self._group_elements_by_line(page_elements)
        
        toc_line_count = 0
        
        for line_elements in lines:
            if len(line_elements) < 2:
                continue
                
            # Sort by X position (left to right)
            sorted_elements = sorted(line_elements, key=lambda e: e.position.x)
            
            leftmost = sorted_elements[0]
            rightmost = sorted_elements[-1]
            
            # Check if line has text on left and number on right
            left_text = leftmost.content.strip()
            right_text = rightmost.content.strip()
            
            # Left side should be descriptive text (not just numbers)
            has_descriptive_left = (len(left_text) > 3 and 
                                   not left_text.isdigit() and 
                                   any(char.isalpha() for char in left_text))
            
            # Right side should be page numbers or dots/dashes leading to numbers
            has_page_number_right = (right_text.isdigit() or 
                                    re.match(r'^[\.\-\s]*\d+$', right_text))
            
            # Check for dotted lines (common in TOCs)
            middle_elements = sorted_elements[1:-1] if len(sorted_elements) > 2 else []
            has_dots = any('.' in elem.content for elem in middle_elements)
            
            if has_descriptive_left and (has_page_number_right or has_dots):
                toc_line_count += 1
        
        # If we have multiple lines with TOC structure, it's likely a TOC
        return toc_line_count >= 3

    def _group_elements_by_line(self, page_elements: List[DocumentElement], tolerance: float = 5.0) -> List[List[DocumentElement]]:
        """Group elements that appear on the same horizontal line"""
        if not page_elements:
            return []
        
        # Sort by Y position
        sorted_elements = sorted(page_elements, key=lambda e: e.position.y)
        
        lines = []
        current_line = [sorted_elements[0]]
        
        for element in sorted_elements[1:]:
            # If Y positions are close, they're on the same line
            if abs(element.position.y - current_line[0].position.y) <= tolerance:
                current_line.append(element)
            else:
                lines.append(current_line)
                current_line = [element]
        
        lines.append(current_line)  # Don't forget the last line
        return lines
    
    def _extract_page_text(self, page_elements: List[DocumentElement]) -> str:
        """Extract all text from page elements"""
        return ' '.join([elem.content for elem in page_elements])
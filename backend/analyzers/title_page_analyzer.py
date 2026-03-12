import re
from .base_analyzer import BasePageAnalyzer

class TitlePageAnalyzer(BasePageAnalyzer):
    def __init__(self):
        self.page_type = 'title_page'
    
    async def analyze(self, draft_elements, previous_elements, draft_pages, previous_pages, quarter_info=None):
        """Return raw differences for batch AI analysis"""
        differences = []
        
        print(f"\n=== TITLE PAGE ANALYSIS ===")
        print(f"Draft elements: {len(draft_elements)}, Previous elements: {len(previous_elements)}")

        print(f"DEBUG: draft_pages={draft_pages}, type={type(draft_pages)}")
        print(f"DEBUG: previous_pages={previous_pages}, type={type(previous_pages)}")
        print(f"DEBUG: expected_page_no={draft_pages}")

        
        if quarter_info:
            print(f"📅 Expected quarter: Q{quarter_info['quarter']} {quarter_info['year']}")
        
        # Check page numbering consistency (shared logic from base class)
        differences.extend(self._check_page_numbering_consistency(
            draft_elements,
            previous_elements,
            draft_pages,        # still passing through for signature compatibility
            previous_pages,     # still passing through for signature compatibility
            expected_page_no=draft_pages  # <- use current page index as expected
        ))

        # NEW: Validate quarter information if provided by user
        if quarter_info:
            quarter_validation_issues = self._validate_document_quarter(
                draft_elements, quarter_info, draft_pages, previous_pages
            )
            differences.extend(quarter_validation_issues)
        
        # Check if we have the expected 5 elements in both documents
        if len(draft_elements) != 5 or len(previous_elements) != 5:
            differences.append({
                'type': 'structure_mismatch',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'draft_elements': draft_elements,
                'previous_elements': previous_elements,
                'raw_difference': f'Title page structure mismatch: Draft has {len(draft_elements)} elements, Previous has {len(previous_elements)} elements (expected 5 each)',
                'category': 'structure'
            })
            return differences
        
        # Check content for elements 0, 1, 2, 4 (should be identical)
        identical_elements = [0, 1, 2, 4]
        
        for idx in identical_elements:
            draft_content = draft_elements[idx].content.strip()
            previous_content = previous_elements[idx].content.strip()
            
            if draft_content != previous_content:
                diff_details = self._analyze_text_difference(draft_content, previous_content)
                
                differences.append({
                    'type': 'content_mismatch',
                    'page_type': self.page_type,
                    'element_index': idx,
                    'draft_pages': draft_pages,
                    'previous_pages': previous_pages,
                    'draft_element': draft_elements[idx],
                    'previous_element': previous_elements[idx],
                    'raw_difference': f'Element {idx} content differs: "{draft_content}" vs "{previous_content}". Details: {diff_details}',
                    'category': 'content'
                })
        
        # Check positioning for ALL elements (separate from content)
        for idx in range(min(len(draft_elements), len(previous_elements))):
            draft_pos = draft_elements[idx].position
            previous_pos = previous_elements[idx].position
            
            x_diff = abs(draft_pos.x - previous_pos.x)
            y_diff = abs(draft_pos.y - previous_pos.y)
            
            if x_diff > 5.0 or y_diff > 5.0:
                differences.append({
                    'type': 'positioning_inconsistency',
                    'page_type': self.page_type,
                    'element_index': idx,
                    'draft_pages': draft_pages,
                    'previous_pages': previous_pages,
                    'draft_element': draft_elements[idx],
                    'previous_element': previous_elements[idx],
                    'raw_difference': f'Element {idx} position differs: Draft({draft_pos.x:.1f}, {draft_pos.y:.1f}) vs Previous({previous_pos.x:.1f}, {previous_pos.y:.1f}). X diff: {x_diff:.1f}pt, Y diff: {y_diff:.1f}pt',
                    'category': 'layout'
                })
        
        # Element 3 should show quarter progression (content validation)
        if len(draft_elements) >= 4 and len(previous_elements) >= 4:
            quarter_validation = self._validate_quarter_progression(
                draft_elements[3].content.strip(),
                previous_elements[3].content.strip()
            )
            
            if not quarter_validation['valid']:
                differences.append({
                    'type': 'quarter_progression_error',
                    'page_type': self.page_type,
                    'element_index': 3,
                    'draft_pages': draft_pages,
                    'previous_pages': previous_pages,
                    'draft_element': draft_elements[3],
                    'previous_element': previous_elements[3],
                    'raw_difference': quarter_validation['error'],
                    'category': 'data',
                    'quarter_details': {
                        'draft_quarter': quarter_validation['draft_quarter'],
                        'previous_quarter': quarter_validation['previous_quarter'],
                        'recommendation': quarter_validation['recommendation']
                    }
                })
        
        print(f"Found {len(differences)} title page issues for batch AI analysis")
        for diff in differences:
            desc = diff.get('raw_difference') or diff.get('description') or ''
            print(f"  - {diff.get('type', 'unknown')}: {desc}")

        
        return differences
    
    def _validate_document_quarter(self, draft_elements, quarter_info, draft_pages, previous_pages):
        """Validate that the document's quarter matches user-specified quarter"""
        differences = []
        
        expected_quarter = quarter_info['quarter']
        expected_year = quarter_info['year']
        
        # Extract all text from title page
        title_page_text = ' '.join([elem.content for elem in draft_elements])
        
        # Parse quarter information from title page
        document_quarter_info = self._parse_quarter_info(title_page_text)
        
        if not document_quarter_info:
            differences.append({
                'type': 'quarter_info_not_found',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': f'Could not find quarter information on title page. Expected Q{expected_quarter} {expected_year} but no quarter info detected in document text.',
                'category': 'data',
                'quarter_validation': {
                    'expected_quarter': expected_quarter,
                    'expected_year': expected_year,
                    'found_quarter': None,
                    'found_year': None
                }
            })
            return differences
        
        found_year, found_quarter = document_quarter_info
        
        # Check if document quarter matches user-specified quarter
        if found_quarter != expected_quarter or found_year != expected_year:
            differences.append({
                'type': 'quarter_mismatch',
                'page_type': self.page_type,
                'draft_pages': draft_pages,
                'previous_pages': previous_pages,
                'raw_difference': f'Document quarter mismatch: User specified Q{expected_quarter} {expected_year}, but document shows Q{found_quarter} {found_year}. Please verify you selected the correct quarter or uploaded the correct document.',
                'category': 'data',
                'quarter_validation': {
                    'expected_quarter': expected_quarter,
                    'expected_year': expected_year,
                    'found_quarter': found_quarter,
                    'found_year': found_year
                }
            })
        else:
            print(f"✅ Quarter validation passed: Document Q{found_quarter} {found_year} matches user selection")
        
        return differences
    
    def _analyze_text_difference(self, text1, text2):
        """Analyze specific differences between two text strings"""
        if text1 == text2:
            return "No differences"
        
        differences = []
        
        # Check for extra/missing spaces
        if text1.replace(' ', '') == text2.replace(' ', ''):
            spaces1 = text1.count(' ')
            spaces2 = text2.count(' ')
            differences.append(f"Space count differs: {spaces1} vs {spaces2}")
        
        # Check for case differences
        if text1.lower() == text2.lower():
            differences.append("Case/capitalization differs")
        
        # Check for word-level differences
        words1 = text1.split()
        words2 = text2.split()
        
        if len(words1) != len(words2):
            differences.append(f"Word count differs: {len(words1)} vs {len(words2)}")
        
        # Find different words
        max_len = max(len(words1), len(words2))
        for i in range(max_len):
            word1 = words1[i] if i < len(words1) else "[MISSING]"
            word2 = words2[i] if i < len(words2) else "[MISSING]"
            if word1 != word2:
                differences.append(f"Word {i+1}: '{word1}' vs '{word2}'")
        
        return "; ".join(differences) if differences else "Different text content"
    
    def _validate_quarter_progression(self, draft_quarter, previous_quarter):
        """Validate that draft quarter follows previous quarter chronologically"""
        
        # Parse quarter information from both strings
        draft_q_info = self._parse_quarter_info(draft_quarter)
        previous_q_info = self._parse_quarter_info(previous_quarter)
        
        if not draft_q_info or not previous_q_info:
            return {
                'valid': False,
                'error': f'Could not parse quarter information: "{draft_quarter}" and/or "{previous_quarter}"',
                'recommendation': 'Ensure quarter is specified in format like "Q2 2023", "Second Quarter 2023", etc.',
                'draft_quarter': draft_quarter,
                'previous_quarter': previous_quarter
            }
        
        # Check if year and quarter progression is valid
        draft_year, draft_q = draft_q_info
        previous_year, previous_q = previous_q_info
        
        # Calculate expected next quarter
        if previous_q == 4:
            expected_year = previous_year + 1
            expected_quarter = 1
        else:
            expected_year = previous_year
            expected_quarter = previous_q + 1
        
        if draft_year == expected_year and draft_q == expected_quarter:
            return {
                'valid': True,
                'draft_quarter': draft_quarter,
                'previous_quarter': previous_quarter
            }
        else:
            return {
                'valid': False,
                'error': f'Quarter progression invalid: "{previous_quarter}" should be followed by Q{expected_quarter} {expected_year}, but found "{draft_quarter}"',
                'recommendation': f'Update quarter to "Q{expected_quarter} {expected_year}" or equivalent format',
                'draft_quarter': draft_quarter,
                'previous_quarter': previous_quarter
            }
    
    def _parse_quarter_info(self, quarter_text):
        """Parse quarter number and year from various text formats"""
        quarter_patterns = [
            # Q1, Q2, Q3, Q4 formats
            r'Q([1-4])\s+(\d{4})',
            r'([1-4])Q\s+(\d{4})',
            # First Quarter, Second Quarter, etc.
            r'(First|Second|Third|Fourth)\s+Quarter\s+(\d{4})',
            # 1st Quarter, 2nd Quarter, etc.
            r'([1-4])(?:st|nd|rd|th)\s+Quarter\s+(\d{4})',
        ]
        
        quarter_map = {
            '1': 1, 'First': 1, 'first': 1,
            '2': 2, 'Second': 2, 'second': 2,
            '3': 3, 'Third': 3, 'third': 3,
            '4': 4, 'Fourth': 4, 'fourth': 4
        }
        
        for pattern in quarter_patterns:
            match = re.search(pattern, quarter_text, re.IGNORECASE)
            if match:
                quarter_str = match.group(1)
                year_str = match.group(2)
                
                # Convert quarter to number
                quarter_num = quarter_map.get(quarter_str, quarter_map.get(quarter_str.lower()))
                if quarter_num and year_str.isdigit():
                    return (int(year_str), quarter_num)
        
        return None
from typing import List, Dict, Any, Optional, Tuple
from models import DocumentElement, DocumentDifference, DifferenceType, AIAnalysis, VisualAnnotation, Significance
import re
import uuid
from fuzzywuzzy import fuzz
import pandas as pd

class FinancialDocumentReviewer:
    def __init__(self):
        self.currency_pattern = re.compile(r'\$[\d,]+(?:\.\d{2})?[KMB]?')
        self.percentage_pattern = re.compile(r'\d+\.\d+%')
        self.number_pattern = re.compile(r'\b\d+(?:,\d{3})*(?:\.\d+)?[%]?\b')
        print("🏗️  FinancialDocumentReviewer initialized with patterns:")
        print(f"   💰 Currency pattern: {self.currency_pattern.pattern}")
        print(f"   📊 Percentage pattern: {self.percentage_pattern.pattern}")
        print(f"   🔢 Number pattern: {self.number_pattern.pattern}")
        
    def perform_full_review(self, 
                           draft_elements: List[DocumentElement],
                           previous_quarter_elements: List[DocumentElement],
                           backup_files_data: Dict[str, Any]) -> List[Dict]:
        """
        Perform ONLY the specific financial document review tasks requested:
        - Missing/added pages
        - Footnotes dropped/changed/added  
        - Page titles changed
        - Missing data points or labels
        - Fund names and identifiers consistency
        - Asset values vs backup files
        - Fee page vs backup files
        - Reasonableness of assets and fees
        - Reasonableness of returns
        - Executive summary review
        """
        print("\n" + "="*80)
        print("🔍 STARTING COMPREHENSIVE FINANCIAL DOCUMENT REVIEW")
        print("="*80)
        
        print(f"📄 Draft document: {len(draft_elements)} elements across {max([e.page for e in draft_elements]) if draft_elements else 0} pages")
        print(f"📄 Previous quarter: {len(previous_quarter_elements)} elements across {max([e.page for e in previous_quarter_elements]) if previous_quarter_elements else 0} pages")
        print(f"📁 Backup files provided: {len(backup_files_data)} files")
        
        # Log sample content from each document
        if draft_elements:
            print(f"📄 Sample draft content: '{draft_elements[0].content[:100]}...'")
        if previous_quarter_elements:
            print(f"📄 Sample previous content: '{previous_quarter_elements[0].content[:100]}...'")
        
        all_findings = []
        
        # 1. PAGE-BY-PAGE COMPARISON
        print("\n" + "-"*60)
        print("1️⃣ CHECKING MISSING/ADDED PAGES")
        print("-"*60)
        page_findings = self._check_missing_added_pages(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(page_findings)} page-related issues")
        all_findings.extend(page_findings)
        
        # 2. FOOTNOTES ANALYSIS
        print("\n" + "-"*60)
        print("2️⃣ CHECKING FOOTNOTES")
        print("-"*60)
        footnote_findings = self._check_footnotes(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(footnote_findings)} footnote issues")
        all_findings.extend(footnote_findings)
        
        # 3. PAGE TITLES
        print("\n" + "-"*60)
        print("3️⃣ CHECKING PAGE TITLES")
        print("-"*60)
        title_findings = self._check_page_titles(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(title_findings)} title issues")
        all_findings.extend(title_findings)
        
        # 4. MISSING DATA POINTS/LABELS
        print("\n" + "-"*60)
        print("4️⃣ CHECKING MISSING DATA POINTS")
        print("-"*60)
        data_point_findings = self._check_missing_data_points(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(data_point_findings)} missing data point issues")
        all_findings.extend(data_point_findings)
        
        # 5. FUND NAMES AND IDENTIFIERS
        print("\n" + "-"*60)
        print("5️⃣ CHECKING FUND CONSISTENCY")
        print("-"*60)
        fund_findings = self._check_fund_consistency(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(fund_findings)} fund consistency issues")
        all_findings.extend(fund_findings)
        
        # 6. ASSET VALUES VS BACKUP FILES
        if backup_files_data:
            print("\n" + "-"*60)
            print("6️⃣ VALIDATING ASSET VALUES AGAINST BACKUP FILES")
            print("-"*60)
            asset_findings = self._check_asset_values_vs_backup(draft_elements, backup_files_data)
            print(f"   ✅ Found {len(asset_findings)} asset validation issues")
            all_findings.extend(asset_findings)
            
            # 7. FEE PAGE VS BACKUP FILES
            print("\n" + "-"*60)
            print("7️⃣ VALIDATING FEE PAGE AGAINST BACKUP FILES")
            print("-"*60)
            fee_findings = self._check_fee_page_vs_backup(draft_elements, backup_files_data)
            print(f"   ✅ Found {len(fee_findings)} fee validation issues")
            all_findings.extend(fee_findings)
        else:
            print("\n6️⃣ ⚠️  SKIPPING ASSET VALIDATION - NO BACKUP FILES PROVIDED")
            print("7️⃣ ⚠️  SKIPPING FEE VALIDATION - NO BACKUP FILES PROVIDED")
        
        # 8. REASONABLENESS CHECKS
        print("\n" + "-"*60)
        print("8️⃣ CHECKING REASONABLENESS OF ASSETS AND FEES")
        print("-"*60)
        reasonableness_findings = self._check_reasonableness_assets_fees(draft_elements)
        print(f"   ✅ Found {len(reasonableness_findings)} asset/fee reasonableness issues")
        all_findings.extend(reasonableness_findings)
        
        print("\n" + "-"*60)
        print("9️⃣ CHECKING REASONABLENESS OF RETURNS")
        print("-"*60)
        return_findings = self._check_reasonableness_returns(draft_elements)
        print(f"   ✅ Found {len(return_findings)} return reasonableness issues")
        all_findings.extend(return_findings)
        
        # 9. EXECUTIVE SUMMARY REVIEW
        print("\n" + "-"*60)
        print("🔟 REVIEWING EXECUTIVE SUMMARY")
        print("-"*60)
        exec_findings = self._review_executive_summary(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(exec_findings)} executive summary issues")
        all_findings.extend(exec_findings)
        
        # 10. PAGE NUMBERS, TOC, BOOKMARKS
        print("\n" + "-"*60)
        print("1️⃣1️⃣ CHECKING PAGE NUMBERS AND TOC")
        print("-"*60)
        structural_findings = self._check_page_numbers_toc(draft_elements, previous_quarter_elements)
        print(f"   ✅ Found {len(structural_findings)} structural issues")
        all_findings.extend(structural_findings)
        
        print("\n" + "="*80)
        print("✅ TARGETED REVIEW COMPLETE")
        print("="*80)
        print(f"🎯 TOTAL ISSUES FOUND: {len(all_findings)}")
        
        # Log breakdown by category
        categories = {}
        for finding in all_findings:
            cat = finding.get('issue_category', 'unknown')
            categories[cat] = categories.get(cat, 0) + 1
        
        print("\n📊 ISSUES BY CATEGORY:")
        for category, count in sorted(categories.items()):
            print(f"   • {category}: {count}")
        
        # Log breakdown by severity
        severities = {}
        for finding in all_findings:
            sev = str(finding.get('severity', 'unknown'))
            severities[sev] = severities.get(sev, 0) + 1
        
        print("\n🚨 ISSUES BY SEVERITY:")
        for severity, count in sorted(severities.items()):
            print(f"   • {severity}: {count}")
        
        return all_findings
    
    def _check_missing_added_pages(self, draft_elements, previous_elements):
        """Check for missing or added pages compared to previous quarter."""
        print("   📊 Analyzing page structure...")
        findings = []
        
        draft_pages = self._group_by_page(draft_elements)
        previous_pages = self._group_by_page(previous_elements)
        
        draft_page_nums = set(draft_pages.keys())
        previous_page_nums = set(previous_pages.keys())
        
        print(f"   📄 Draft pages: {sorted(draft_page_nums)} (total: {len(draft_page_nums)})")
        print(f"   📄 Previous pages: {sorted(previous_page_nums)} (total: {len(previous_page_nums)})")
        
        # Log page contents summary
        for page_num in sorted(draft_page_nums)[:3]:  # First 3 pages
            elements = draft_pages[page_num]
            print(f"   📄 Draft Page {page_num}: {len(elements)} elements, sample: '{elements[0].content[:50]}...' if elements")
        
        # Missing pages (existed in previous, not in draft)
        missing_pages = previous_page_nums - draft_page_nums
        if missing_pages:
            print(f"   ❌ MISSING PAGES DETECTED: {sorted(missing_pages)}")
            for page_num in missing_pages:
                print(f"      🚨 Page {page_num} was in previous quarter but missing from draft")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.REMOVED,
                    element=self._create_virtual_element(page_num, f"Page {page_num} missing"),
                    issue_category="missing_page",
                    severity=Significance.CRITICAL,
                    description=f"Page {page_num} exists in previous quarter but missing in current draft"
                ))
        else:
            print("   ✅ No missing pages detected")
        
        # Added pages (new in draft, didn't exist in previous)
        added_pages = draft_page_nums - previous_page_nums
        if added_pages:
            print(f"   ➕ NEW PAGES DETECTED: {sorted(added_pages)}")
            for page_num in added_pages:
                print(f"      📄 Page {page_num} is new in draft (didn't exist in previous quarter)")
                elements_on_page = len(draft_pages[page_num])
                print(f"         Contains {elements_on_page} elements")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.ADDED,
                    element=self._get_page_element(draft_pages[page_num]),
                    issue_category="added_page",
                    severity=Significance.HIGH,
                    description=f"Page {page_num} is new in draft (didn't exist in previous quarter)"
                ))
        else:
            print("   ✅ No added pages detected")
        
        return findings
    
    def _check_footnotes(self, draft_elements, previous_elements):
        """Check for footnotes dropped, changed, or added."""
        print("   📝 Scanning for footnotes across all pages...")
        findings = []
        
        # Group by page to compare footnotes page by page
        draft_pages = self._group_by_page(draft_elements)
        previous_pages = self._group_by_page(previous_elements)
        
        common_pages = set(draft_pages.keys()) & set(previous_pages.keys())
        print(f"   📄 Comparing footnotes across {len(common_pages)} common pages: {sorted(common_pages)}")
        
        total_draft_footnotes = 0
        total_previous_footnotes = 0
        
        for page_num in sorted(common_pages):
            print(f"\n   📄 Analyzing footnotes on page {page_num}:")
            
            draft_footnotes = self._extract_footnotes(draft_pages[page_num])
            previous_footnotes = self._extract_footnotes(previous_pages[page_num])
            
            total_draft_footnotes += len(draft_footnotes)
            total_previous_footnotes += len(previous_footnotes)
            
            print(f"      📊 Page {page_num}: {len(previous_footnotes)} → {len(draft_footnotes)} footnotes")
            
            if draft_footnotes:
                print(f"      📝 Draft footnotes found:")
                for i, fn in enumerate(draft_footnotes):
                    print(f"         {i+1}. '{fn.content[:60]}...'")
            
            if previous_footnotes:
                print(f"      📝 Previous footnotes found:")
                for i, fn in enumerate(previous_footnotes):
                    print(f"         {i+1}. '{fn.content[:60]}...'")
            
            # Find footnotes that were dropped
            for prev_footnote in previous_footnotes:
                if not self._find_similar_footnote(prev_footnote, draft_footnotes):
                    print(f"      ❌ FOOTNOTE DROPPED: '{prev_footnote.content[:50]}...'")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.REMOVED,
                        element=prev_footnote,
                        issue_category="footnote_dropped",
                        severity=Significance.HIGH,
                        description=f"Footnote dropped on page {page_num}: '{prev_footnote.content[:50]}...'"
                    ))
            
            # Find footnotes that were added
            for draft_footnote in draft_footnotes:
                if not self._find_similar_footnote(draft_footnote, previous_footnotes):
                    print(f"      ➕ NEW FOOTNOTE: '{draft_footnote.content[:50]}...'")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.ADDED,
                        element=draft_footnote,
                        issue_category="footnote_added",
                        severity=Significance.MEDIUM,
                        description=f"New footnote added on page {page_num}: '{draft_footnote.content[:50]}...'"
                    ))
        
        print(f"\n   📊 FOOTNOTE SUMMARY:")
        print(f"      Previous total: {total_previous_footnotes}")
        print(f"      Draft total: {total_draft_footnotes}")
        print(f"      Net change: {total_draft_footnotes - total_previous_footnotes:+d}")
        
        if len(findings) == 0:
            print("   ✅ No footnote changes detected")
        
        return findings
    
    def _check_page_titles(self, draft_elements, previous_elements):
        """Check for page title changes."""
        print("   📄 Analyzing page titles...")
        findings = []
        
        draft_pages = self._group_by_page(draft_elements)
        previous_pages = self._group_by_page(previous_elements)
        
        common_pages = set(draft_pages.keys()) & set(previous_pages.keys())
        print(f"   📄 Checking titles on {len(common_pages)} common pages")
        
        for page_num in sorted(common_pages):
            print(f"\n   📄 Page {page_num} title analysis:")
            
            draft_title = self._extract_page_title(draft_pages[page_num])
            previous_title = self._extract_page_title(previous_pages[page_num])
            
            if draft_title:
                print(f"      📝 Draft title: '{draft_title.content}'")
            else:
                print(f"      ❌ No draft title found")
                
            if previous_title:
                print(f"      📝 Previous title: '{previous_title.content}'")
            else:
                print(f"      ❌ No previous title found")
            
            if draft_title and previous_title:
                # Check if titles are significantly different
                similarity = fuzz.ratio(draft_title.content, previous_title.content) / 100.0
                print(f"      📊 Title similarity: {similarity:.2%}")
                
                if similarity < 0.8:  # Title changed significantly
                    print(f"      🚨 SIGNIFICANT TITLE CHANGE DETECTED!")
                    print(f"         From: '{previous_title.content}'")
                    print(f"         To: '{draft_title.content}'")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.MODIFIED,
                        element=draft_title,
                        reference_element=previous_title,
                        issue_category="title_changed",
                        severity=Significance.HIGH,
                        description=f"Page {page_num} title changed from '{previous_title.content}' to '{draft_title.content}'"
                    ))
                else:
                    print(f"      ✅ Title unchanged")
            elif previous_title and not draft_title:
                print(f"      🚨 TITLE MISSING!")
                print(f"         Previous title was: '{previous_title.content}'")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.REMOVED,
                    element=self._create_virtual_element(page_num, "Missing title"),
                    issue_category="title_missing",
                    severity=Significance.HIGH,
                    description=f"Page {page_num} title missing (was '{previous_title.content}')"
                ))
            elif draft_title and not previous_title:
                print(f"      ➕ NEW TITLE ADDED: '{draft_title.content}'")
        
        return findings
    
    def _check_missing_data_points(self, draft_elements, previous_elements):
        """Check for missing data points or labels."""
        print("   💰 Extracting financial data points...")
        findings = []
        
        # Extract key financial labels/metrics from previous quarter
        previous_financial_labels = self._extract_financial_labels(previous_elements)
        draft_financial_labels = self._extract_financial_labels(draft_elements)
        
        print(f"   📊 Previous quarter financial labels: {len(previous_financial_labels)}")
        for i, label in enumerate(previous_financial_labels[:5]):  # Show first 5
            print(f"      {i+1}. '{label['label']}'")
        
        print(f"   📊 Draft financial labels: {len(draft_financial_labels)}")
        for i, label in enumerate(draft_financial_labels[:5]):  # Show first 5
            print(f"      {i+1}. '{label['label']}'")
        
        # Check for missing important financial labels
        missing_count = 0
        for prev_label in previous_financial_labels:
            if not self._find_similar_label(prev_label, draft_financial_labels):
                missing_count += 1
                print(f"   ❌ MISSING FINANCIAL DATA POINT: '{prev_label['label']}'")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.REMOVED,
                    element=prev_label['element'],
                    issue_category="missing_data_label",
                    severity=Significance.HIGH,
                    description=f"Missing financial data point: '{prev_label['label']}'"
                ))
        
        if missing_count == 0:
            print("   ✅ All financial data points found in draft")
        
        return findings
    
    def _check_fund_consistency(self, draft_elements, previous_elements):
        """Check fund names and identifiers are consistent."""
        print("   🏦 Checking fund name consistency...")
        findings = []
        
        # Extract fund identifiers from both documents
        draft_funds = self._extract_fund_identifiers(draft_elements)
        previous_funds = self._extract_fund_identifiers(previous_elements)
        
        print(f"   📊 Draft funds found: {len(draft_funds)}")
        for fund in draft_funds:
            print(f"      • '{fund['name']}'")
            
        print(f"   📊 Previous funds found: {len(previous_funds)}")
        for fund in previous_funds:
            print(f"      • '{fund['name']}'")
        
        # Check for inconsistent fund naming
        inconsistency_count = 0
        for draft_fund in draft_funds:
            similar_previous = self._find_similar_fund(draft_fund, previous_funds)
            if similar_previous and draft_fund['name'] != similar_previous['name']:
                inconsistency_count += 1
                print(f"   🚨 FUND NAME INCONSISTENCY DETECTED:")
                print(f"      Previous: '{similar_previous['name']}'")
                print(f"      Draft: '{draft_fund['name']}'")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.MODIFIED,
                    element=draft_fund['element'],
                    reference_element=similar_previous['element'],
                    issue_category="fund_name_inconsistent",
                    severity=Significance.MEDIUM,
                    description=f"Fund name inconsistency: '{similar_previous['name']}' vs '{draft_fund['name']}'"
                ))
        
        if inconsistency_count == 0:
            print("   ✅ All fund names are consistent")
        
        return findings
    
    def _check_asset_values_vs_backup(self, draft_elements, backup_data):
        """Check asset values against backup files."""
        print("   💎 Validating asset values against backup files...")
        findings = []
        
        # Extract asset values from draft
        draft_assets = self._extract_asset_values(draft_elements)
        backup_values = self._extract_backup_values(backup_data)
        
        print(f"   📊 Draft assets found: {len(draft_assets)}")
        for asset in draft_assets[:5]:  # Show first 5
            print(f"      • {asset['value']}")
            
        print(f"   📊 Backup values found: {len(backup_values)}")
        for value in backup_values[:5]:  # Show first 5
            print(f"      • {value}")
        
        unverified_count = 0
        for asset in draft_assets:
            asset_value = self._extract_numeric_value(asset['value'])
            if asset_value:
                # Look for matching value in backup files
                matches = self._find_value_in_backup(asset_value, backup_values)
                if not matches:
                    unverified_count += 1
                    print(f"   ❌ UNVERIFIED ASSET VALUE: {asset['value']} (${asset_value:,.2f})")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.MODIFIED,
                        element=asset['element'],
                        issue_category="asset_value_unverified",
                        severity=Significance.HIGH,
                        description=f"Asset value {asset['value']} not found in backup files"
                    ))
                else:
                    print(f"   ✅ Verified asset value: {asset['value']}")
        
        if unverified_count == 0:
            print("   ✅ All asset values verified against backup files")
        
        return findings
    
    def _check_fee_page_vs_backup(self, draft_elements, backup_data):
        """Check fee page against backup files."""
        print("   💳 Validating fee page against backup files...")
        findings = []
        
        # Find fee page elements
        fee_elements = self._find_fee_page_elements(draft_elements)
        if not fee_elements:
            print("   ❌ FEE PAGE NOT FOUND!")
            findings.append(self._create_finding(
                finding_type=DifferenceType.REMOVED,
                element=self._create_virtual_element(1, "Fee page not found"),
                issue_category="missing_fee_page",
                severity=Significance.CRITICAL,
                description="Fee page not found in document"
            ))
            return findings
        
        print(f"   📄 Fee page found with {len(fee_elements)} elements")
        
        # Extract fee values and validate against backup
        fee_values = self._extract_fee_values(fee_elements)
        backup_values = self._extract_backup_values(backup_data)
        
        print(f"   📊 Fee values found: {len(fee_values)}")
        for fee in fee_values:
            print(f"      • {fee['value']}")
        
        unverified_count = 0
        for fee in fee_values:
            fee_amount = self._extract_numeric_value(fee['value'])
            if fee_amount:
                matches = self._find_value_in_backup(fee_amount, backup_values)
                if not matches:
                    unverified_count += 1
                    print(f"   ❌ UNVERIFIED FEE VALUE: {fee['value']}")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.MODIFIED,
                        element=fee['element'],
                        issue_category="fee_value_unverified",
                        severity=Significance.HIGH,
                        description=f"Fee value {fee['value']} not found in backup files"
                    ))
                else:
                    print(f"   ✅ Verified fee value: {fee['value']}")
        
        if unverified_count == 0:
            print("   ✅ All fee values verified against backup files")
        
        return findings
    
    def _check_reasonableness_assets_fees(self, draft_elements):
        """Check reasonableness of assets and fees."""
        print("   🧮 Checking reasonableness of assets and fees...")
        findings = []
        
        # Extract asset and fee values
        assets = self._extract_asset_values(draft_elements)
        fees = self._extract_fee_values(draft_elements)
        
        print(f"   📊 Analyzing {len(assets)} asset values...")
        
        # Check for unreasonable asset values
        unreasonable_assets = 0
        for asset in assets:
            asset_value = self._extract_numeric_value(asset['value'])
            if asset_value:
                print(f"      💎 Asset value: {asset['value']} (${asset_value:,.2f})")
                # Flag extremely high asset values (over $1T)
                if asset_value > 1_000_000_000_000:
                    unreasonable_assets += 1
                    print(f"      🚨 UNREASONABLY HIGH ASSET VALUE: {asset['value']}")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.MODIFIED,
                        element=asset['element'],
                        issue_category="unreasonable_asset_value",
                        severity=Significance.HIGH,
                        description=f"Asset value {asset['value']} seems unreasonably high"
                    ))
        
        print(f"   📊 Analyzing {len(fees)} fee values...")
        
        # Check for unreasonable fee percentages
        unreasonable_fees = 0
        for fee in fees:
            if '%' in fee['value']:
                fee_pct = self._extract_numeric_value(fee['value'])
                if fee_pct:
                    print(f"      💳 Fee rate: {fee['value']} ({fee_pct}%)")
                    if fee_pct > 10:  # Fees over 10% are unusual
                        unreasonable_fees += 1
                        print(f"      🚨 HIGH FEE RATE: {fee['value']}")
                        findings.append(self._create_finding(
                            finding_type=DifferenceType.MODIFIED,
                            element=fee['element'],
                            issue_category="unreasonable_fee_rate",
                            severity=Significance.MEDIUM,
                            description=f"Fee rate {fee['value']} seems high - please verify"
                        ))
        
        if unreasonable_assets == 0 and unreasonable_fees == 0:
            print("   ✅ All asset and fee values appear reasonable")
        
        return findings
    
    def _check_reasonableness_returns(self, draft_elements):
        """Check reasonableness of returns."""
        print("   📈 Checking reasonableness of return percentages...")
        findings = []
        
        # Extract return percentages
        returns = self._extract_return_values(draft_elements)
        print(f"   📊 Found {len(returns)} return values to analyze")
        
        if len(returns) == 0:
            print("   ℹ️  No return percentages found in document")
            return findings
        
        unreasonable_count = 0
        high_count = 0
        
        for return_data in returns:
            if '%' in return_data['value']:
                return_pct = self._extract_numeric_value(return_data['value'])
                if return_pct:
                    print(f"   📈 Analyzing return: {return_data['value']} ({return_pct}%)")
                    
                    # Flag unreasonable returns
                    if abs(return_pct) > 100:  # Over 100% return
                        unreasonable_count += 1
                        print(f"   🚨 CRITICAL: Return of {return_data['value']} is over 100%!")
                        findings.append(self._create_finding(
                            finding_type=DifferenceType.MODIFIED,
                            element=return_data['element'],
                            issue_category="unreasonable_return",
                            severity=Significance.CRITICAL,
                            description=f"Return of {return_data['value']} seems unreasonably high - please verify"
                        ))
                    elif abs(return_pct) > 50:  # Over 50% return
                        high_count += 1
                        print(f"   ⚠️  HIGH: Return of {return_data['value']} is quite high")
                        findings.append(self._create_finding(
                            finding_type=DifferenceType.MODIFIED,
                            element=return_data['element'],
                            issue_category="high_return",
                            severity=Significance.MEDIUM,
                            description=f"Return of {return_data['value']} is quite high - please verify"
                        ))
                    else:
                        print(f"   ✅ Return {return_data['value']} appears reasonable")
        
        print(f"   📊 RETURN ANALYSIS SUMMARY:")
        print(f"      • Total returns analyzed: {len(returns)}")
        print(f"      • Unreasonable (>100%): {unreasonable_count}")
        print(f"      • High (>50%): {high_count}")
        print(f"      • Reasonable: {len(returns) - unreasonable_count - high_count}")
        
        if len(findings) == 0:
            print("   ✅ All return values appear reasonable")
        
        return findings
    
    def _review_executive_summary(self, draft_elements, previous_elements):
        """Review executive summary for data points, content, and grammar."""
        print("   📋 Reviewing executive summary...")
        findings = []
        
        # Find executive summary sections
        exec_summary_elements = self._find_executive_summary(draft_elements)
        previous_exec_elements = self._find_executive_summary(previous_elements)
        
        if not exec_summary_elements:
            print("   ❌ EXECUTIVE SUMMARY NOT FOUND!")
            findings.append(self._create_finding(
                finding_type=DifferenceType.REMOVED,
                element=self._create_virtual_element(1, "Executive summary missing"),
                issue_category="missing_executive_summary",
                severity=Significance.CRITICAL,
                description="Executive summary section not found"
            ))
            return findings
        
        print(f"   📄 Executive summary found with {len(exec_summary_elements)} elements")
        print(f"   📝 Sample content: '{exec_summary_elements[0].content[:100]}...'")
        
        # Check data points in executive summary
        exec_numbers = self._extract_financial_data(exec_summary_elements)
        print(f"   📊 Found {len(exec_numbers)} financial data points in executive summary")
        
        unreasonable_returns = 0
        for number_data in exec_numbers:
            # Basic reasonableness check for executive summary numbers
            if 'return' in number_data['context'].lower() and '%' in number_data['value']:
                return_val = self._extract_numeric_value(number_data['value'])
                if return_val and abs(return_val) > 100:
                    unreasonable_returns += 1
                    print(f"   🚨 UNREASONABLE RETURN IN EXEC SUMMARY: {number_data['value']}")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.MODIFIED,
                        element=number_data['element'],
                        issue_category="exec_summary_unreasonable_return",
                        severity=Significance.HIGH,
                        description=f"Executive summary contains unreasonable return: {number_data['value']}"
                    ))
        
        # Check for basic grammar issues (very basic check)
        grammar_issues = 0
        for element in exec_summary_elements:
            if self._has_basic_grammar_issues(element.content):
                grammar_issues += 1
                print(f"   ⚠️  Grammar issue in: '{element.content[:50]}...'")
                findings.append(self._create_finding(
                    finding_type=DifferenceType.MODIFIED,
                    element=element,
                    issue_category="exec_summary_grammar",
                    severity=Significance.LOW,
                    description="Potential grammar issue in executive summary"
                ))
        
        print(f"   📊 EXECUTIVE SUMMARY ANALYSIS:")
        print(f"      • Elements analyzed: {len(exec_summary_elements)}")
        print(f"      • Financial data points: {len(exec_numbers)}")
        print(f"      • Unreasonable returns: {unreasonable_returns}")
        print(f"      • Grammar issues: {grammar_issues}")
        
        if len(findings) == 0:
            print("   ✅ Executive summary appears clean")
        
        return findings
    
    def _check_page_numbers_toc(self, draft_elements, previous_elements):
        """Check page numbers and table of contents."""
        print("   📄 Checking page numbers and table of contents...")
        findings = []
        
        # Check for missing page numbers
        draft_pages = self._group_by_page(draft_elements)
        missing_page_numbers = 0
        
        print(f"   📊 Checking page numbers on {len(draft_pages)} pages...")
        
        for page_num, page_elements in draft_pages.items():
            if page_num > 1:  # Skip cover page
                has_page_number = any(str(page_num) in elem.content for elem in page_elements)
                if not has_page_number:
                    missing_page_numbers += 1
                    print(f"   ❌ Page {page_num} missing page number")
                    findings.append(self._create_finding(
                        finding_type=DifferenceType.REMOVED,
                        element=self._create_virtual_element(page_num, f"Page {page_num} number missing"),
                        issue_category="missing_page_number",
                        severity=Significance.MEDIUM,
                        description=f"Page {page_num} appears to be missing page number"
                    ))
                else:
                    print(f"   ✅ Page {page_num} has page number")
        
        # Check for table of contents
        toc_found = any('table of contents' in elem.content.lower() or 'contents' in elem.content.lower() 
                       for elem in draft_elements[:50])  # Check first few pages
        
        print(f"   📋 Checking for table of contents...")
        if not toc_found:
            print(f"   ❌ TABLE OF CONTENTS NOT FOUND")
            findings.append(self._create_finding(
                finding_type=DifferenceType.REMOVED,
                element=self._create_virtual_element(1, "Table of contents missing"),
                issue_category="missing_toc",
                severity=Significance.MEDIUM,
                description="Table of contents not found in document"
            ))
        else:
            print(f"   ✅ Table of contents found")
        
        print(f"   📊 STRUCTURAL ANALYSIS SUMMARY:")
        print(f"      • Pages checked: {len(draft_pages)}")
        print(f"      • Missing page numbers: {missing_page_numbers}")
        print(f"      • Table of contents: {'Found' if toc_found else 'Missing'}")
        
        return findings
    
    # Helper methods (implementations)
    def _group_by_page(self, elements):
        """Group elements by page."""
        pages = {}
        for element in elements:
            if element.page not in pages:
                pages[element.page] = []
            pages[element.page].append(element)
        return pages
    
    def _extract_footnotes(self, page_elements):
        """Extract footnotes from a page using improved logic."""
        footnotes = []
        
        if not page_elements:
            return footnotes
        
        # Get page dimensions for relative positioning
        max_y = max(elem.position.y for elem in page_elements)
        min_y = min(elem.position.y for elem in page_elements)
        page_height = max_y - min_y
        
        # Bottom 15% of page (more reliable than fixed pixel value)
        bottom_threshold = max_y - (page_height * 0.15)
        
        print(f"      🔍 Page analysis: height={page_height:.0f}, bottom_threshold={bottom_threshold:.0f}")
        
        potential_footnotes = []
        
        for element in page_elements:
            is_footnote = False
            reasons = []
            
            # Check 1: Position (bottom area of page)
            in_bottom_area = element.position.y > bottom_threshold
            if in_bottom_area:
                reasons.append("bottom-area")
            
            # Check 2: Size (smaller than average text)
            avg_height = sum(e.position.height for e in page_elements) / len(page_elements)
            is_small_text = element.position.height < (avg_height * 0.8)
            if is_small_text:
                reasons.append("small-text")
            
            # Check 3: Footnote markers
            content = element.content.strip()
            
            # Numbered footnotes: "1.", "2)", "1 ", etc.
            numbered_footnote = re.match(r'^\d{1,2}[\.\)]\s+\w', content)
            if numbered_footnote:
                reasons.append("numbered-marker")
                is_footnote = True
            
            # Asterisk footnotes: "* Text", "** Text"
            if re.match(r'^\*+\s+\w', content):
                reasons.append("asterisk-marker")
                is_footnote = True
            
            # Dagger footnotes: "† Text", "‡ Text"
            if re.match(r'^[†‡§¶#]\s+\w', content):
                reasons.append("symbol-marker")
                is_footnote = True
            
            # Check 4: Footnote-like content patterns
            footnote_patterns = [
                r'\bas of\b.*\d{4}',  # "as of December 31, 2024"
                r'\bsource[:\s]',     # "Source: ..."
                r'\bnote[:\s]',       # "Note: ..."
                r'\bsee\s+page\s+\d+', # "see page 15"
                r'\b(data|information)\s+(as\s+of|from)\b', # "data as of"
                r'\b(audited|unaudited)\b',  # audit qualifiers
                r'\b(gaap|non-gaap)\b',      # accounting standards
            ]
            
            for pattern in footnote_patterns:
                if re.search(pattern, content, re.IGNORECASE):
                    reasons.append("footnote-content")
                    break
            
            # Check 5: Exclude false positives
            false_positive_patterns = [
                r'^\d+\s*$',           # Just a number
                r'^page\s+\d+',        # Page numbers
                r'^\d{1,2}/\d{1,2}/\d{4}', # Dates
                r'^(january|february|march|april|may|june|july|august|september|october|november|december)', # Month names
                r'^(q1|q2|q3|q4)\s+\d{4}', # Quarter indicators
            ]
            
            is_false_positive = any(re.search(pattern, content, re.IGNORECASE) for pattern in false_positive_patterns)
            
            # Decision logic: Must have marker OR (bottom area + small text + footnote content)
            if numbered_footnote or re.match(r'^\*+\s+\w', content) or re.match(r'^[†‡§¶#]\s+\w', content):
                is_footnote = True
            elif in_bottom_area and is_small_text and "footnote-content" in reasons and len(content) > 10:
                is_footnote = True
            
            if is_footnote and not is_false_positive:
                potential_footnotes.append({
                    'element': element,
                    'reasons': reasons,
                    'content_preview': content[:60] + "..." if len(content) > 60 else content
                })
                print(f"      📝 Footnote candidate: '{content[:40]}...' (reasons: {', '.join(reasons)})")
            elif len(reasons) > 0:
                print(f"      ❌ Rejected: '{content[:40]}...' (reasons: {', '.join(reasons)}, false_positive: {is_false_positive})")
        
        # Final validation: Remove likely false positives based on context
        validated_footnotes = []
        for candidate in potential_footnotes:
            element = candidate['element']
            content = element.content.strip()
            
            # Skip very short content unless it has clear markers
            if len(content) < 5 and not re.match(r'^\d+[\.\)]\s+\w', content):
                print(f"      ❌ Too short: '{content}'")
                continue
            
            # Skip if it looks like a header/title (too high up)
            if element.position.y < (min_y + page_height * 0.2):
                print(f"      ❌ Too high (likely header): '{content[:30]}...'")
                continue
            
            validated_footnotes.append(element)
            print(f"      ✅ Validated footnote: '{content[:50]}...'")
        
        print(f"      📊 Found {len(validated_footnotes)} footnotes (from {len(potential_footnotes)} candidates)")
        return validated_footnotes
    
    def _extract_page_title(self, page_elements):
        """Extract main title from a page."""
        candidates = []
        for element in page_elements:
            if (element.position.y < 150 and  # Top area
                element.position.height > 12 and  # Large text
                len(element.content.strip()) > 3):  # Not just numbers
                candidates.append(element)
        
        if candidates:
            return max(candidates, key=lambda e: e.position.height)
        return None
    
    def _extract_financial_labels(self, elements):
        """Extract financial labels/metrics."""
        labels = []
        financial_keywords = ['revenue', 'income', 'profit', 'loss', 'assets', 'liabilities', 'cash', 'flow']
        
        for element in elements:
            for keyword in financial_keywords:
                if keyword in element.content.lower():
                    labels.append({'label': element.content.strip(), 'element': element})
                    break
        return labels
    
    def _extract_fund_identifiers(self, elements):
        """Extract fund names and identifiers."""
        funds = []
        for element in elements:
            # Look for fund patterns
            if re.search(r'fund|portfolio|account', element.content, re.IGNORECASE):
                funds.append({'name': element.content.strip(), 'element': element})
        return funds
    
    def _extract_asset_values(self, elements):
        """Extract asset values."""
        assets = []
        for element in elements:
            if 'asset' in element.content.lower():
                # Look for currency values in the same element
                currency_matches = self.currency_pattern.findall(element.content)
                for match in currency_matches:
                    assets.append({'value': match, 'element': element})
        return assets
    
    def _extract_fee_values(self, elements):
        """Extract fee values."""
        fees = []
        for element in elements:
            if any(keyword in element.content.lower() for keyword in ['fee', 'expense', 'cost']):
                # Look for currency or percentage values
                currency_matches = self.currency_pattern.findall(element.content)
                percentage_matches = self.percentage_pattern.findall(element.content)
                
                for match in currency_matches + percentage_matches:
                    fees.append({'value': match, 'element': element})
        return fees
    
    def _extract_return_values(self, elements):
        """Extract return percentages."""
        returns = []
        for element in elements:
            if 'return' in element.content.lower():
                percentage_matches = self.percentage_pattern.findall(element.content)
                for match in percentage_matches:
                    returns.append({'value': match, 'element': element})
        return returns
    
    def _find_fee_page_elements(self, elements):
        """Find elements on the fee page."""
        for element in elements:
            if 'fee' in element.content.lower():
                # Return all elements from this page
                return [e for e in elements if e.page == element.page]
        return []
    
    def _find_executive_summary(self, elements):
        """Find executive summary elements."""
        exec_elements = []
        for element in elements:
            if any(keyword in element.content.lower() for keyword in ['executive', 'summary', 'overview']):
                # Include elements from same page and next page
                exec_elements.extend([e for e in elements if e.page in [element.page, element.page + 1]])
                break
        return exec_elements
    
    def _extract_financial_data(self, elements):
        """Extract financial data from elements."""
        financial_data = []
        for element in elements:
            # Currency values
            currency_matches = self.currency_pattern.findall(element.content)
            for match in currency_matches:
                financial_data.append({'type': 'currency', 'value': match, 'context': element.content, 'element': element})
            
            # Percentages
            percentage_matches = self.percentage_pattern.findall(element.content)
            for match in percentage_matches:
                financial_data.append({'type': 'percentage', 'value': match, 'context': element.content, 'element': element})
        
        return financial_data
    
    def _extract_backup_values(self, backup_data):
        """Extract numerical values from backup files."""
        values = []
        for file_key, data in backup_data.items():
            if 'excel' in file_key:
                for sheet_name, rows in data.items():
                    for row in rows:
                        if isinstance(row, dict):
                            values.extend([str(v) for v in row.values() if v is not None])
        return values
    
    def _extract_numeric_value(self, value_str):
        """Extract numeric value from string like '$2.5B'."""
        cleaned = re.sub(r'[$,%]', '', value_str)
        multiplier = 1
        
        if 'B' in cleaned.upper():
            multiplier = 1_000_000_000
            cleaned = cleaned.upper().replace('B', '')
        elif 'M' in cleaned.upper():
            multiplier = 1_000_000
            cleaned = cleaned.upper().replace('M', '')
        elif 'K' in cleaned.upper():
            multiplier = 1_000
            cleaned = cleaned.upper().replace('K', '')
        
        number_match = re.search(r'\d+\.?\d*', cleaned)
        if number_match:
            return float(number_match.group()) * multiplier
        return None
    
    def _has_basic_grammar_issues(self, text):
        """Very basic grammar check."""
        # Simple checks for common issues
        issues = [
            r'\s\s+',  # Multiple spaces
            r'[a-z]\.[A-Z]',  # Missing space after period
            r'\bi\s',  # Lowercase 'i' 
        ]
        return any(re.search(pattern, text) for pattern in issues)
    
    # Helper methods for finding similarities
    def _find_similar_footnote(self, footnote, footnote_list):
        """Find similar footnote in list."""
        for fn in footnote_list:
            if fuzz.ratio(footnote.content, fn.content) > 80:
                return fn
        return None
    
    def _find_similar_label(self, label, label_list):
        """Find similar label in list."""
        for lbl in label_list:
            if fuzz.ratio(label['label'], lbl['label']) > 80:
                return lbl
        return None
    
    def _find_similar_fund(self, fund, fund_list):
        """Find similar fund in list."""
        for f in fund_list:
            if fuzz.ratio(fund['name'], f['name']) > 70:
                return f
        return None
    
    def _find_value_in_backup(self, value, backup_values):
        """Find matching value in backup."""
        for backup_val in backup_values:
            backup_num = self._extract_numeric_value(str(backup_val))
            if backup_num and abs(backup_num - value) < (value * 0.01):  # Within 1%
                return [backup_val]
        return []
    
    def _create_finding(self, finding_type, element, issue_category, severity, description, reference_element=None, details=None):
        """Create finding dictionary."""
        return {
            'type': finding_type,
            'similarity': 0.0,
            'originalElement': reference_element,
            'newElement': element,
            'issue_category': issue_category,
            'severity': severity,
            'description': description,
            'details': details or {}
        }
    
    def _create_virtual_element(self, page, content):
        """Create virtual element for missing content."""
        from models import Position
        return DocumentElement(
            id=str(uuid.uuid4()),
            content=content,
            page=page,
            position=Position(x=50, y=50, width=200, height=20),
            element_type="virtual"
        )
    
    def _get_page_element(self, page_elements):
        """Get representative element from page."""
        return page_elements[0] if page_elements else None
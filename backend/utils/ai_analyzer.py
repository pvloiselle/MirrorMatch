from openai import AsyncOpenAI
from models import DocumentDifference, AIAnalysis, VisualAnnotation, Significance, DifferenceType
from typing import List, Dict, Any
import json
import asyncio
from config import OPENAI_API_KEY, OPENAI_MODEL

client = AsyncOpenAI(api_key=OPENAI_API_KEY)

class AIDocumentAnalyzer:
    def __init__(self):
        self.significance_icons = {
            Significance.CRITICAL: "🚨",
            Significance.HIGH: "⚠️", 
            Significance.MEDIUM: "ℹ️",
            Significance.LOW: "✅"
        }
        
        self.type_categories = {
            DifferenceType.ADDED: "content",
            DifferenceType.REMOVED: "content", 
            DifferenceType.MODIFIED: "content",
            DifferenceType.MOVED: "layout"
        }
    
    async def analyze_differences(self, differences: List[Dict]) -> List[DocumentDifference]:
        """
        Analyze differences in efficient batches instead of one-by-one.
        """
        print(f"Analyzing {len(differences)} differences in efficient batches...")
        analyzed_differences = []
        
        # Process in much larger batches - 20 differences per API call
        batch_size = 20
        
        for i in range(0, len(differences), batch_size):
            batch = differences[i:i + batch_size]
            print(f"Processing batch {i//batch_size + 1}/{(len(differences) + batch_size - 1)//batch_size}")
            
            try:
                batch_results = await self._analyze_difference_batch(batch)
                analyzed_differences.extend(batch_results)
            except Exception as e:
                print(f"Batch analysis failed, falling back to individual analysis: {e}")
                # Fallback to individual analysis if batch fails
                for diff in batch:
                    analyzed_differences.append(self._create_fallback_difference(diff))
            
            # Small delay between batches to be nice to the API
            if i + batch_size < len(differences):
                await asyncio.sleep(1)
        
        return analyzed_differences
    
    async def _analyze_difference_batch(self, differences_batch: List[Dict]) -> List[DocumentDifference]:
        """
        Analyze multiple differences in a single API call for efficiency.
        """
        # Prepare batch context
        batch_context = []
        for idx, diff in enumerate(differences_batch):
            # Handle DocumentElement objects properly
            original_element = diff.get('originalElement')
            new_element = diff.get('newElement')
            
            original_text = original_element.content if original_element else ''
            new_text = new_element.content if new_element else ''
            if diff['type'] == 'removed':
                page = original_element.page if original_element else 1
            elif diff['type'] == 'added':
                page = new_element.page if new_element else 1
            else:  # modified or moved
                page = new_element.page if new_element else (original_element.page if original_element else 1)

            
            context = {
                "index": idx,
                "type": diff['type'],
                "similarity": diff.get('similarity', 0),
                "original_text": original_text,
                "new_text": new_text,
                "page": page
            }
            batch_context.append(context)
        
        prompt = f"""
You are analyzing {len(differences_batch)} financial document changes. For each change, compare the original_text vs new_text and provide specific details about what changed.

Changes to analyze:
{json.dumps(batch_context, indent=1)}

For each change, look at original_text vs new_text and explain:
- What specific words/numbers/phrases changed
- Why this change matters for financial compliance/accuracy
- Any potential business impact

Return a JSON array with EXACTLY {len(differences_batch)} objects:
[
    {{
        "significance": "critical|high|medium|low",
        "summary": "Specific change (e.g., 'Revenue changed from $2.1M to $2.3M')",
        "explanation": "Detailed explanation of what changed and why it matters",
        "category": "content|formatting|structure|data|layout",
        "businessImpact": "Specific business impact if significant",
        "technicalDetails": ["specific change 1", "specific change 2"]
    }}
]

Significance criteria:
- critical: Wrong financial figures, missing compliance language, calculation errors
- high: Important metric changes, modified risk disclosures, fee changes  
- medium: Updated descriptions, minor data corrections
- low: Typo fixes, formatting adjustments

BE SPECIFIC about what actually changed between original_text and new_text.
"""
        
        response = await client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,  # Lower temperature for more consistent JSON
            max_tokens=4000   # Ensure enough tokens for complete response
        )
        
        content = response.choices[0].message.content
        
        # Parse the batch response
        try:
            # Clean up the response content (remove any incomplete JSON)
            content = content.strip()
            if not content.endswith(']'):
                # Find the last complete JSON object
                last_complete = content.rfind('},')
                if last_complete > 0:
                    content = content[:last_complete + 1] + ']'
            
            batch_analyses = json.loads(content)

            print("\n" + "="*100)
            print(f"🔍 DETAILED AI ANALYSIS DEBUG - BATCH OF {len(differences_batch)} ITEMS")
            print("="*100)

            for i, (diff, analysis_data) in enumerate(zip(differences_batch, batch_analyses)):
                original_element = diff.get('originalElement')
                new_element = diff.get('newElement')
                
                print(f"\n📄 DIFFERENCE #{i+1}/{len(differences_batch)}:")
                print("-" * 60)
                print(f"🏷️  TYPE: {diff['type']}")
                print(f"📊 SIMILARITY: {diff.get('similarity', 'N/A')}")
                print(f"📍 PAGE: Original={original_element.page if original_element else 'None'}, New={new_element.page if new_element else 'None'}")
                
                print(f"\n📝 ORIGINAL TEXT:")
                if original_element:
                    original_text = original_element.content[:200] + "..." if len(original_element.content) > 200 else original_element.content
                    print(f"   '{original_text}'")
                else:
                    print("   [NO ORIGINAL ELEMENT]")
                
                print(f"\n📝 NEW TEXT:")
                if new_element:
                    new_text = new_element.content[:200] + "..." if len(new_element.content) > 200 else new_element.content
                    print(f"   '{new_text}'")
                else:
                    print("   [NO NEW ELEMENT]")
                
                print(f"\n🤖 AI ANALYSIS RESULT:")
                print(f"   🚨 SIGNIFICANCE: {analysis_data.get('significance', 'MISSING')}")
                print(f"   📋 SUMMARY: {analysis_data.get('summary', 'MISSING')}")
                print(f"   💡 EXPLANATION: {analysis_data.get('explanation', 'MISSING')}")
                print(f"   🏢 CATEGORY: {analysis_data.get('category', 'MISSING')}")
                print(f"   💼 BUSINESS IMPACT: {analysis_data.get('businessImpact', 'None')}")
                print(f"   🔧 TECHNICAL DETAILS: {analysis_data.get('technicalDetails', [])}")
                
                print(f"\n🔍 WHAT THE AI SAW:")
                context_sent_to_ai = {
                    "index": i,
                    "type": diff['type'],
                    "similarity": diff.get('similarity', 0),
                    "original_text": original_element.content if original_element else '',
                    "new_text": new_element.content if new_element else '',
                    "page": (original_element.page if original_element else None) or (new_element.page if new_element else 1)
                }
                print(f"   CONTEXT SENT: {context_sent_to_ai}")

            print("\n" + "="*100)
            print(f"✅ AI BATCH ANALYSIS COMPLETE - {len(differences_batch)} DIFFERENCES PROCESSED")
            print("="*100)
            
            if not isinstance(batch_analyses, list):
                raise ValueError(f"Expected list, got {type(batch_analyses)}")
            
            print(f"Successfully parsed {len(batch_analyses)} analyses (expected {len(differences_batch)})")
            
            # Handle mismatched count by padding or truncating
            if len(batch_analyses) < len(differences_batch):
                print(f"Got fewer analyses ({len(batch_analyses)}) than expected ({len(differences_batch)}), padding...")
                # Pad with default analyses
                for i in range(len(batch_analyses), len(differences_batch)):
                    batch_analyses.append({
                        "significance": "medium",
                        "summary": "Change detected",
                        "explanation": "Unable to analyze this change",
                        "category": "content",
                        "businessImpact": None,
                        "technicalDetails": []
                    })
            elif len(batch_analyses) > len(differences_batch):
                print(f"Got more analyses ({len(batch_analyses)}) than expected ({len(differences_batch)}), truncating...")
                batch_analyses = batch_analyses[:len(differences_batch)]
            
            # Convert to DocumentDifference objects
            result_differences = []
            for diff, analysis_data in zip(differences_batch, batch_analyses):
                analyzed_diff = self._create_document_difference(diff, analysis_data)
                result_differences.append(analyzed_diff)
            
            return result_differences
            
        except (json.JSONDecodeError, ValueError, KeyError) as e:
            print(f"Failed to parse batch response: {e}")
            print(f"Response content: {content[:500]}...")
            
            # Fallback to individual analysis
            result_differences = []
            for diff in differences_batch:
                fallback_diff = self._create_fallback_difference(diff)
                result_differences.append(fallback_diff)
            
            return result_differences
    
    def _create_document_difference(self, diff: Dict, analysis_data: Dict) -> DocumentDifference:
        """
        Create a DocumentDifference from raw diff and AI analysis data.
        """
        try:
            # Create AI analysis object
            ai_analysis = AIAnalysis(
                significance=Significance(analysis_data.get("significance", "medium")),
                summary=analysis_data.get("summary", "Change detected"),
                explanation=analysis_data.get("explanation", ""),
                category=analysis_data.get("category", self._get_default_category(diff)),
                businessImpact=analysis_data.get("businessImpact"),
                technicalDetails=analysis_data.get("technicalDetails", [])
            )
        except Exception as e:
            print(f"Error creating AI analysis: {e}")
            ai_analysis = self._create_fallback_analysis(diff)
        
        # Create visual annotation
        visual_annotation = VisualAnnotation(
            icon=self.significance_icons[ai_analysis.significance],
            color=self._get_significance_color(ai_analysis.significance)
        )
        
        # Convert raw difference to DocumentDifference
        return DocumentDifference(
            id=str(diff.get('id', f"diff_{hash(str(diff))}")),
            type=DifferenceType(diff['type']),
            similarity=diff['similarity'],
            originalElement=diff.get('originalElement'),
            newElement=diff.get('newElement'),
            aiAnalysis=ai_analysis,
            visualAnnotation=visual_annotation
        )
    
    def _create_fallback_difference(self, diff: Dict) -> DocumentDifference:
        """
        Create a DocumentDifference with fallback analysis when AI analysis fails.
        """
        ai_analysis = self._create_fallback_analysis(diff)
        
        visual_annotation = VisualAnnotation(
            icon=self.significance_icons[ai_analysis.significance],
            color=self._get_significance_color(ai_analysis.significance)
        )
        
        return DocumentDifference(
            id=str(diff.get('id', f"diff_{hash(str(diff))}")),
            type=DifferenceType(diff['type']),
            similarity=diff['similarity'],
            originalElement=diff.get('originalElement'),
            newElement=diff.get('newElement'),
            aiAnalysis=ai_analysis,
            visualAnnotation=visual_annotation
        )
    
    def _get_default_category(self, diff: Dict) -> str:
        """
        Get default category based on difference type.
        """
        return self.type_categories.get(DifferenceType(diff['type']), "content")
    
    def _create_fallback_analysis(self, diff: Dict) -> AIAnalysis:
        """
        Create a basic analysis when AI analysis fails.
        """
        diff_type = DifferenceType(diff['type'])
        
        # Determine significance based on type and content
        significance = Significance.MEDIUM
        if diff_type == DifferenceType.REMOVED:
            significance = Significance.HIGH
        elif diff_type == DifferenceType.ADDED:
            significance = Significance.MEDIUM
        elif diff.get('similarity', 1) < 0.3:
            significance = Significance.HIGH
        
        summary_map = {
            DifferenceType.ADDED: "New content added",
            DifferenceType.REMOVED: "Content removed", 
            DifferenceType.MODIFIED: "Content modified",
            DifferenceType.MOVED: "Content repositioned"
        }
        
        return AIAnalysis(
            significance=significance,
            summary=summary_map.get(diff_type, "Content changed"),
            explanation=f"This element was {diff_type.value} in the document",
            category=self._get_default_category(diff),
            technicalDetails=[]
        )
    
    def _get_significance_color(self, significance: Significance) -> str:
        """
        Get color code for significance level.
        """
        color_map = {
            Significance.CRITICAL: "#dc2626",  # red
            Significance.HIGH: "#ea580c",      # orange
            Significance.MEDIUM: "#2563eb",    # blue
            Significance.LOW: "#16a34a"        # green
        }
        return color_map[significance]
    
    async def generate_overall_summary(self, differences: List[DocumentDifference]) -> Dict[str, Any]:
        """
        Generate an overall summary of all changes in a single API call.
        """
        if not differences:
            return {
                "overall_summary": "No significant differences found between documents.",
                "key_insights": [],
                "risk_areas": []
            }
        
        # Prepare summary statistics
        summary_stats = {
            "total_changes": len(differences),
            "by_significance": {},
            "by_category": {},
            "by_type": {},
            "sample_changes": []
        }
        
        for diff in differences:
            # Count by significance
            sig = diff.aiAnalysis.significance.value
            summary_stats["by_significance"][sig] = summary_stats["by_significance"].get(sig, 0) + 1
            
            # Count by category
            cat = diff.aiAnalysis.category
            summary_stats["by_category"][cat] = summary_stats["by_category"].get(cat, 0) + 1
            
            # Count by type
            typ = diff.type.value
            summary_stats["by_type"][typ] = summary_stats["by_type"].get(typ, 0) + 1
        
        # Get sample of most significant changes
        critical_and_high = [d for d in differences if d.aiAnalysis.significance in [Significance.CRITICAL, Significance.HIGH]]
        sample_changes = critical_and_high[:10] if critical_and_high else differences[:10]
        
        for diff in sample_changes:
            summary_stats["sample_changes"].append({
                "summary": diff.aiAnalysis.summary,
                "significance": diff.aiAnalysis.significance.value,
                "category": diff.aiAnalysis.category
            })
        
        prompt = f"""
        Analyze this document comparison and provide executive-level insights.
        
        Document Comparison Statistics:
        {json.dumps(summary_stats, indent=2)}
        
        Provide a JSON response with:
        {{
            "overall_summary": "2-3 sentence executive summary of the changes",
            "key_insights": ["insight1", "insight2", "insight3"], // 3-5 key insights
            "risk_areas": ["risk1", "risk2"] // Only critical/high severity issues that need attention
        }}
        
        Focus on business impact and actionable insights. Be concise but informative.
        """
        
        try:
            response = await client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3
            )
            
            return json.loads(response.choices[0].message.content)
            
        except Exception as e:
            print(f"Summary generation failed: {e}")
            return self._create_fallback_summary(differences)
    
    def _create_fallback_summary(self, differences: List[DocumentDifference]) -> Dict[str, Any]:
        """
        Create fallback summary when AI generation fails.
        """
        critical_count = sum(1 for d in differences if d.aiAnalysis.significance == Significance.CRITICAL)
        high_count = sum(1 for d in differences if d.aiAnalysis.significance == Significance.HIGH)
        
        summary = f"Found {len(differences)} changes between documents."
        if critical_count > 0:
            summary += f" {critical_count} critical issues require immediate attention."
        elif high_count > 0:
            summary += f" {high_count} important changes detected."
        
        return {
            "overall_summary": summary,
            "key_insights": [
                f"Total of {len(differences)} changes identified",
                f"Most changes are {self._get_most_common_category(differences)} related"
            ],
            "risk_areas": [f"{critical_count + high_count} high-priority changes need review"] if critical_count + high_count > 0 else []
        }
    
    def _get_most_common_category(self, differences: List[DocumentDifference]) -> str:
        """
        Get the most common change category.
        """
        categories = [d.aiAnalysis.category for d in differences]
        if not categories:
            return "content"
        return max(set(categories), key=categories.count)
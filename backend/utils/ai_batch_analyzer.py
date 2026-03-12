import uuid
from typing import List, Dict, Optional
import openai
import json
import os
import asyncio
from dotenv import load_dotenv

load_dotenv()

class AIBatchAnalyzer:
    def __init__(self):
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            print("Warning: OPENAI_API_KEY not found. AI analysis will be mocked.")
            self.client = None
        else:
            self.client = openai.OpenAI(api_key=api_key)

    async def analyze_differences(self, raw_differences: List[Dict]) -> List[Dict]:
        """
        Take raw differences and use AI to analyze them, returning properly formatted differences.
        Guarantees: one formatted output per raw input, preserving per-item page/position anchors.
        """
        if not raw_differences:
            return []

        print(f"🤖 Processing {len(raw_differences)} differences with AI batch analysis...")

        if not self.client:
            # Mock AI analysis if no API key
            return self._mock_ai_analysis(raw_differences)

        # Group differences by normalized category for more efficient analysis
        categorized_diffs = self._categorize_differences(raw_differences)

        analyzed_differences: List[Dict] = []

        for category, diffs in categorized_diffs.items():
            print(f"   Analyzing {len(diffs)} {category} differences...")
            try:
                category_analyzed = await self._analyze_category_batch(category, diffs)
                # Safety: enforce one-for-one coverage
                filled = self._force_coverage(category_analyzed, diffs, category)
                analyzed_differences.extend(filled)
            except Exception as e:
                print(f"   Error analyzing {category}: {e}")
                # Fall back to basic formatting, preserving anchors
                fallback_analyzed = self._format_differences_basic(diffs)
                analyzed_differences.extend(fallback_analyzed)

        return analyzed_differences

    # -----------------------------
    # Grouping / Normalization
    # -----------------------------
    def _categorize_differences(self, differences: List[Dict]) -> Dict[str, List[Dict]]:
        """Group differences by category for more efficient batch processing"""
        categories: Dict[str, List[Dict]] = {}
        for diff in differences:
            category = self._normalize_category(diff.get('category', 'content'))
            categories.setdefault(category, []).append(diff)
        return categories

    def _normalize_category(self, category: str) -> str:
        """Normalize all categories to either 'content' or 'position'"""
        # treat structure/layout/positioning/moved as 'position'
        if str(category).lower() in ['positioning', 'layout', 'structure', 'moved', 'position']:
            return 'position'
        return 'content'

    # -----------------------------
    # Model Call per Category
    # -----------------------------
    async def _analyze_category_batch(self, category: str, differences: List[Dict]) -> List[Dict]:
        """Analyze a batch of differences in the same category (content | position)"""

        # Prepare differences for AI analysis
        context_info = self._build_context_for_ai(category, differences)

        # Create AI prompt with hard constraints to return one item per input
        prompt = self._create_batch_analysis_prompt(category, context_info, n_items=len(differences))

        # Call OpenAI API
        response = self.client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a meticulous financial document review assistant. "
                        "You must follow output formatting instructions exactly."
                    )
                },
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=1800
        )

        # Parse AI response
        ai_analysis = response.choices[0].message.content
        print(f"DEBUG: Raw AI response: {ai_analysis}")
        return self._parse_ai_response(ai_analysis, differences, category)

    def _build_context_for_ai(self, category: str, differences: List[Dict]) -> str:
        """
        Build context information for AI analysis.
        We include the expected normalized category per diff to reduce drift.
        """
        parts: List[str] = []
        for i, diff in enumerate(differences):
            draft_element = diff.get('draft_element')
            previous_element = diff.get('previous_element')

            expected_cat = self._normalize_category(diff.get('category', category))

            parts.append(f"Difference {i}:")
            parts.append(f"  Raw type: {diff.get('type')}")
            parts.append(f"  Expected category: {expected_cat}")
            if diff.get('location'):
                parts.append(f"  Location: {diff.get('location')}")
            if diff.get('comparison_context'):
                parts.append(f"  Comparison context: {diff.get('comparison_context')}")
            if diff.get('mismatch_types'):
                parts.append(f"  Mismatch types: {diff.get('mismatch_types')}")
            parts.append(f"  Issue: {diff.get('raw_difference')}")
            if draft_element is not None:
                parts.append(f"  Draft page: {getattr(draft_element, 'page', None)}")
                try:
                    parts.append(
                        f"  Draft Position: "
                        f"({draft_element.position.x:.1f}, {draft_element.position.y:.1f}, "
                        f"{draft_element.position.width:.1f}, {draft_element.position.height:.1f})"
                    )
                except Exception:
                    pass
                if getattr(draft_element, 'content', None):
                    parts.append(f"  Draft Text: '{draft_element.content}'")

            if previous_element is not None:
                parts.append(f"  Previous page: {getattr(previous_element, 'page', None)}")
                try:
                    parts.append(
                        f"  Previous Position: "
                        f"({previous_element.position.x:.1f}, {previous_element.position.y:.1f}, "
                        f"{previous_element.position.width:.1f}, {previous_element.position.height:.1f})"
                    )
                except Exception:
                    pass
                if getattr(previous_element, 'content', None):
                    parts.append(f"  Previous Text: '{previous_element.content}'")

            parts.append("")
        return "\n".join(parts)

    def _create_batch_analysis_prompt(self, category: str, context_info: str, n_items: int) -> str:
        """
        Constrain the model to produce exactly N items (0..N-1), one per input, and never skip.
        """
        example = """
[
  {
    "difference_index": 0,
    "summary": "Specific change description 0",
    "explanation": "Previous: [...] → Current: [...]. Impact: [...]",
    "business_impact": "Why it matters for readers/compliance/accuracy",
    "category": "content"
  },
  {
    "difference_index": 1,
    "summary": "Specific change description 1",
    "explanation": "Previous: [...] → Current: [...]. Impact: [...]",
    "business_impact": "Why it matters",
    "category": "position"
  }
]
""".strip()

        return f"""
Analyze these **{category}** differences and return one JSON object per input difference (0-based).

There are N = {n_items} differences. You MUST return an array of EXACTLY {n_items} objects.
- Objects are ordered by input index (0..{n_items - 1}) and include the field "difference_index".
- Do NOT skip any index. If you cannot analyze one, still output an object with a neutral summary like "Analysis pending".
- Allowed category values: "content" or "position". Prefer the provided "Expected category" when applicable.
- If a difference provides "Comparison context" (e.g., aa_vs_returns), describe it using that context (e.g., "AA vs Returns") and avoid "Previous/Current" phrasing.

Context:
{context_info}

Return ONLY a JSON array, no prose. Example format (note: example length is illustrative, your array MUST have exactly {n_items} objects):
{example}
""".strip()

    # -----------------------------
    # Parsing & Coverage Enforcement
    # -----------------------------
    def _parse_ai_response(
        self,
        ai_response: str,
        original_differences: List[Dict],
        default_category: str
    ) -> List[Dict]:
        """Parse AI response and format as proper difference objects (may be partial)."""
        try:
            cleaned = self._extract_json_from_response(ai_response)
            ai_analyses = json.loads(cleaned)
            if not isinstance(ai_analyses, list):
                print(f"Expected list but got {type(ai_analyses)}, using fallback basic formatting")
                return self._format_differences_basic(original_differences)

            formatted: List[Dict] = []
            for analysis in ai_analyses:
                if not isinstance(analysis, dict):
                    continue
                diff_index = analysis.get('difference_index')
                if isinstance(diff_index, int) and 0 <= diff_index < len(original_differences):
                    original = original_differences[diff_index]
                    # Normalize category with a fallback to the original/expected
                    ai_cat = self._normalize_category(analysis.get('category', 'content'))
                    expected_cat = self._normalize_category(original.get('category', default_category))
                    final_cat = ai_cat if ai_cat in ('content', 'position') else expected_cat

                    formatted.append(
                        self._make_formatted_diff(
                            original_diff=original,
                            ai_fields={
                                "summary": analysis.get('summary', 'Difference detected'),
                                "explanation": analysis.get('explanation', 'Analysis pending'),
                                "businessImpact": analysis.get('business_impact'),
                                "technicalDetails": analysis.get('technical_details', []),
                                "category": final_cat,
                            }
                        )
                    )
            return formatted

        except json.JSONDecodeError:
            print("Failed to parse AI response as JSON, using fallback basic formatting")
            return self._format_differences_basic(original_differences)

    def _force_coverage(self, parsed: List[Dict], originals: List[Dict], category_hint: str) -> List[Dict]:
        """
        Ensure we return one formatted difference per original.
        If the parsed list is missing some indices, we synthesize those using basic formatting.
        """
        n = len(originals)
        by_id: Dict[str, Dict] = {}
        # Build map by original difference identity so we can check coverage
        # We use index scan instead of ID, but keep ID check defensively.
        # Collect parsed by (original id if present) or by index via a side-channel.
        # Here we just reconstruct coverage by scanning parsed and matching the element content where possible.

        # Build a list sized n with None
        out: List[Optional[Dict]] = [None] * n

        # Index parsed by a heuristic: try to read "technicalDetails" or "explanation" for "Difference {i}"
        # But simpler (and reliable): while building parsed we preserved order? Not guaranteed.
        # So we cannot infer their original index here. Let's add a tiny marker at build-time:
        # We'll store a temp key "__from_original_index" when we create formatted items.
        for item in parsed:
            idx = item.get("__from_original_index")
            if isinstance(idx, int) and 0 <= idx < n:
                out[idx] = item

        # If __from_original_index isn't present (e.g., older parsed), try to align by content length and type
        # but to keep it robust, we just place them in first available None slots in order.
        if any(o is None for o in out):
            for item in parsed:
                if item.get("__from_original_index") is None:
                    for i in range(n):
                        if out[i] is None:
                            out[i] = item
                            break

        # Fill any remaining gaps with basic formatting
        missing = [i for i, v in enumerate(out) if v is None]
        if missing:
            print(f"⚠️ Model under-returned: missing {len(missing)} of {n} indices ({missing}). Backfilling.")
            basic = self._format_differences_basic([originals[i] for i in missing])
            # Stamp indexes into the backfilled ones for debugging
            for i, bf in zip(missing, basic):
                bf["__from_original_index"] = i
                out[i] = bf

        # Remove helper keys before returning
        result: List[Dict] = []
        for i, item in enumerate(out):
            assert item is not None  # guaranteed by fill
            if "__from_original_index" in item:
                item = dict(item)
                item.pop("__from_original_index", None)
            result.append(item)

        return result

    # -----------------------------
    # Builders / Fallbacks
    # -----------------------------
    def _make_formatted_diff(self, original_diff: Dict, ai_fields: Dict) -> Dict:
        """
        Merge original anchors (previous/draft elements) with AI fields and our normalized mapping.
        Adds a temp '__from_original_index' to help coverage enforcement.
        """
        if original_diff.get("comparison_context") == "aa_vs_returns":
            ai_fields = dict(ai_fields or {})
            ai_fields["summary"] = "AA vs Returns mismatch"
            ai_fields["explanation"] = original_diff.get("raw_difference", "AA vs Returns mismatch")
        elif original_diff.get("comparison_context") == "manager_vs_returns":
            ai_fields = dict(ai_fields or {})
            ai_fields["summary"] = "Manager vs Returns rank mismatch"
            ai_fields["explanation"] = original_diff.get("raw_difference", "Manager vs Returns rank mismatch")

        formatted = {
            "id": str(uuid.uuid4()),
            "type": self._map_difference_type(original_diff.get('type')),
            "similarity": self._calculate_similarity(original_diff),
            "originalElement": self._element_to_dict(original_diff.get('previous_element')),
            "newElement": self._element_to_dict(original_diff.get('draft_element')),
            "aiAnalysis": {
                "summary": ai_fields.get("summary", "Difference detected"),
                "explanation": ai_fields.get("explanation", "Analysis pending"),
                "category": self._normalize_category(ai_fields.get("category", original_diff.get("category", "content"))),
                "businessImpact": ai_fields.get("businessImpact"),
                "technicalDetails": ai_fields.get("technicalDetails", []),
            },
            "visualAnnotation": {
                "icon": self._get_icon_for_category(
                    self._normalize_category(ai_fields.get("category", original_diff.get("category", "content")))
                ),
                "color": self._get_color_for_category(
                    self._normalize_category(ai_fields.get("category", original_diff.get("category", "content")))
                )
            }
        }
        # Capture original index if present in raw diff for coverage stitching
        # (Some pipelines stash 'index' or similar. If not present, caller may set it later.)
        if "index" in original_diff and isinstance(original_diff["index"], int):
            formatted["__from_original_index"] = original_diff["index"]
        return formatted

    def _format_differences_basic(self, differences: List[Dict]) -> List[Dict]:
        """Basic formatting fallback: preserves anchors and maps category properly."""
        formatted = []
        for idx, diff in enumerate(differences):
            category = self._normalize_category(diff.get('category', 'content'))
            formatted_diff = {
                "id": str(uuid.uuid4()),
                "type": self._map_difference_type(diff.get('type')),
                "similarity": self._calculate_similarity(diff),
                "originalElement": self._element_to_dict(diff.get('previous_element')),
                "newElement": self._element_to_dict(diff.get('draft_element')),
                "aiAnalysis": {
                    "summary": diff.get('raw_difference', 'Difference detected'),
                    "explanation": diff.get('raw_difference', 'Difference detected'),
                    "category": category,
                    "businessImpact": "Review recommended",
                    "technicalDetails": [diff.get('raw_difference', '')]
                },
                "visualAnnotation": {
                    "icon": self._get_icon_for_category(category),
                    "color": self._get_color_for_category(category)
                },
                "__from_original_index": diff.get("index", None if idx is None else idx),
            }
            formatted.append(formatted_diff)
        return formatted

    # -----------------------------
    # JSON Helpers
    # -----------------------------
    def _extract_json_from_response(self, response: str) -> str:
        """Extract JSON from AI response, handling markdown code blocks and extra text"""
        if "```json" in response:
            start = response.find("```json") + 7
            end = response.find("```", start)
            if end != -1:
                response = response[start:end].strip()
        elif "```" in response:
            start = response.find("```") + 3
            end = response.find("```", start)
            if end != -1:
                response = response[start:end].strip()

        # Trim
        response = response.strip()

        # Prefer array
        a_start = response.find('[')
        a_end = response.rfind(']')
        if a_start != -1 and a_end != -1 and a_end > a_start:
            candidate = response[a_start:a_end+1]
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                pass

        # Fallback object
        o_start = response.find('{')
        o_end = response.rfind('}')
        if o_start != -1 and o_end != -1 and o_end > o_start:
            candidate = response[o_start:o_end+1]
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                pass

        # Give up, return raw (caller will fallback)
        return response

    # -----------------------------
    # Mock / Mapping / Utilities
    # -----------------------------
    def _mock_ai_analysis(self, raw_differences: List[Dict]) -> List[Dict]:
        """Mock AI analysis when no API key is available; one-for-one output."""
        formatted_differences: List[Dict] = []
        for idx, diff in enumerate(raw_differences):
            category = self._normalize_category(diff.get('category', 'content'))
            formatted_diff = {
                "id": str(uuid.uuid4()),
                "type": self._map_difference_type(diff.get('type')),
                "similarity": self._calculate_similarity(diff),
                "originalElement": self._element_to_dict(diff.get('previous_element')),
                "newElement": self._element_to_dict(diff.get('draft_element')),
                "aiAnalysis": {
                    "summary": f"Mock Analysis: {diff.get('type', 'difference')} detected",
                    "explanation": f"Mock analysis of {diff.get('raw_difference', 'difference')}",
                    "category": category,
                    "businessImpact": "Mock business impact analysis",
                    "technicalDetails": [diff.get('raw_difference', '')]
                },
                "visualAnnotation": {
                    "icon": self._get_icon_for_category(category),
                    "color": self._get_color_for_category(category)
                },
                "__from_original_index": diff.get("index", idx),
            }
            formatted_differences.append(formatted_diff)
        # Strip helper key before returning
        for item in formatted_differences:
            item.pop("__from_original_index", None)
        return formatted_differences

    def _map_difference_type(self, raw_type: str) -> str:
        """Map raw difference types to valid enum values"""
        type_mapping = {
            'content_mismatch': 'modified',
            'positioning_inconsistency': 'moved',
            'quarter_progression_error': 'modified',
            'structure_mismatch': 'modified',
            'added_content': 'added',
            'removed_content': 'removed'
        }
        return type_mapping.get(raw_type, 'modified')

    def _calculate_similarity(self, diff: Dict) -> float:
        """Calculate similarity score based on difference type"""
        category = self._normalize_category(diff.get('category', 'content'))
        if category == 'position':
            return 0.8  # High similarity, just moved
        else:  # content
            return 0.3  # Low similarity, content changed

    def _element_to_dict(self, element):
        """Convert element (pydantic-like object) to a plain dict for the frontend."""
        if not element:
            return None
        return {
            "id": getattr(element, "id", None),
            "content": getattr(element, "content", None),
            "page": getattr(element, "page", None),
            "position": (
                {
                    "x": getattr(getattr(element, "position", None), "x", None),
                    "y": getattr(getattr(element, "position", None), "y", None),
                    "width": getattr(getattr(element, "position", None), "width", None),
                    "height": getattr(getattr(element, "position", None), "height", None),
                } if getattr(element, "position", None) is not None else None
            ),
            "element_type": getattr(element, "element_type", None),
        }

    def _get_icon_for_category(self, category: str) -> str:
        """Get appropriate icon based on category"""
        icons = {
            "content": "📝",
            "position": "📐"
        }
        return icons.get(category, "📝")

    def _get_color_for_category(self, category: str) -> str:
        """Get color based on category"""
        colors = {
            "content": "#dc2626",    # red for content changes
            "position": "#2563eb"    # blue for position changes
        }
        return colors.get(category, "#dc2626")

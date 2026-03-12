from typing import List, Tuple, Dict
from models import DocumentElement, DocumentDifference, DifferenceType, Position
import difflib
from fuzzywuzzy import fuzz
import uuid

class DocumentDiffer:
    def __init__(self, position_tolerance: float = 0.1):
        self.position_tolerance = position_tolerance
    
    def find_differences(self, doc1_elements: List[DocumentElement], 
                        doc2_elements: List[DocumentElement]) -> List[Dict]:
        """Find differences between two documents"""
        differences = []
        
        # Find exact matches
        exact_matches = self._find_exact_matches(doc1_elements, doc2_elements)
        
        # Find similar elements (same position, different content)
        similar_matches = self._find_similar_elements(doc1_elements, doc2_elements, exact_matches)
        # print("Similar_matches:")
        # print(similar_matches[0])
        
        # Find moved elements
        moved_elements = self._find_moved_elements(doc1_elements, doc2_elements, exact_matches)
        
        # Find added/removed elements
        added_elements = self._find_added_elements(doc1_elements, doc2_elements, exact_matches, similar_matches)
        removed_elements = self._find_removed_elements(doc1_elements, doc2_elements, exact_matches, similar_matches)
        
        differences.extend(exact_matches)
        differences.extend(similar_matches)
        differences.extend(moved_elements)
        differences.extend(added_elements)
        differences.extend(removed_elements)
        
        return differences
    
    def _find_exact_matches(self, doc1: List[DocumentElement], 
                           doc2: List[DocumentElement]) -> List[Dict]:
        """Find elements that are identical"""
        matches = []
        
        for el1 in doc1:
            for el2 in doc2:
                if (self._is_same_position(el1.position, el2.position) and 
                    el1.content == el2.content):
                    matches.append({
                        'type': DifferenceType.IDENTICAL,
                        'similarity': 1.0,
                        'originalElement': el1,
                        'newElement': el2
                    })
                    break
        
        return matches
    
    def _find_similar_elements(self, doc1: List[DocumentElement], 
                              doc2: List[DocumentElement], 
                              exact_matches: List[Dict]) -> List[Dict]:
        """Find elements in same position but different content"""
        similar = []
        matched_ids = {match['originalElement'].id for match in exact_matches}
        matched_ids.update({match['newElement'].id for match in exact_matches})
        
        for el1 in doc1:
            if el1.id in matched_ids:
                continue
                
            for el2 in doc2:
                if el2.id in matched_ids:
                    continue
                    
                if self._is_same_position(el1.position, el2.position):
                    similarity = fuzz.ratio(el1.content, el2.content) / 100.0
                    if similarity > 0.3:  # Threshold for similarity
                        similar.append({
                            'type': DifferenceType.MODIFIED,
                            'similarity': similarity,
                            'originalElement': el1,
                            'newElement': el2
                        })
                        matched_ids.add(el1.id)
                        matched_ids.add(el2.id)
                        break
        
        return similar
    
    def _find_moved_elements(self, doc1: List[DocumentElement], 
                            doc2: List[DocumentElement], 
                            exact_matches: List[Dict]) -> List[Dict]:
        """Find elements that moved position but kept content"""
        moved = []
        matched_ids = {match['originalElement'].id for match in exact_matches}
        matched_ids.update({match['newElement'].id for match in exact_matches})
        
        for el1 in doc1:
            if el1.id in matched_ids:
                continue
                
            for el2 in doc2:
                if el2.id in matched_ids:
                    continue
                    
                if (el1.content == el2.content and 
                    not self._is_same_position(el1.position, el2.position)):
                    moved.append({
                        'type': DifferenceType.MOVED,
                        'similarity': 1.0,
                        'originalElement': el1,
                        'newElement': el2
                    })
                    matched_ids.add(el1.id)
                    matched_ids.add(el2.id)
                    break
        
        return moved
    
    def _find_added_elements(self, doc1: List[DocumentElement], 
                            doc2: List[DocumentElement], 
                            exact_matches: List[Dict], 
                            similar_matches: List[Dict]) -> List[Dict]:
        """Find elements that were added in doc2"""
        matched_ids = {match['newElement'].id for match in exact_matches}
        matched_ids.update({match['newElement'].id for match in similar_matches})
        
        added = []
        for el2 in doc2:
            if el2.id not in matched_ids:
                added.append({
                    'type': DifferenceType.ADDED,
                    'similarity': 0.0,
                    'originalElement': None,
                    'newElement': el2
                })
        
        return added
    
    def _find_removed_elements(self, doc1: List[DocumentElement], 
                              doc2: List[DocumentElement], 
                              exact_matches: List[Dict], 
                              similar_matches: List[Dict]) -> List[Dict]:
        """Find elements that were removed from doc1"""
        matched_ids = {match['originalElement'].id for match in exact_matches}
        matched_ids.update({match['originalElement'].id for match in similar_matches})
        
        removed = []
        for el1 in doc1:
            if el1.id not in matched_ids:
                removed.append({
                    'type': DifferenceType.REMOVED,
                    'similarity': 0.0,
                    'originalElement': el1,
                    'newElement': None
                })
        
        return removed
    
    def _is_same_position(self, pos1: Position, pos2: Position) -> bool:
        """Check if two positions are similar within tolerance"""
        x_diff = abs(pos1.x - pos2.x) / max(pos1.width, pos2.width, 1)
        y_diff = abs(pos1.y - pos2.y) / max(pos1.height, pos2.height, 1)
        
        return x_diff < self.position_tolerance and y_diff < self.position_tolerance


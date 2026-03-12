from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from enum import Enum
import uuid

class DifferenceType(str, Enum):
    IDENTICAL = "identical"
    MODIFIED = "modified"
    ADDED = "added"
    REMOVED = "removed"
    MOVED = "moved"

class Significance(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

class Position(BaseModel):
    x: float
    y: float
    width: float
    height: float

class DocumentElement(BaseModel):
    id: str
    content: str
    page: int
    position: Position
    element_type: str = "text"  # text, image, table, etc.

class AIAnalysis(BaseModel):
    summary: str
    explanation: str
    category: str  # content, formatting, structure, data, layout
    businessImpact: Optional[str] = None
    technicalDetails: List[str] = []

    class Config:
        # Allow both snake_case and camelCase field names
        alias_generator = lambda field_name: ''.join(word.capitalize() if i > 0 else word for i, word in enumerate(field_name.split('_')))
        populate_by_name = True

class VisualAnnotation(BaseModel):
    icon: str
    color: str = "#fbbf24"  # default yellow

class DocumentDifference(BaseModel):
    id: str
    type: DifferenceType
    similarity: float
    originalElement: Optional[DocumentElement] = None
    newElement: Optional[DocumentElement] = None
    aiAnalysis: AIAnalysis
    visualAnnotation: Optional[VisualAnnotation] = None

    class Config:
        alias_generator = lambda field_name: ''.join(word.capitalize() if i > 0 else word for i, word in enumerate(field_name.split('_')))
        populate_by_name = True

class DocumentComparisonResult(BaseModel):
    differences: List[DocumentDifference]
    overallSummary: str
    keyInsights: List[str]
    riskAreas: List[str]
    processingTime: float
    confidenceScore: float

    class Config:
        alias_generator = lambda field_name: ''.join(word.capitalize() if i > 0 else word for i, word in enumerate(field_name.split('_')))
        populate_by_name = True

# Legacy models for backward compatibility
class PageComparisonResult(BaseModel):
    page_doc1: Optional[int]
    page_doc2: Optional[int]
    similarity: float
    classification: str
    explanation: str

class PageReviewResult(BaseModel):
    page_num: int
    status: str
    comments: List[str]
    match_type: str
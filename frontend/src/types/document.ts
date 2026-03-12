// Core types matching the Python backend models

export interface PageDimensionsMap {
  [page: number]: { width: number; height: number };
}

export enum DifferenceType {
  IDENTICAL = "identical",
  MODIFIED = "modified", 
  ADDED = "added",
  REMOVED = "removed",
  MOVED = "moved"
}

export enum Significance {
  CRITICAL = "critical",
  HIGH = "high",
  MEDIUM = "medium", 
  LOW = "low"
}

export interface Position {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface DocumentElement {
  id: string;
  content: string;
  page: number;
  position: Position;
  element_type?: string;
}

export interface AIAnalysis {
  significance: Significance;
  summary: string;
  explanation: string;
  category: string; // content, formatting, structure, data, layout
  businessImpact?: string;
  technicalDetails: string[];
}

export interface VisualAnnotation {
  icon: string;
  color?: string;
}

export interface DocumentDifference {
  id: string;
  type: DifferenceType;
  similarity: number;
  originalElement?: DocumentElement;
  newElement?: DocumentElement;
  draft_element?: DocumentElement | null;
  previous_element?: DocumentElement | null;
  aiAnalysis: AIAnalysis;
  visualAnnotation?: VisualAnnotation;
}

export interface DocumentComparisonResult {
  differences: DocumentDifference[];
  overallSummary: string;
  keyInsights: string[];
  riskAreas: string[];
  processingTime: number;
  confidenceScore: number;
  pageDimensions?: PageDimensionsMap;
}

// Add review mode to PdfViewer side options
export type PdfViewerSide = "left" | "right" | "review";

export interface PageComparisonResult {
  page_doc1?: number;
  page_doc2?: number;
  similarity: number;
  classification: string;
  explanation: string;
}

export interface PageReviewResult {
  page_num: number;
  status: string;
  comments: string[];
  match_type: string;
}

// Helper type for API responses
export interface APIError {
  detail: string;
  status_code?: number;
}
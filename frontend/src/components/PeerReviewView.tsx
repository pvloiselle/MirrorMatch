import React, { useState, useEffect, useCallback, useRef } from "react";
import PdfViewer, { type PdfViewerHandle } from "./PdfViewer";
// switched: use IssuesPanel so positional/layout diffs appear in the sidebar
import IssuesPanel, { IssuesPanelHandle } from "./IssuesPanel";
import { DocumentComparisonResult, DocumentDifference } from "../types/document";
import "react-pdf/dist/esm/Page/TextLayer.css";
import "react-pdf/dist/esm/Page/AnnotationLayer.css";

interface PeerReviewViewProps {
  result: DocumentComparisonResult;
  draftFile: File;
  referenceFiles: File[];
  onBack: () => void;
}

const PeerReviewView: React.FC<PeerReviewViewProps> = ({
  result,
  draftFile,
  referenceFiles,
  onBack,
}) => {
  const [selectedHighlight, setSelectedHighlight] =
    useState<DocumentDifference | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [draftUrl, setDraftUrl] = useState<string>("");
  const [scale, setScale] = useState(1);

  // Two-way hover/selection sync with viewer + sidebar
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const SIDEBAR_WIDTH = 384; // w-96
  const pdfRef = useRef<PdfViewerHandle | null>(null);
  const issuesPanelRef = useRef<IssuesPanelHandle | null>(null);

  // Create object URL for the draft document
  useEffect(() => {
    const url = URL.createObjectURL(draftFile);
    setDraftUrl(url);
    return () => URL.revokeObjectURL(url);
    // re-create only when the actual file changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftFile]);

  // Selection coming from the sidebar
  const handleHighlightSelect = (difference: DocumentDifference) => {
    setSelectedHighlight(difference);
    setSelectedId(difference.id);

    const page =
      difference.originalElement?.page ?? difference.newElement?.page ?? 1;
    setCurrentPage(page);

    pdfRef.current?.goToPage(page);
    pdfRef.current?.scrollToDifference(difference.id, { flash: true });
  };

  // Page change (e.g., via pager or clicking list item)
  const handlePageChange = (page: number) => {
    setCurrentPage(page);
    // optional: keep selection when changing page programmatically
    // setSelectedHighlight(null);
    // setSelectedId(null);
  };

  const handleScaleChange = (newScale: number) => setScale(newScale);

  // Hover from sidebar → viewer
  const handlePanelHoverStart = useCallback((difference: DocumentDifference) => {
    setHoveredId(difference.id);
    pdfRef.current?.scrollToDifference(difference.id, { flash: false });
  }, []);
  const handlePanelHoverEnd = useCallback(() => {
    setHoveredId(null);
  }, []);

  // Click/hover inside PDF viewer → sidebar
  const handleViewerHighlightClick = useCallback(
    (diffId: string, page?: number) => {
      const difference = result.differences.find((d) => d.id === diffId);
      if (difference) {
        setSelectedHighlight(difference);
        setSelectedId(diffId);
        if (typeof page === "number") setCurrentPage(page);
      }
    },
    [result.differences]
  );
  const handleViewerHighlightHover = useCallback((diffId: string | null) => {
    setHoveredId(diffId);
  }, []);

  // --- Wrappers to match PdfViewer's expected prop types ---
  const handleViewerHighlightClickWrapper = useCallback(
    (difference: DocumentDifference) => {
      if (difference) {
        // Treat a click in the viewer as a selection in the sidebar
        handleHighlightSelect(difference);
      }
    },
    []
  );

  const handleViewerHighlightHoverWrapper = useCallback(
    (difference: DocumentDifference | null) => {
      const id = difference ? difference.id : null;
      setHoveredId(id);
      if (id) issuesPanelRef.current?.scrollToItem(id);
    },
    []
  );

  // --- Stats for header (unchanged logic) ---
  const highlightableCount = result.differences.filter((d) => {
    const el = d.newElement || d.originalElement;
    return el?.content && el.content.trim().length > 0 && el.content.trim().length < 200;
  }).length;

  const sidebarOnlyCount = result.differences.filter((d) => {
    const el = d.newElement || d.originalElement;
    return !el?.content || el.content.trim().length === 0 || el.content.trim().length >= 200;
  }).length;

  const categorizedFindings = {
    critical: result.differences.filter(
      (d) => d.aiAnalysis.significance === "critical"
    ),
    high: result.differences.filter((d) => d.aiAnalysis.significance === "high"),
    medium: result.differences.filter(
      (d) => d.aiAnalysis.significance === "medium"
    ),
    low: result.differences.filter((d) => d.aiAnalysis.significance === "low"),
  };

  return (
    <div className="h-screen flex bg-gray-50 overflow-hidden">
      {/* Left Sidebar */}
      <div className="w-96 bg-white border-r border-gray-200 flex flex-col">
        <div className="p-4 border-b border-gray-200">
          <div className="flex items-center justify-between mb-4">
            <h1 className="text-lg font-semibold text-gray-900">Peer Review</h1>
            <button onClick={onBack} className="text-sm text-gray-600 hover:text-gray-900">
              ← Back
            </button>
          </div>

          <div className="text-sm text-gray-600">
            <div className="mb-2">
              <strong>Document:</strong> {draftFile.name}
            </div>
            <div className="mb-2">
              <strong>References:</strong>{" "}
              {referenceFiles.map((f) => f.name).join(", ")}
            </div>
            <div>
              <strong>Issues Found:</strong> {result.differences.length}
              <div className="text-xs text-gray-500 mt-1">
                {highlightableCount} highlightable, {sidebarOnlyCount} structural
              </div>
            </div>
          </div>
        </div>

        {/* ONE list: content + position/layout, with search + hover/selection sync */}
        <IssuesPanel
          ref={issuesPanelRef}
          items={result.differences}
          selectedId={selectedId}
          hoveredId={hoveredId}
          onSelect={handleHighlightSelect}
          onPageChange={handlePageChange}
          onHoverStart={handlePanelHoverStart}
          onHoverEnd={handlePanelHoverEnd}
          title="Review Summary"
        />
      </div>

      {/* Main Content - Document Viewer */}
      <div className="flex-1 flex flex-col h-full overflow-hidden">
        {/* Header */}
        <div className="bg-white border-b border-gray-200 px-6 py-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-4">
              <h2 className="font-medium text-gray-900">Reviewing: {draftFile.name}</h2>
              <span className="text-sm text-gray-500">Page {currentPage}</span>
            </div>

            <div className="flex items-center space-x-4">
              <div className="flex items-center space-x-3 text-sm">
                <span className="text-xs text-gray-500">
                  {highlightableCount} text highlights • {sidebarOnlyCount} structural issues
                </span>
                {categorizedFindings.critical.length > 0 && (
                  <span className="flex items-center space-x-1">
                    <div className="w-3 h-3 bg-red-500 rounded-full" />
                    <span>{categorizedFindings.critical.length} Critical</span>
                  </span>
                )}
                {categorizedFindings.high.length > 0 && (
                  <span className="flex items-center space-x-1">
                    <div className="w-3 h-3 bg-orange-500 rounded-full" />
                    <span>{categorizedFindings.high.length} High</span>
                  </span>
                )}
                {categorizedFindings.medium.length > 0 && (
                  <span className="flex items-center space-x-1">
                    <div className="w-3 h-3 bg-blue-500 rounded-full" />
                    <span>{categorizedFindings.medium.length} Medium</span>
                  </span>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* PDF Viewer */}
        <div className="flex-1 min-h-0 relative">
          {draftUrl && (
            <PdfViewer
              ref={pdfRef}
              side="review"
              fileUrl={draftUrl}
              pageNumber={currentPage}
              onScaleChange={handleScaleChange}
              differences={result.differences}
              selectedDifference={selectedHighlight}
              selectedId={selectedId}
              hoveredId={hoveredId}
              onHighlightClick={handleViewerHighlightClickWrapper}
              onHighlightHover={handleViewerHighlightHoverWrapper}
              reviewMode={true}
              sidebarWidth={SIDEBAR_WIDTH}
            />
          )}
        </div>

        {/* Bottom drawer for the currently selected highlight */}
        {selectedHighlight && (
          <div className="bg-white border-t border-gray-200 p-4 max-h-48 overflow-y-auto">
            <div className="flex items-start space-x-3">
              <div
                className={`w-4 h-4 rounded-full mt-1 ${
                  selectedHighlight.aiAnalysis.significance === "critical"
                    ? "bg-red-500"
                    : selectedHighlight.aiAnalysis.significance === "high"
                    ? "bg-orange-500"
                    : selectedHighlight.aiAnalysis.significance === "medium"
                    ? "bg-blue-500"
                    : "bg-green-500"
                }`}
              />
              <div className="flex-1">
                <h3 className="font-medium text-gray-900 mb-1">
                  {selectedHighlight.aiAnalysis.summary}
                </h3>
                <p className="text-sm text-gray-600 mb-2">
                  {selectedHighlight.aiAnalysis.explanation}
                </p>

                {selectedHighlight.aiAnalysis.businessImpact && (
                  <div className="bg-blue-50 border border-blue-200 rounded-md p-2 mt-2">
                    <h4 className="text-xs font-medium text-blue-900 mb-1">
                      Business Impact
                    </h4>
                    <p className="text-xs text-blue-800">
                      {selectedHighlight.aiAnalysis.businessImpact}
                    </p>
                  </div>
                )}

                <div className="flex items-center space-x-4 mt-2 text-xs text-gray-500">
                  <span>
                    Page{" "}
                    {selectedHighlight.originalElement?.page ??
                      selectedHighlight.newElement?.page}
                  </span>
                  <span className="capitalize">
                    {selectedHighlight.aiAnalysis.category}
                  </span>
                  <span className="capitalize">
                    {selectedHighlight.aiAnalysis.significance} Priority
                  </span>
                </div>
              </div>

              <button
                onClick={() => {
                  setSelectedHighlight(null);
                  setSelectedId(null);
                }}
                className="text-gray-400 hover:text-gray-600"
              >
                ✕
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default PeerReviewView;


import { Document, Page, pdfjs } from "react-pdf";
import { DocumentDifference } from "../types/document";
import React, {
  useEffect,
  useRef,
  useState,
  useCallback,
  forwardRef,
  useImperativeHandle,
} from "react";
import LoadingSpinner from "./LoadingSpinner";
// Set up PDF.js worker source for react-pdf
// Use the UMD worker from a CDN to avoid module/classic worker mismatches
// which can cause "Unexpected token 'export'" when a module worker (.mjs)
// is loaded as a classic worker. This is a reliable quick-fix.
// Use the pdfjs-dist worker version that matches react-pdf's bundled API (3.11.174)
pdfjs.GlobalWorkerOptions.workerSrc =
  "https://unpkg.com/pdfjs-dist@3.11.174/build/pdf.worker.min.js";

export type PdfViewerHandle = {
  goToPage: (page: number) => void;
  scrollToDifference: (id: string, opts?: { flash?: boolean }) => void;
};

const HL_DEBUG = true; // flip to false to silence logs

export interface PdfViewerProps {
  fileUrl: string;
  pageNumber: number;
  scale?: number;
  differences?: DocumentDifference[];
  selectedDifference?: DocumentDifference | null;
  selectedId?: string | null;
  hoveredId?: string | null;
  onHighlightClick?: (difference: DocumentDifference) => void;
  onHighlightHover?: (difference: DocumentDifference | null) => void;
  onScaleChange?: (newScale: number) => void;
  reviewMode?: boolean;
  sidebarWidth?: number;
  side?: string;
}

const PdfViewer = forwardRef<PdfViewerHandle, PdfViewerProps>(
  (
    {
      fileUrl,
      pageNumber,
      scale = 1,
      differences = [],
      selectedDifference = null,
      selectedId = null,
      hoveredId = null,
      onHighlightClick,
      onHighlightHover,
      onScaleChange,
      reviewMode = false,
      sidebarWidth,
      side,
    },
    ref
  ) => {
    const [numPages, setNumPages] = useState<number | null>(null);
    const viewerRef = useRef<HTMLDivElement>(null);

    const [pdfData, setPdfData] = useState<ArrayBuffer | null>(null);
    const [pdfError, setPdfError] = useState<string | null>(null);
    const [loadingPdf, setLoadingPdf] = useState<boolean>(false);

    const highlightsRef = useRef<Record<string, HTMLDivElement | null>>({});
    
    // Coordinate tracker state
    const [pdfCoords, setPdfCoords] = useState<{ x: number; y: number; pageNum: number } | null>(null);

    useImperativeHandle(ref, () => ({
      goToPage: (p: number) => {
        if (onScaleChange) onScaleChange(scale);
        // Optionally scroll to page
      },
      scrollToDifference: (id: string, opts?: { flash?: boolean }) => {
        const el = highlightsRef.current[id];
        if (el && viewerRef.current) {
          el.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
        }
      },
    }));
    useEffect(() => {
      setNumPages(null);
    }, [fileUrl]);

    // Local hover state (for UI only)
    const [localHoveredId, setLocalHoveredId] = useState<string | null>(null);
    // Helper: convert a color string (hex, rgb, rgba) to an rgba() string with given alpha
    const toRgba = (color: string, alpha: number) => {
      if (!color) return `rgba(37,99,235,${alpha})`;
      const c = color.trim();
      // hex (#abc or #aabbcc)
      if (c.startsWith("#")) {
        const hex = c.slice(1);
        let r = 0,
          g = 0,
          b = 0;
        if (hex.length === 3) {
          r = parseInt(hex[0] + hex[0], 16);
          g = parseInt(hex[1] + hex[1], 16);
          b = parseInt(hex[2] + hex[2], 16);
        } else if (hex.length === 6) {
          r = parseInt(hex.slice(0, 2), 16);
          g = parseInt(hex.slice(2, 4), 16);
          b = parseInt(hex.slice(4, 6), 16);
        }
        return `rgba(${r},${g},${b},${alpha})`;
      }

      // rgb(...) or rgba(...)
      const rgbMatch = c.match(/rgba?\(([^)]+)\)/i);
      if (rgbMatch) {
        const parts = rgbMatch[1].split(",").map((s) => s.trim());
        const r = parts[0] ?? "0";
        const g = parts[1] ?? "122";
        const b = parts[2] ?? "255";
        return `rgba(${r},${g},${b},${alpha})`;
      }

      // fallback: return a blue-ish color with alpha
      return `rgba(37,99,235,${alpha})`;
    };

    const handleHighlightMouseEnter = useCallback(
      (diff: DocumentDifference | undefined) => {
        if (!diff) return;
        setLocalHoveredId(diff.id);
        if (onHighlightHover) onHighlightHover(diff);
      },
      [onHighlightHover]
    );

    const handleHighlightMouseLeave = useCallback(() => {
      setLocalHoveredId(null);
      if (onHighlightHover) onHighlightHover(null);
    }, [onHighlightHover]);

    const handleHighlightClickLocal = useCallback(
      (diff: DocumentDifference | undefined) => {
        if (!diff) return;
        if (onHighlightClick) onHighlightClick(diff);
      },
      [onHighlightClick]
    );

    // Parent now imperatively calls scrollToDifference; no hoverSource coupling needed.

    // Prefetch the PDF to produce clearer errors (404/CORS) and pass
    // the ArrayBuffer to react-pdf which can accept it directly.
    useEffect(() => {
      let cancelled = false;
      setPdfData(null);
      setPdfError(null);
      if (!fileUrl) return;

      (async () => {
        setLoadingPdf(true);
        try {
          const res = await fetch(fileUrl);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const buffer = await res.arrayBuffer();
          if (cancelled) return;
          setPdfData(buffer);
        } catch (err: any) {
          console.error("Failed to fetch PDF:", err);
          setPdfError(err?.message ?? String(err));
        } finally {
          setLoadingPdf(false);
        }
      })();

      return () => {
        cancelled = true;
      };
    }, [fileUrl]);

    return (
      <div
        ref={viewerRef}
        style={{ width: "100%", height: "100%", overflowY: "auto" }}
      >
        {loadingPdf && !pdfData ? (
          <div className="py-6">
            <LoadingSpinner message="Loading PDF…" />
          </div>
        ) : null}

        {pdfError ? (
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-2 rounded mb-3">
            Failed to load PDF: {pdfError}
          </div>
        ) : null}

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 16 }}>
          <Document
            file={pdfData ?? fileUrl}
            onLoadSuccess={({ numPages }) => setNumPages(numPages)}
            onLoadError={(err) => {
              console.error("react-pdf load error", err);
              if (!pdfError) setPdfError(String((err as any)?.message ?? err));
            }}
          >
            {numPages
              ? Array.from({ length: numPages }, (_, i) => i + 1).map((p) => (
                  <div
                    key={`page-wrapper-${p}`}
                    style={{ position: "relative", display: "block", marginBottom: 12 }}
                    onMouseMove={(e) => {
                      // Get the page wrapper element
                      const pageWrapper = e.currentTarget;
                      const rect = pageWrapper.getBoundingClientRect();
                      // Calculate PDF coordinates (accounting for scale)
                      const pdfX = (e.clientX - rect.left) / scale;
                      const pdfY = (e.clientY - rect.top) / scale;
                      setPdfCoords({ x: pdfX, y: pdfY, pageNum: p });
                    }}
                    onMouseLeave={() => setPdfCoords(null)}
                  >
                    <div style={{ display: "flex", justifyContent: "center" }}>
                      <Page pageNumber={p} scale={scale} />
                    </div>

                    {/* Highlights overlay for this page */}
                    <div
                      style={{
                        position: "absolute",
                        left: 0,
                        top: 0,
                        width: "100%",
                        height: "100%",
                        pointerEvents: "none",
                        zIndex: 10,
                      }}
                    >
                      {(differences || [])
                        .map((d) => ({ diff: d, element: d.newElement ?? d.draft_element ?? d.previous_element ?? d.originalElement }))
                        .filter(({ element }) => element && element.page === p)
                        .map(({ diff, element }) => {
                          if (!element) return null;
                          const pos = element.position;
                          const left = pos.x * scale;
                          const top = pos.y * scale;
                          const width = pos.width * scale;
                          const height = pos.height * scale;
                          const isSelected = selectedId ? selectedId === diff.id : selectedDifference ? selectedDifference.id === diff.id : false;
                          const isHovered = localHoveredId === diff.id || hoveredId === diff.id;
                          const mappedDefault = diff.type === "added" ? "#10b981" : diff.type === "removed" ? "#ef4444" : "#facc15";
                          const baseColor = diff.visualAnnotation?.color ?? mappedDefault;
                          const bg = toRgba(baseColor, 0.18);
                          const borderCol = toRgba(baseColor, isSelected ? 0.95 : isHovered ? 0.7 : 0.35);

                          return (
                            <div
                              key={diff.id}
                              ref={(el) => { highlightsRef.current[diff.id] = el; }}
                              style={{
                                position: "absolute",
                                left,
                                top,
                                width,
                                height,
                                background: bg,
                                border: isSelected ? `2px solid ${borderCol}` : isHovered ? `2px solid ${borderCol}` : `1px solid ${toRgba(baseColor,0.18)}`,
                                boxSizing: "border-box",
                                pointerEvents: "auto",
                                cursor: "pointer",
                                borderRadius: 8,
                                zIndex: 11,
                              }}
                              onMouseEnter={() => handleHighlightMouseEnter(diff)}
                              onMouseLeave={() => handleHighlightMouseLeave()}
                              onClick={() => handleHighlightClickLocal(diff)}
                              title={diff.aiAnalysis?.summary ?? diff.id}
                            />
                          );
                        })}
                    </div>
                  </div>
                ))
              : (
                // fallback: render the requested page only
                <div style={{ position: "relative", display: "block" }}>
                  <div style={{ display: "flex", justifyContent: "center" }}>
                    <Page pageNumber={pageNumber} scale={scale} />
                  </div>
                </div>
              )}
          </Document>
        </div>

        {/* Highlights and other UI can be added here */}
        
        {/* Coordinate tracker overlay */}
        {pdfCoords && (
          <div
            style={{
              position: "fixed",
              top: 10,
              right: 10,
              backgroundColor: "rgba(0, 0, 0, 0.85)",
              color: "white",
              padding: "8px 12px",
              borderRadius: 6,
              fontSize: 14,
              fontFamily: "monospace",
              zIndex: 9999,
              pointerEvents: "none",
              boxShadow: "0 2px 8px rgba(0,0,0,0.3)",
            }}
          >
            <div>Page: {pdfCoords.pageNum}</div>
            <div>X: {pdfCoords.x.toFixed(1)}</div>
            <div>Y: {pdfCoords.y.toFixed(1)}</div>
          </div>
        )}
      </div>
    );
  }

);

export default PdfViewer;

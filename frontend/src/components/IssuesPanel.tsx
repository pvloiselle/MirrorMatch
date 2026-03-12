import React, { useMemo, useState, useCallback, forwardRef, useImperativeHandle, useRef, useEffect } from "react";
import { DocumentDifference } from "../types/document";
import { Search, Info } from "lucide-react";

export interface IssuesPanelProps {
  items: DocumentDifference[];
  selectedId?: string | null;
  hoveredId?: string | null;
  onSelect: (item: DocumentDifference) => void;
  onPageChange: (page: number) => void;
  onHoverStart?: (item: DocumentDifference) => void;
  onHoverEnd?: () => void;
  title?: string;
}

export interface IssuesPanelHandle {
  scrollToItem: (id: string) => void;
}

const IssuesPanel = forwardRef<IssuesPanelHandle, IssuesPanelProps>(function IssuesPanel(
  { items, selectedId = null, hoveredId = null, onSelect, onPageChange, onHoverStart, onHoverEnd, title = "Issues" },
  ref
) {
  const [query, setQuery] = useState("");
  const [showMetrics, setShowMetrics] = useState<boolean>(false);

  const getPage = (d: DocumentDifference): number => {
    const p = d?.newElement?.page ?? d?.originalElement?.page ?? 1;
    return typeof p === "number" ? p : 1;
  };

  const ordered = useMemo(() => {
    return (items ?? [])
      .map((it: DocumentDifference, idx: number) => ({ it, idx }))
      .sort((a, b) => {
        const pa = getPage(a.it);
        const pb = getPage(b.it);
        if (pa !== pb) return pa - pb;
        return a.idx - b.idx;
      })
      .map((x) => x.it);
  }, [items]);

  const applyFilter = useCallback(
    (list: DocumentDifference[]) => {
      if (!query.trim()) return list;
      const q = query.toLowerCase();
      return list.filter((i) => {
        const a = i?.aiAnalysis;
        const text = `${a?.summary ?? ""} ${a?.explanation ?? ""} ${a?.category ?? ""}`.toLowerCase();
        return text.includes(q);
      });
    },
    [query]
  );

  const list = useMemo(() => applyFilter(ordered), [ordered, applyFilter]);

  const handleClick = (d: DocumentDifference) => {
    onSelect(d);
    onPageChange(getPage(d));
  };

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const [scrollMarginBottomPx, setScrollMarginBottomPx] = useState<number>(160); // default ~40px*4
  const bottomSentinelRef = useRef<HTMLDivElement | null>(null);
  const itemRefs = useRef<Map<string, HTMLElement>>(new Map());

  // Dynamically adjust scroll margin based on panel height so last item centers fully
  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const update = () => {
      const h = el.clientHeight || 0;
      // Use ~75% of visible height to strongly favor full visibility of last item
      setScrollMarginBottomPx(Math.max(96, Math.round(h * 0.75)));
    };
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    window.addEventListener("resize", update);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", update);
    };
  }, []);

  useImperativeHandle(
    ref,
    () => ({
      scrollToItem: (id: string) => {
        const container = scrollContainerRef.current;
        if (!container) return;
        const el = container.querySelector<HTMLElement>(`#review-item-${id}`);
        if (!el) return;
        const containerRect = container.getBoundingClientRect();
        const elRect = el.getBoundingClientRect();
        const currentScroll = container.scrollTop;
        const elTopRelative = elRect.top - containerRect.top + currentScroll;

        // Center-align all items consistently
        const target = Math.round(elTopRelative - (container.clientHeight - el.clientHeight) / 2);

        const maxScroll = container.scrollHeight - container.clientHeight;
        const clamped = Math.max(0, Math.min(target, maxScroll));
        container.scrollTo({ top: clamped, behavior: "smooth" });
      },
    }),
    [list]
  );

  // Precompute lastId for rendering logic
  const lastId = list.length ? list[list.length - 1].id : null;

  // Dev-only: Measure and log container and item metrics when toggled
  useEffect(() => {
    if (!showMetrics) return;
    const container = scrollContainerRef.current;
    if (!container) return;
    const paddingTop = parseFloat(getComputedStyle(container).paddingTop || "0") || 0;
    const paddingBottom = parseFloat(getComputedStyle(container).paddingBottom || "0") || 0;
    const sentinelH = bottomSentinelRef.current?.offsetHeight ?? 0;
    const itemsMetrics = list.map((d) => {
      const el = itemRefs.current.get(d.id);
      const rect = el?.getBoundingClientRect();
      const marginTop = parseFloat(getComputedStyle(el!).marginTop || "0") || 0;
      const marginBottom = parseFloat(getComputedStyle(el!).marginBottom || "0") || 0;
      return {
        id: d.id,
        height: el?.offsetHeight ?? 0,
        marginTop,
        marginBottom,
        totalBlock: (el?.offsetHeight ?? 0) + marginTop + marginBottom,
        clientRectH: rect?.height ?? 0,
      };
    });
    const contentSum = itemsMetrics.reduce((acc, m) => acc + m.totalBlock, 0);
    const scrollHeight = container.scrollHeight;
    const clientHeight = container.clientHeight;
    const maxScroll = Math.max(0, scrollHeight - clientHeight);
    // eslint-disable-next-line no-console
    console.groupCollapsed("IssuesPanel metrics");
    // eslint-disable-next-line no-console
    console.table(itemsMetrics);
    // eslint-disable-next-line no-console
    console.log({
      paddingTop,
      paddingBottom,
      sentinelH,
      scrollMarginBottomPx,
      itemsCount: list.length,
      contentSum,
      scrollHeight,
      clientHeight,
      maxScroll,
    });
    // eslint-disable-next-line no-console
    console.groupEnd();
  }, [showMetrics, list, scrollMarginBottomPx]);

  return (
    <div className="h-full flex flex-col">
      <div className="p-3 bg-gray-50 border-b border-gray-200 space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-gray-900">{title}</h3>
          <div className="flex items-center space-x-3">
            <button
              type="button"
              onClick={() => setShowMetrics((v) => !v)}
              className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-100"
              aria-pressed={showMetrics}
              aria-label="Toggle metrics"
              title="Toggle metrics (dev)"
            >
              {showMetrics ? "Hide metrics" : "Show metrics"}
            </button>
            <div className="text-xs text-gray-600">{items.length} total</div>
          </div>
        </div>
        <label className="relative flex items-center">
          <Search className="w-4 h-4 text-gray-400 absolute left-2" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search issues..."
            className="pl-8 pr-2 py-1 text-xs w-full border border-gray-300 rounded focus:ring-2 focus:ring-blue-300 focus:outline-none"
            aria-label="Search issues"
          />
        </label>
      </div>
      <div ref={scrollContainerRef} className="flex-1 min-h-0 overflow-y-auto pb-2">
        {list.length === 0 && (
          <div className="m-3 p-2 text-sm text-gray-500 italic">No issues found.</div>
        )}
        {list.map((d: DocumentDifference) => {
          const pageNum = getPage(d);
          const selected = selectedId === d.id;
          const hovered = hoveredId === d.id;
          const isLast = d.id === lastId;
          return (
            <div
              id={`review-item-${d.id}`}
              key={d.id}
              ref={(el) => {
                if (el) itemRefs.current.set(d.id, el);
                else itemRefs.current.delete(d.id);
              }}
              role="button"
              tabIndex={0}
              onClick={() => handleClick(d)}
              onMouseEnter={() => onHoverStart?.(d)}
              onMouseLeave={() => onHoverEnd?.()}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") handleClick(d);
              }}
              className="mx-3 mt-2 p-2 rounded cursor-pointer border-2 transition-all duration-200 outline-none focus:ring-2 focus:ring-blue-300"
              style={{
                backgroundColor: selected ? '#dbeafe' : hovered ? '#fef3c7' : '#ffffff',
                borderColor: selected ? '#3b82f6' : hovered ? '#f59e0b' : '#e5e7eb',
                transform: hovered ? 'scale(1.02)' : 'scale(1)',
                boxShadow: (selected || hovered) ? '0 4px 6px -1px rgba(0, 0, 0, 0.1)' : 'none',
                scrollMarginBottom: isLast ? 0 : scrollMarginBottomPx,
              }}
            >
              <div className="flex items-start space-x-2">
                <Info
                  className={[
                    "w-4 h-4 transition-colors",
                    selected
                      ? "text-blue-600"
                      : hovered
                      ? "text-yellow-600"
                      : "text-gray-600",
                  ].join(" ")}
                />
                <div className="flex-1 min-w-0">
                  <div className="text-xs text-gray-400 font-mono mb-1">
                    ID: {d.id} | S: {selected ? 'YES' : 'NO'} | H: {hovered ? 'YES' : 'NO'}
                  </div>
                  <p
                    className={[
                      "text-sm font-medium truncate transition-colors",
                      selected
                        ? "text-blue-900"
                        : hovered
                        ? "text-yellow-900"
                        : "text-gray-900",
                    ].join(" ")}
                  >
                    {d.aiAnalysis?.summary ?? "(No summary)"}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">
                    Page {pageNum} • {d.aiAnalysis?.category ?? "uncategorized"}
                  </p>
                  {d.aiAnalysis?.businessImpact && (
                    <p className="text-xs text-blue-600 mt-1 italic">
                      {d.aiAnalysis.businessImpact}
                    </p>
                  )}
                </div>
              </div>
            </div>
          );
        })}
        {/* Slightly taller sentinel so manual scrolling can fully expose last item */}
        <div ref={bottomSentinelRef} style={{ height: 200 }} aria-hidden="true" />
      </div>
    </div>
  );
});

export default IssuesPanel;
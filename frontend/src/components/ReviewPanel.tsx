import React, { useMemo, useState, useCallback } from 'react';
import { DocumentDifference } from '../types/document';
import { Info, Search } from 'lucide-react';

interface ReviewPanelProps {
  // Kept for compatibility but NOT used for ordering or grouping.
  categorizedFindings: {
    critical: DocumentDifference[];
    high: DocumentDifference[];
    medium: DocumentDifference[];
    low: DocumentDifference[];
  };
  pageIssues: DocumentDifference[];
  contentIssues: DocumentDifference[];
  selectedHighlight: DocumentDifference | null;
  onHighlightSelect: (difference: DocumentDifference) => void;
  onPageChange: (page: number) => void;
}

const ReviewPanel: React.FC<ReviewPanelProps> = ({
  categorizedFindings,
  pageIssues,
  contentIssues,
  selectedHighlight,
  onHighlightSelect,
  onPageChange,
}) => {
  const [query, setQuery] = useState('');

  // Normalize a safe page number for sorting/display
  const getPage = (d: DocumentDifference): number => {
    const p = d?.originalElement?.page ?? d?.newElement?.page ?? 1;
    return typeof p === 'number' ? p : 1;
    // If pages are 1-based and your viewer expects 1-based, this is correct.
  };

  // Build ONE unified list. Severity/significance are IGNORED.
  const unifiedIssues = useMemo(() => {
    const items: DocumentDifference[] = [
      ...(categorizedFindings?.critical ?? []),
      ...(categorizedFindings?.high ?? []),
      ...(categorizedFindings?.medium ?? []),
      ...(categorizedFindings?.low ?? []),
      ...(pageIssues ?? []),
      ...(contentIssues ?? []),
    ];

    // Stable sort: by page asc, then by original index to preserve arrival order within a page
    return items
      .map((it, idx) => ({ it, idx }))
      .sort((a, b) => {
        const pa = getPage(a.it);
        const pb = getPage(b.it);
        if (pa !== pb) return pa - pb;
        return a.idx - b.idx;
      })
      .map(x => x.it);
  }, [categorizedFindings, pageIssues, contentIssues]);

  // Search filter (does NOT re-rank)
  const filtered = useCallback(
    (items: DocumentDifference[]) => {
      if (!query.trim()) return items;
      const q = query.toLowerCase();
      return items.filter((i) => {
        const a = i?.aiAnalysis;
        const text = `${a?.summary ?? ''} ${a?.explanation ?? ''} ${a?.category ?? ''}`.toLowerCase();
        return text.includes(q);
      });
    },
    [query]
  );

  const list = useMemo(() => filtered(unifiedIssues), [unifiedIssues, filtered]);

  const handleItemClick = (difference: DocumentDifference) => {
    const page = getPage(difference);
    onHighlightSelect(difference);
    onPageChange(page);
  };

  // Single icon/color for ALL issues (severity completely ignored)
  const IssueIcon = () => <Info className="w-4 h-4 text-gray-600" />;

  const totalIssues = useMemo(() => unifiedIssues.length, [unifiedIssues]);
  const pagesWithIssues = useMemo(() => {
    const set = new Set<number>();
    for (const d of unifiedIssues) set.add(getPage(d));
    return set.size;
  }, [unifiedIssues]);

  return (
    <div className="flex-1 overflow-y-auto">
      {/* Summary / controls */}
      <div className="p-3 bg-gray-50 border-b border-gray-200 space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium text-gray-900">Review Summary</h3>
          <div className="text-xs text-gray-600 flex items-center gap-3">
            <div>Totals: {totalIssues} issues • {pagesWithIssues} pages</div>
            <label className="relative flex items-center">
              <Search className="w-4 h-4 text-gray-400 absolute left-2" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search issues..."
                className="pl-8 pr-2 py-1 text-xs border border-gray-300 rounded focus:ring-2 focus:ring-blue-300 focus:outline-none"
                aria-label="Search issues"
              />
            </label>
          </div>
        </div>
        <div className="text-[11px] text-gray-500">
          Ordered by page number (ascending). Severity is ignored.
        </div>
      </div>

      {/* Single unified list */}
      <div className="pb-2">
        {list.length === 0 && (
          <div className="m-3 p-2 text-sm text-gray-500 italic">No issues found.</div>
        )}

        {list.map((item) => {
          const pageNum = getPage(item);
          return (
            <div
              key={item.id}
              onClick={() => handleItemClick(item)}
              role="button"
              aria-label={`Open issue: ${item.aiAnalysis?.summary ?? 'Issue'}`}
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') handleItemClick(item);
              }}
              className={`mx-3 mt-2 p-2 rounded cursor-pointer transition-colors outline-none focus:ring-2 focus:ring-blue-300 ${
                selectedHighlight?.id === item.id
                  ? 'bg-blue-100 border border-blue-300'
                  : 'hover:bg-gray-50'
              }`}
            >
              <div className="flex items-start space-x-2">
                <IssueIcon />
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium text-gray-900 truncate">
                    {item.aiAnalysis?.summary ?? '(No summary)'}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">
                    Page {pageNum} • {item.aiAnalysis?.category ?? 'uncategorized'}
                  </p>
                  {item.aiAnalysis?.businessImpact && (
                    <p className="text-xs text-blue-600 mt-1 italic">
                      {item.aiAnalysis.businessImpact}
                    </p>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default ReviewPanel;

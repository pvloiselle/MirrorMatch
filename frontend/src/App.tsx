import React, { useState } from "react";
import DocumentUpload from "./components/DocumentUpload";
import PeerReviewView from "./components/PeerReviewView";
import AnalysisReport from "./components/AnalysisReport";
import LoadingSpinner from "./components/LoadingSpinner";
import { DocumentComparisonResult } from "./types/document";
import 'react-pdf/dist/Page/TextLayer.css';
import 'react-pdf/dist/Page/AnnotationLayer.css';

interface QuarterInfo {
  quarter: 1 | 2 | 3 | 4;
  year: number;
}

const App = () => {
  const [comparisonResult, setComparisonResult] = useState<DocumentComparisonResult | null>(null);
  const [uploadedFiles, setUploadedFiles] = useState<File[]>([]);
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState<'upload' | 'review' | 'report'>('upload');
  const [error, setError] = useState<string | null>(null);

  const handleFilesSelected = async (files: File[], quarterInfo: QuarterInfo) => {
    if (files.length < 2) {
      setError("Please upload at least 2 files (draft + reference documents)");
      return;
    }

    setLoading(true);
    setError(null);
    setUploadedFiles(files);

    // Identify the draft file (should be the first PDF or have "draft"/"q2" in name)
    const pdfFiles = files.filter(f => f.name.toLowerCase().endsWith('.pdf'));
    if (pdfFiles.length < 2) {
      setError("Please upload at least 2 PDF files");
      setLoading(false);
      return;
    }

    // Find draft file (priority: has "draft" or "q2" in name, otherwise first PDF)
    let draftFile = pdfFiles.find(f =>
      f.name.toLowerCase().includes('draft') ||
      f.name.toLowerCase().includes('q2')
    ) || pdfFiles[0];

    // Reference files are all other PDFs
    const referenceFiles = pdfFiles.filter(f => f !== draftFile);
    const previousFile = referenceFiles[0];

    // Anything that's not the chosen draft/previous is considered a backup
    // (this intentionally includes extra PDFs and any Excel files)
    const backups = files.filter(f =>
      f !== draftFile &&
      f !== previousFile
    );

    // Decide endpoint: if backups exist (Excel or extra PDFs), use the Excel-aware route
    const hasExcelBackups = backups.some(f => /\.(xlsx|xls)$/i.test(f.name));
    const useBackupRoute = backups.length > 0 || hasExcelBackups;

    try {
      let res: Response;

      if (useBackupRoute) {
        // ➜ Excel-aware endpoint (expects field names: draft, previous_quarter, backup_files[])
        const fd = new FormData();
        fd.append("draft", draftFile);
        fd.append("previous_quarter", previousFile);
        backups.forEach(b => fd.append("backup_files", b));
        fd.append("quarter", String(quarterInfo.quarter));
        fd.append("year", String(quarterInfo.year));

        res = await fetch("http://127.0.0.1:8000/api/review-with-backup", {
          method: "POST",
          body: fd,
        });
      } else {
        // ➜ Classic compare (expects field names: file1, file2)
        const fd = new FormData();
        fd.append("file1", draftFile); // Draft to review
        fd.append("file2", previousFile); // Primary reference

        // Add document type context for better AI analysis
        fd.append("document_type", "financial_report");
        fd.append("analysis_mode", "peer_review");
        fd.append("quarter", quarterInfo.quarter.toString());
        fd.append("year", quarterInfo.year.toString());

        res = await fetch("http://127.0.0.1:8000/api/compare", {
          method: "POST",
          body: fd,
        });
      }

      if (!res.ok) {
        throw new Error(`HTTP error! status: ${res.status} — ${await res.text()}`);
      }

      const data: DocumentComparisonResult = await res.json();

      setComparisonResult(data);
      setView('review');

    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze documents");
    }

    setLoading(false);
  };

  const handleBack = () => {
    setComparisonResult(null);
    setUploadedFiles([]);
    setView('upload');
    setError(null);
  };

  const handleViewReport = () => {
    setView('report');
  };

  const handleBackToReview = () => {
    setView('review');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <LoadingSpinner
          message="Analyzing document for peer review..."
        />
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="bg-white p-8 rounded-lg shadow-md max-w-md">
          <div className="text-red-600 text-center">
            <h2 className="text-xl font-semibold mb-2">Error</h2>
            <p className="mb-4">{error}</p>
            <button
              onClick={handleBack}
              className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700"
            >
              Try Again
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50">
      {view === 'upload' && (
        <div className="p-6">
          <div className="max-w-2xl mx-auto">
            <h1 className="text-3xl font-bold text-center mb-4 text-gray-900">
              Financial Document Peer Review
            </h1>
            <p className="text-gray-600 text-center mb-8">
              Upload your draft quarterly report along with the previous quarter's final report for comprehensive peer review
            </p>
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 mb-6">
              <h3 className="font-medium text-blue-900 mb-2">Financial Review Process:</h3>
              <ul className="text-sm text-blue-800 space-y-1">
                <li>• Upload your draft quarterly report (PDF)</li>
                <li>• Include previous quarter's final report for comparison</li>
                <li>• Add backup files (Excel sheets, fund manager reports) for data validation</li>
                <li>• Get comprehensive analysis covering structure, formatting, and data accuracy</li>
                <li>• Review findings organized by severity: missing pages, data mismatches, formatting issues</li>
              </ul>
            </div>
            <DocumentUpload onFilesSelected={handleFilesSelected} loading={loading} />
          </div>
        </div>
      )}

      {view === 'review' && comparisonResult && uploadedFiles.length >= 2 && (
        <PeerReviewView
          result={comparisonResult}
          draftFile={uploadedFiles.find(f =>
            f.name.toLowerCase().includes('draft') ||
            f.name.toLowerCase().includes('q2')
          ) || uploadedFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'))[0]}
          referenceFiles={uploadedFiles.filter(f =>
            f !== (uploadedFiles.find(f =>
              f.name.toLowerCase().includes('draft') ||
              f.name.toLowerCase().includes('q2')
            ) || uploadedFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'))[0])
          )}
          onBack={handleBack}
        />
      )}

      {view === 'report' && comparisonResult && uploadedFiles.length >= 2 && (
        <div>
          {/* Report Header */}
          <div className="bg-white border-b border-gray-200 px-6 py-4">
            <div className="flex items-center justify-between max-w-4xl mx-auto">
              <button
                onClick={handleBackToReview}
                className="bg-gray-500 text-white px-4 py-2 rounded hover:bg-gray-600"
              >
                ← Back to Review
              </button>
              <h1 className="text-xl font-semibold">Detailed Analysis Report</h1>
              <button
                onClick={handleBack}
                className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700"
              >
                New Review
              </button>
            </div>
          </div>

          {/* Report Content */}
          <AnalysisReport
            result={comparisonResult}
            file1={uploadedFiles.find(f =>
              f.name.toLowerCase().includes('draft') ||
              f.name.toLowerCase().includes('q2')
            ) || uploadedFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'))[0]}
            file2={uploadedFiles.filter(f =>
              f !== (uploadedFiles.find(f =>
                f.name.toLowerCase().includes('draft') ||
                f.name.toLowerCase().includes('q2')
              ) || uploadedFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'))[0])
            )[0]}
          />
        </div>
      )}
    </div>
  );
};

export default App;

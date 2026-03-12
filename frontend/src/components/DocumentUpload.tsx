import React, { useState } from "react";

interface QuarterInfo {
  quarter: 1 | 2 | 3 | 4;
  year: number;
}

interface DocumentUploadProps {
  onFilesSelected: (files: File[], quarterInfo: QuarterInfo) => Promise<void>;
  loading: boolean;
}

const DocumentUpload: React.FC<DocumentUploadProps> = ({ onFilesSelected, loading }) => {
  const [draftFile, setDraftFile] = useState<File | null>(null);
  const [previousQuarterFile, setPreviousQuarterFile] = useState<File | null>(null);
  const [backupFiles, setBackupFiles] = useState<File[]>([]);
  const [quarterInfo, setQuarterInfo] = useState<QuarterInfo>({
    quarter: 2,
    year: new Date().getFullYear()
  });

  const handleReview = () => {
    if (draftFile && previousQuarterFile) {
      // Combine all files for upload
      const allFiles = [draftFile, previousQuarterFile, ...backupFiles];
      onFilesSelected(allFiles, quarterInfo);
    } else {
      alert("Please upload both the draft and previous quarter documents.");
    }
  };

  const handleBackupFilesChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      setBackupFiles(Array.from(e.target.files));
    }
  };

  const removeBackupFile = (index: number) => {
    setBackupFiles(prev => prev.filter((_, i) => i !== index));
  };

  const getQuarterEndDate = (quarter: number, year: number) => {
    const endDates = {
      1: `March 31, ${year}`,
      2: `June 30, ${year}`,
      3: `September 30, ${year}`,
      4: `December 31, ${year}`
    };
    return endDates[quarter as keyof typeof endDates];
  };

  const getPreviousQuarter = (quarter: number, year: number) => {
    if (quarter === 1) {
      return { quarter: 4, year: year - 1 };
    }
    return { quarter: quarter - 1, year };
  };

  const previousQuarter = getPreviousQuarter(quarterInfo.quarter, quarterInfo.year);

  return (
    <div className="space-y-6 p-6 bg-white rounded-lg shadow max-w-2xl mx-auto">
      <h2 className="text-xl font-semibold text-gray-900">Upload Financial Documents</h2>

      {/* Quarter Selection */}
      <div className="space-y-4 bg-blue-50 p-4 rounded-lg border border-blue-200">
        <h3 className="text-sm font-medium text-blue-900">Document Quarter Information</h3>
        
        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Quarter
            </label>
            <select
              value={quarterInfo.quarter}
              onChange={(e) => setQuarterInfo(prev => ({ 
                ...prev, 
                quarter: parseInt(e.target.value) as 1 | 2 | 3 | 4 
              }))}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value={1}>Q1 (First Quarter)</option>
              <option value={2}>Q2 (Second Quarter)</option>
              <option value={3}>Q3 (Third Quarter)</option>
              <option value={4}>Q4 (Fourth Quarter)</option>
            </select>
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Year
            </label>
            <select
              value={quarterInfo.year}
              onChange={(e) => setQuarterInfo(prev => ({ 
                ...prev, 
                year: parseInt(e.target.value) 
              }))}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {[2021, 2022, 2023, 2024, 2025, 2026].map(year => (
                <option key={year} value={year}>{year}</option>
              ))}
            </select>
          </div>
        </div>
        
        <div className="text-sm text-blue-700 bg-blue-100 p-2 rounded">
          <strong>Selected:</strong> Q{quarterInfo.quarter} {quarterInfo.year} (ending {getQuarterEndDate(quarterInfo.quarter, quarterInfo.year)})
          <br />
          <strong>Previous quarter expected:</strong> Q{previousQuarter.quarter} {previousQuarter.year}
        </div>
      </div>

      {/* Draft Document */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Draft Quarterly Report (Required)
        </label>
        <input
          type="file"
          accept=".pdf"
          onChange={(e) => setDraftFile(e.target.files?.[0] || null)}
          className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-medium file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100"
        />
        <p className="text-xs text-gray-500">
          The Q{quarterInfo.quarter} {quarterInfo.year} draft report you want to review
        </p>
        {draftFile && (
          <div className="text-sm text-green-600 flex items-center space-x-2">
            <span>✓</span>
            <span>{draftFile.name}</span>
          </div>
        )}
      </div>

      {/* Previous Quarter Document */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Previous Quarter's Final Report (Required)
        </label>
        <input
          type="file"
          accept=".pdf"
          onChange={(e) => setPreviousQuarterFile(e.target.files?.[0] || null)}
          className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-medium file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100"
        />
        <p className="text-xs text-gray-500">
          Q{previousQuarter.quarter} {previousQuarter.year} final report for structural and formatting comparison
        </p>
        {previousQuarterFile && (
          <div className="text-sm text-green-600 flex items-center space-x-2">
            <span>✓</span>
            <span>{previousQuarterFile.name}</span>
          </div>
        )}
      </div>

      {/* Backup Files */}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-gray-700">
          Backup Files (Optional)
        </label>
        <input
          type="file"
          multiple
          accept=".pdf,.xlsx,.xls"
          onChange={handleBackupFilesChange}
          className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-medium file:bg-green-50 file:text-green-700 hover:file:bg-green-100"
        />
        <p className="text-xs text-gray-500">
          Excel sheets and fund manager reports for data validation
        </p>
        
        {backupFiles.length > 0 && (
          <div className="space-y-1">
            <p className="text-sm font-medium text-gray-700">Backup files added:</p>
            {backupFiles.map((file, index) => (
              <div key={index} className="flex items-center justify-between bg-gray-50 p-2 rounded">
                <span className="text-sm text-gray-600">{file.name}</span>
                <button
                  onClick={() => removeBackupFile(index)}
                  className="text-red-500 hover:text-red-700 text-sm"
                >
                  Remove
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Review Checklist */}
      <div className="bg-gray-50 p-4 rounded-lg">
        <h3 className="font-medium text-gray-900 mb-2">This review will check:</h3>
        <ul className="text-sm text-gray-600 space-y-1">
          <li>• Quarter progression and date validation</li>
          <li>• Missing or added pages compared to previous quarter</li>
          <li>• Footnotes dropped, changed, or added</li>
          <li>• Page titles and formatting consistency</li>
          <li>• Table of contents accuracy</li>
          <li>• Fund names and identifiers</li>
          <li>• Asset values vs backup files</li>
          <li>• Fee page vs backup files</li>
          <li>• Reasonableness of returns and data</li>
          <li>• Executive summary content and grammar</li>
          <li>• Page numbers and cross-references</li>
        </ul>
      </div>

      <button
        onClick={handleReview}
        disabled={loading || !draftFile || !previousQuarterFile}
        className="w-full bg-blue-600 text-white px-6 py-3 rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed font-medium"
      >
        {loading ? "Analyzing Documents..." : `Start Q${quarterInfo.quarter} ${quarterInfo.year} Review`}
      </button>

      {(!draftFile || !previousQuarterFile) && (
        <p className="text-sm text-amber-600 text-center">
          Please upload both required documents to start the review
        </p>
      )}
    </div>
  );
};

export default DocumentUpload;
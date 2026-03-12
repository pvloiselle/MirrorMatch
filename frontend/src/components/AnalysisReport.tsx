import React from 'react';
import { DocumentComparisonResult, Significance } from '../types/document';
import { FileText, Clock, TrendingUp, AlertTriangle, CheckCircle, Download } from 'lucide-react';

interface AnalysisReportProps {
  result: DocumentComparisonResult;
  file1: File;
  file2: File;
}

const AnalysisReport: React.FC<AnalysisReportProps> = ({ result, file1, file2 }) => {
  const significanceStats = result.differences.reduce((acc, diff) => {
    acc[diff.aiAnalysis.significance] = (acc[diff.aiAnalysis.significance] || 0) + 1;
    return acc;
  }, {} as Record<Significance, number>);

  const categoryStats = result.differences.reduce((acc, diff) => {
    acc[diff.aiAnalysis.category] = (acc[diff.aiAnalysis.category] || 0) + 1;
    return acc;
  }, {} as Record<string, number>);

  const exportReport = () => {
    const reportData = {
      summary: result.overallSummary,
      keyInsights: result.keyInsights,
      riskAreas: result.riskAreas,
      statistics: {
        totalChanges: result.differences.length,
        significance: significanceStats,
        categories: categoryStats,
      },
      differences: result.differences.map(diff => ({
        type: diff.type,
        summary: diff.aiAnalysis.summary,
        significance: diff.aiAnalysis.significance,
        category: diff.aiAnalysis.category,
        explanation: diff.aiAnalysis.explanation,
        businessImpact: diff.aiAnalysis.businessImpact,
      })),
      processingTime: result.processingTime,
      timestamp: new Date().toISOString(),
    };

    const blob = new Blob([JSON.stringify(reportData, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `document-comparison-report-${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-8">
      {/* Header */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <div className="flex items-center justify-between mb-4">
          <h1 className="text-2xl font-bold text-gray-900">Analysis Report</h1>
          <button
            onClick={exportReport}
            className="flex items-center space-x-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
          >
            <Download className="w-4 h-4" />
            <span>Export Report</span>
          </button>
        </div>
        
        <div className="grid md:grid-cols-2 gap-4 text-sm text-gray-600">
          <div className="flex items-center space-x-2">
            <FileText className="w-4 h-4" />
            <span>Original: {file1.name}</span>
          </div>
          <div className="flex items-center space-x-2">
            <FileText className="w-4 h-4" />
            <span>Updated: {file2.name}</span>
          </div>
          <div className="flex items-center space-x-2">
            <Clock className="w-4 h-4" />
            <span>Processed in {result.processingTime.toFixed(2)}s</span>
          </div>
          <div className="flex items-center space-x-2">
            <TrendingUp className="w-4 h-4" />
            <span>{result.differences.length} changes detected</span>
          </div>
        </div>
      </div>

      {/* Executive Summary */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h2 className="text-xl font-semibold text-gray-900 mb-4">Executive Summary</h2>
        <p className="text-gray-700 leading-relaxed">{result.overallSummary}</p>
      </div>

      {/* Statistics */}
      <div className="grid md:grid-cols-2 gap-6">
        {/* Significance Breakdown */}
        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
          <h3 className="text-lg font-semibold text-gray-900 mb-4">Changes by Significance</h3>
          <div className="space-y-3">
            {[
              { key: 'critical', label: 'Critical', color: 'bg-red-500', icon: AlertTriangle },
              { key: 'high', label: 'High', color: 'bg-orange-500', icon: AlertTriangle },
              { key: 'medium', label: 'Medium', color: 'bg-blue-500', icon: AlertTriangle },
              { key: 'low', label: 'Low', color: 'bg-green-500', icon: CheckCircle },
            ].map(({ key, label, color, icon: Icon }) => {
              const count = significanceStats[key as Significance] || 0;
              const percentage = result.differences.length > 0 ? (count / result.differences.length) * 100 : 0;
              
              return (
                <div key={key} className="flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <div className={`w-3 h-3 rounded-full ${color}`} />
                    <Icon className="w-4 h-4 text-gray-500" />
                    <span className="font-medium text-gray-700">{label}</span>
                  </div>
                  <div className="flex items-center space-x-3">
                    <div className="w-24 bg-gray-200 rounded-full h-2">
                      <div
                        className={`h-2 rounded-full ${color}`}
                        style={{ width: `${percentage}%` }}
                      />
                    </div>
                    <span className="text-sm font-medium text-gray-900 w-8 text-right">{count}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Category Breakdown */}
        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
          <h3 className="text-lg font-semibold text-gray-900 mb-4">Changes by Category</h3>
          <div className="space-y-3">
            {Object.entries(categoryStats).map(([category, count]) => {
              const percentage = result.differences.length > 0 ? (count / result.differences.length) * 100 : 0;
              const categoryIcons = {
                content: '📝',
                formatting: '🎨',
                structure: '🏗️',
                data: '📊',
                layout: '📐',
              };
              
              return (
                <div key={category} className="flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <span className="text-lg">{categoryIcons[category as keyof typeof categoryIcons] || '📄'}</span>
                    <span className="font-medium text-gray-700 capitalize">{category}</span>
                  </div>
                  <div className="flex items-center space-x-3">
                    <div className="w-24 bg-gray-200 rounded-full h-2">
                      <div
                        className="h-2 rounded-full bg-primary-500"
                        style={{ width: `${percentage}%` }}
                      />
                    </div>
                    <span className="text-sm font-medium text-gray-900 w-8 text-right">{count}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Key Insights */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h2 className="text-xl font-semibold text-gray-900 mb-4">Key Insights</h2>
        <div className="space-y-3">
          {result.keyInsights.map((insight, index) => (
            <div key={index} className="flex items-start space-x-3">
              <div className="w-6 h-6 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center text-sm font-medium mt-0.5">
                {index + 1}
              </div>
              <p className="text-gray-700 flex-1">{insight}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Risk Areas */}
      {result.riskAreas.length > 0 && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg p-6">
          <div className="flex items-center space-x-2 mb-4">
            <AlertTriangle className="w-5 h-5 text-amber-600" />
            <h2 className="text-xl font-semibold text-amber-900">Areas Requiring Attention</h2>
          </div>
          <div className="space-y-2">
            {result.riskAreas.map((risk, index) => (
              <div key={index} className="flex items-start space-x-3">
                <div className="w-2 h-2 bg-amber-500 rounded-full mt-2" />
                <p className="text-amber-800 flex-1">{risk}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Detailed Changes */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h2 className="text-xl font-semibold text-gray-900 mb-6">Detailed Changes</h2>
        <div className="space-y-6">
          {result.differences.map((difference, index) => (
            <div key={difference.id} className="border-l-4 border-gray-200 pl-4">
              <div className="flex items-start justify-between mb-2">
                <div className="flex items-center space-x-3">
                  <span className="text-sm font-medium text-gray-500">#{index + 1}</span>
                  <div className="flex items-center space-x-2">
                    <div className={`w-3 h-3 rounded-full ${
                      difference.aiAnalysis.significance === 'critical' ? 'bg-red-500' :
                      difference.aiAnalysis.significance === 'high' ? 'bg-orange-500' :
                      difference.aiAnalysis.significance === 'medium' ? 'bg-blue-500' :
                      'bg-green-500'
                    }`} />
                    <span className="text-sm font-medium text-gray-700 capitalize">
                      {difference.aiAnalysis.significance} • {difference.type}
                    </span>
                  </div>
                </div>
                <span className="text-sm text-gray-500">
                  Page {difference.originalElement?.page || difference.newElement?.page}
                </span>
              </div>
              
              <h4 className="font-semibold text-gray-900 mb-2">{difference.aiAnalysis.summary}</h4>
              <p className="text-gray-700 mb-3">{difference.aiAnalysis.explanation}</p>
              
              {difference.aiAnalysis.businessImpact && (
                <div className="bg-blue-50 border border-blue-200 rounded-md p-3 mb-3">
                  <h5 className="font-medium text-blue-900 mb-1">Business Impact</h5>
                  <p className="text-blue-800 text-sm">{difference.aiAnalysis.businessImpact}</p>
                </div>
              )}
              
              {difference.aiAnalysis.technicalDetails.length > 0 && (
                <div className="text-sm text-gray-600">
                  <h5 className="font-medium mb-1">Technical Details:</h5>
                  <ul className="space-y-1">
                    {difference.aiAnalysis.technicalDetails.map((detail, detailIndex) => (
                      <li key={detailIndex} className="flex items-start space-x-1">
                        <span className="text-gray-400 mt-1">•</span>
                        <span>{detail}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

export default AnalysisReport;

import axios from 'axios';
import { DocumentComparisonResult } from '../types/document';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120000, // 2 minutes for document processing
});

export const compareDocuments = async (
  document1: File,
  document2: File,
  documentType: string = 'other',
  documentDescription?: string
): Promise<DocumentComparisonResult> => {
  const formData = new FormData();
  formData.append('document1', document1);
  formData.append('document2', document2);
  formData.append('document_type', documentType);
  if (documentDescription) {
    formData.append('document_description', documentDescription);
  }

  const response = await api.post<DocumentComparisonResult>('/compare-documents', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });

  return response.data;
};

export const healthCheck = async (): Promise<{ status: string; version: string }> => {
  const response = await api.get('/health');
  return response.data;
};

# Copilot Instructions for MirrorMatch

## Project Overview
MirrorMatch is a full-stack application for intelligent document comparison and review, focused on financial and investment reports. It consists of:
- **Backend (Python/FastAPI)**: Handles document ingestion, page-type classification, difference analysis, and optional Excel/PDF backup integration.
- **Frontend (React/TypeScript)**: Provides document upload, review, and visualization interfaces.

## Key Architectural Patterns
- **Backend analyzers** (`backend/analyzers/`): Each analyzer (e.g., `investment_options_analyzer.py`, `base_analyzer.py`) processes specific page types or document sections. Shared logic is abstracted in `base_analyzer.py`.
- **Models** (`backend/models.py`): Defines core data structures (e.g., `DocumentDifference`, `DocumentComparisonResult`) using Pydantic. These are mirrored in frontend TypeScript types (`frontend/src/types/document.ts`).
- **PDF/Excel utilities** (`backend/utils/`): Custom logic for extracting, repairing, and matching document elements. Notable: `pdf_utils.py` (PDF parsing/fixes), `excel_loader_seeded.py` (Excel sheet selection via AA seeds).
- **AA Shared Cache** (`backend/analyzers/aa_shared.py`): In-memory store for asset allocation (AA) rows, accessible across analyzers.

## Developer Workflows
- **Backend**
  - Start API server: `uvicorn backend.api:app --reload`
  - Install dependencies: `pip install -r backend/requirements.txt`
  - Main endpoints:
    - `/api/compare`: Compare two documents (draft vs previous quarter)
    - `/api/review-with-backup`: Compare with additional backup files (Excel/PDF)
    - `/api/aa-latest`: Fetch latest AA extract
    - `/api/health`: Health check
- **Frontend**
  - Start dev server: `npm start` in `frontend/`
  - Build: `npm run build`
  - API base URL: Set `REACT_APP_API_URL` in environment for backend connection

## Project-Specific Conventions
- **Element normalization**: Use `_norm()` helpers for robust string matching (see analyzers/utilities).
- **Page number detection**: Footer-based logic in `base_analyzer.py` for reliable page mapping.
- **Difference types and significance**: Use enums (`DifferenceType`, `Significance`) consistently across backend and frontend.
- **AA page types**: Liberal allow-list in analyzers for asset allocation detection.
- **PDF text repair**: Custom fixes for common PDF parsing issues in `pdf_utils.py`.

## Integration Points
- **Frontend-backend contract**: TypeScript interfaces in `frontend/src/types/document.ts` match backend Pydantic models.
- **Excel/PDF backup ingestion**: Optional, invoked via `/api/review-with-backup` endpoint.
- **OpenAI integration**: Used for AI analysis (see requirements, not always enabled).

## Example: Adding a New Analyzer
1. Inherit from `BasePageAnalyzer` in `backend/analyzers/`
2. Implement page-type detection and element extraction logic
3. Register analyzer in API logic if needed
4. Update frontend types if new data structures are introduced

## References
- Backend: `backend/api.py`, `backend/models.py`, `backend/analyzers/`
- Frontend: `frontend/src/types/document.ts`, `frontend/src/utils/api.ts`
- Utilities: `backend/utils/pdf_utils.py`, `backend/utils/excel_loader_seeded.py`

---
For questions or unclear conventions, review referenced files or ask for clarification. Please suggest improvements if you find missing or outdated instructions.

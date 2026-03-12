# MirrorMatch

A document comparison tool for financial fund manager presentations. Upload two PDFs — a draft and a reference — and MirrorMatch classifies each page by type, extracts structured data, and produces a detailed diff report with AI-powered analysis of what changed and why it matters.

## What It Does

- Classifies pages by type: title, table of contents, asset allocation, manager rankings, investment options, market environment, yearly returns, and more
- Extracts structured data from each page type using dedicated analyzers
- Compares the draft against the reference document page by page
- Uses OpenAI to assess differences and their business impact
- Supports Excel backup files for canonical fund name validation
- Provides a React frontend with side-by-side PDF viewing and a review panel

## Tech Stack

- **Backend:** Python, FastAPI, pdfplumber, pandas, openpyxl
- **AI:** OpenAI API (difference analysis)
- **Matching:** fuzzywuzzy, python-Levenshtein
- **Frontend:** React, TypeScript, Tailwind CSS
- **PDF Viewing:** pdfjs-dist

## Setup

### Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your OPENAI_API_KEY to .env
uvicorn api:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env
# Confirm REACT_APP_API_URL matches your backend port
npm start
```

Visit `http://localhost:3000`.

## Environment Variables

**Backend (`.env`):**

| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | Your OpenAI API key |
| `MAX_FILE_SIZE` | Upload size limit in bytes (default 52428800 = 50MB) |
| `UPLOAD_DIR` | Directory for uploaded files (default `uploads`) |
| `TEMP_DIR` | Directory for temporary files (default `temp`) |
| `OPENAI_MODEL` | Model to use for analysis (default `gpt-3.5-turbo`) |
| `ASSET_DEBUG` | Set to `1` to enable asset extraction debug output |

**Frontend (`.env`):**

| Variable | Description |
|---|---|
| `REACT_APP_API_URL` | Backend API base URL (default `http://localhost:8000`) |

## Features

- Specialized analyzers for 10+ financial page types
- Fuzzy fund name matching to handle minor variations across documents
- Excel integration for validating fund names against a canonical list
- Confidence scoring on extracted data
- Peer review workflow in the UI
- Batch AI analysis for efficiency

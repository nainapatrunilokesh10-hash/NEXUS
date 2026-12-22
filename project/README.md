# NEXUS Research Intelligence Platform

AI-assisted research intelligence platform that transforms uploaded research paper PDFs into structured **Research DNA** fingerprints, traceable evidence, cross-paper comparisons, interactive knowledge graphs, corpus-scoped opportunities, and exportable reports.

## Features

- **Auth & Isolation** — JWT authentication (`/api/v1/auth/register`, `/login`, `/token`, `/me`) with strict per-user data isolation.
- **Multi-PDF Pipeline** — Batch upload with SHA-256 deduplication, PyMuPDF + pdfplumber extraction, optional OCR fallback, academic section detection, status polling, reprocessing, and deletion.
- **Research DNA & Extraction** — Structured scientific fingerprints (problem, objective, methodology, algorithms, datasets, metrics, findings, limitations, future directions) via optional LLM or deterministic local heuristics.
- **Cross-Paper Comparison Studio** — TF-IDF (or optional Sentence-Transformers) cosine similarity matrix, K-Means topic clusters, entity frequencies, repeated limitations, conflict candidates, and semantic search.
- **Knowledge Graph Explorer** — Paper and concept nodes, typed relationships, filtering by relationship type, topology metrics (`networkx` or built-in adjacency BFS fallback), and node neighborhood inspection.
- **Evidence Explorer & Grounded Q&A** — Filterable source passages with page references, epistemic tier badges, and grounded Q&A that abstains when evidence is absent.
- **Opportunities & Hypotheses** — Corpus-scoped underrepresented area discovery and future research hypothesis generation (`requires_human_validation=True`).
- **Demo Corpus & Export** — One-click 3-paper demo corpus loader (`POST /api/v1/papers/load-demo`) and downloadable Markdown/JSON reports (`GET /api/v1/export/report`).

## Quick Start (PowerShell)

### 1. Backend
```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- API Docs: http://127.0.0.1:8000/docs
- Health Check: http://127.0.0.1:8000/api/v1/health

### 2. Frontend
```powershell
cd frontend
npm install
npm run dev
```
- Web App: http://127.0.0.1:5173/ (proxies `/api` → `http://127.0.0.1:8000`)

### 3. Tests & Build
```powershell
# Backend tests (all phases)
cd backend
..\.venv\Scripts\python.exe -m pytest tests -v --tb=short

# Frontend production build
cd frontend
npm run build
```

## Configuration

Copy `.env.example` to `.env` to customize settings:
- `JWT_SECRET_KEY` — Recommended for persistent login tokens across server restarts.
- `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` — Optional external LLM (`openai`, `anthropic`, `gemini`, `ollama`, `groq`). When unset, NEXUS runs in deterministic local heuristic mode.

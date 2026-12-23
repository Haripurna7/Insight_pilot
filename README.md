# InsightPilot

A real-data business investigation platform. This first release implements the data foundation:
- FastAPI backend
- DuckDB analytical engine
- CSV upload and profiling
- Olist multi-table ingestion
- SQL-backed investigation metrics
- React + TypeScript frontend
- Docker Compose for PostgreSQL metadata storage

## Requirements
- Python 3.12+
- Node.js 20+ (LTS)
- Git
- Docker Desktop (optional for PostgreSQL; local DuckDB mode works without it)

## 1. Configure
Copy `.env.example` to `.env`. Do not commit `.env`.

## 2. Backend (PowerShell)
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload
```
API: http://127.0.0.1:8000
Swagger: http://127.0.0.1:8000/docs

## 3. Frontend (second terminal)
```powershell
cd frontend
npm install
npm run dev
```
Frontend: http://localhost:5173

## 4. Load Olist data
Download the original dataset from:
https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce

Extract the CSV files into `data/raw/olist/`. Then call:
```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/datasets/olist/load
```
The loader discovers CSV files and loads them into DuckDB. It does not modify source CSVs.

## 5. Upload a CSV
Use the frontend upload page or:
```powershell
curl.exe -F "file=@your_data.csv" http://127.0.0.1:8000/api/v1/datasets/upload
```

## 6. Initial investigation endpoints
- `GET /api/v1/health`
- `GET /api/v1/datasets`
- `POST /api/v1/datasets/olist/load`
- `POST /api/v1/datasets/upload`
- `GET /api/v1/analytics/overview`
- `GET /api/v1/analytics/delivery-performance`
- `GET /api/v1/analytics/review-drivers`

## Data integrity
Olist is historical, anonymized Brazilian marketplace data from 2016–2018. It is licensed CC BY-NC-SA 4.0. Review the source license before redistribution or commercial use. Do not describe Olist as live/current company data.

## Development status
This repository is a runnable foundation, not a claim that all planned AI/RAG features are already implemented. Add those in subsequent milestones with tests and source traceability.

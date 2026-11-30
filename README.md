# Sentinel — Telemetry-First CCTV Behavioral Intelligence Platform

[![Python](https://img.shields.io/badge/Python-3.11+-blue?style=flat-square&logo=python)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com/)
[![YOLOv8](https://img.shields.io/badge/YOLOv8-Ultralytics-00FFFF?style=flat-square)](https://ultralytics.com)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer_Vision-5C3EE8?style=flat-square&logo=opencv)](https://opencv.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?style=flat-square&logo=postgresql)](https://www.postgresql.org/)

> **Sentinel** is an event-driven CCTV surveillance intelligence platform. Instead of streaming raw video to LLMs, Sentinel converts video streams into structured geometric body telemetry, fuses evidence using Dempster-Shafer evidential theory, and generates audit-ready investigation timelines and searchable behavioral telemetry logs.

---

## 🏗️ Architecture & Dataflow

```
   ┌─────────────────────────────────────────────────────────┐
   │                Video Stream / File Source               │
   └────────────────────────────┬────────────────────────────┘
                                │
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │                 Perception Engine                       │
   │  - YOLOv8 Person & Pose Detection                       │
   │  - IoU Spatial Entity Tracking & ReID                     │
   │  - Geometric Telemetry Extraction (BodyTelemetry)       │
   └────────────────────────────┬────────────────────────────┘
                                │
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │              Behavioral Intelligence Engine             │
   │  - Dempster-Shafer Evidential Fusion & State Masses    │
   │  - Zone Constraint Polygons & Suppression Rules         │
   │  - Temporal Evidence Accumulator & Interaction Graph     │
   └────────────────────────────┬────────────────────────────┘
                                │
                                ▼
   ┌────────────────────────────┴────────────────────────────┐
   │                Semantic Synthesis Engine                │
   │  - Gemini LLM Timeline Narration (Structured Telemetry) │
   │  - PostgreSQL + pgvector Spatial Telemetry Storage       │
   │  - Redis Streams Queue & SOC Dashboard Interface        │
   └─────────────────────────────────────────────────────────┘
```

---

## ✨ Key Features

* **Privacy-Preserving Telemetry**: Extracts lightweight coordinate trajectories (`BodyTelemetry` schema) without storing or transmitting raw biometric frames to external LLMs.
* **Dempster-Shafer Evidential Fusion**: Mathematical framework combining uncertain sensors (pose, movement speed, zone interaction) into aggregated incident belief masses.
* **Zone Polygon Configuration**: Custom normalized coordinate polygons supporting loitering, intrusion, and area suppression rules.
* **Audit-Ready SOC Dashboard**: Built-in security operations center frontend with incident filtering, operator feedback loops, and semantic trajectory search.

---

## 🛠️ Tech Stack

* **Core Language**: Python 3.11+
* **Computer Vision**: OpenCV, YOLOv8, PyTorch
* **Backend API**: FastAPI, Uvicorn, Pydantic
* **Database & Queue**: PostgreSQL (pgvector extension), Redis Streams
* **Orchestration**: Docker Compose, Alembic

---

## 🚀 Getting Started

### 1. Environment Setup

```bash
cp .env.example .env
# Configure GEMINI_API_KEY and SENTINEL_API_KEY inside .env
```

### 2. Launch with Docker Compose

```bash
docker compose up --build
```

Services exposed:
* **PostgreSQL (pgvector)**: `localhost:5432`
* **Redis**: `localhost:6379`
* **Sentinel API & Dashboard**: `localhost:8000`

### 3. Local Development Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r sentinel/requirements.txt
docker compose up db redis -d
alembic upgrade head
python start.py
```

---

## 📡 API Reference

### Ingest Video Source

```bash
curl -X POST http://localhost:8000/api/ingest \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your_api_key_here" \
  -d '{"source": "/app/videos/sample.mp4"}'
```

### Natural Language Incident Search

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your_api_key_here" \
  -d '{"query": "loitering near entrance after 10 PM", "limit": 20}'
```

---

## ⚙️ Configuration Parameters

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `TARGET_ANALYSIS_FPS` | `10` | Frame sampling rate for trajectory analysis |
| `EVIDENCE_SURFACE_THRESHOLD` | `0.65` | Dempster-Shafer evidential mass required to surface incident |
| `BASELINE_CALIBRATION_SEC` | `60` | Initial baseline scene dynamics calibration window |
| `REID_SIMILARITY_THRESHOLD` | `0.82` | Trajectory re-identification spatial vector similarity threshold |

---

## 📄 License

MIT License © [Vedant Bodekar](https://github.com/Vedant2330)

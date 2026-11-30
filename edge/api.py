"""
FastAPI backend for CCTV event retrieval and clip serving.

This module uses sqlite3 directly (no ORM) and exposes:
1. GET /events - paginated, filterable, sortable event list.
2. GET /clip/{event_id} - stream clip file for an event.
3. GET /snapshot/{event_id} - return snapshot image for an event.
"""

from datetime import datetime
import json
from math import ceil
from pathlib import Path
import sqlite3
import subprocess
from typing import List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware


app = FastAPI(title="CCTV Events API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Resolve paths from project root so relative clip paths and DB path stay stable.
BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "events" / "events.db"
DASHBOARD_DIR = BASE_DIR / "dashboard"

# Serve dashboard static files
app.mount("/dashboard", StaticFiles(directory=str(DASHBOARD_DIR), html=True), name="dashboard")


@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    """Serve the Sentinel Cyber-SOC dashboard at root."""
    dashboard_file = DASHBOARD_DIR / "index.html"
    return HTMLResponse(content=dashboard_file.read_text(encoding="utf-8"))


class EventBase(BaseModel):
    id: str
    timestamp: datetime
    zone: str
    duration: float
    avg_speed: float
    clip_path: str
    risk_level: Optional[str] = "LOW"
    summary: Optional[str] = ""
    camera: Optional[str] = ""
    event_type: Optional[str] = ""
    objects_detected: Optional[str] = "[]"
    people_count: Optional[int] = 1
    confidence: Optional[float] = 0.0
    reasoning: Optional[str] = ""
    posture_history: Optional[str] = "[]"
    interactions: Optional[str] = "[]"
    scene_graph: Optional[str] = "[]"
    videodb_semantic: Optional[str] = "{}"
    floor_evidence: Optional[str] = "{}"
    interaction_graph: Optional[str] = "{}"
    scene_anomaly: Optional[str] = "{}"
    track_memory: Optional[str] = "[]"
    behavioral_timeline: Optional[str] = "{}"


class EventResponse(EventBase):
    clip_url: str
    snapshot_url: str


class PaginationMeta(BaseModel):
    page: int
    limit: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool

class StartFeedRequest(BaseModel):
    video: str

VIDEO_DIR = BASE_DIR / "videos"


class PaginatedEventsResponse(BaseModel):
    data: List[EventResponse]
    pagination: PaginationMeta


def _get_connection() -> sqlite3.Connection:
    """Return a sqlite connection configured for dict-style row access."""
    if not DB_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Database not found at {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    _ensure_behavioral_timeline_column(conn)
    return conn


def _ensure_behavioral_timeline_column(conn: sqlite3.Connection) -> None:
    """Small read-path migration for the new replay/timeline API field."""
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='events';"
    ).fetchone()
    if not table:
        return
    rows = conn.execute("PRAGMA table_info(events);").fetchall()
    if not any(str(row["name"]) == "behavioral_timeline" for row in rows):
        conn.execute("ALTER TABLE events ADD COLUMN behavioral_timeline TEXT DEFAULT '{}'")
        conn.commit()


def _events_table_has_column(conn: sqlite3.Connection, column_name: str) -> bool:
    """Check whether the events table currently contains the requested column."""
    rows = conn.execute("PRAGMA table_info(events);").fetchall()
    return any(str(row["name"]) == column_name for row in rows)


def _build_filters(zone: Optional[str], date: Optional[str]) -> tuple[str, list]:
    """
    Build SQL WHERE clause and positional parameters for optional filters.
    Date filtering is done as prefix matching against ISO timestamp text.
    """
    filters: list[str] = []
    params: list[str] = []

    if zone:
        filters.append("zone = ?")
        params.append(zone)

    if date:
        filters.append("timestamp LIKE ?")
        params.append(f"{date}%")

    if not filters:
        return "", params

    return f" WHERE {' AND '.join(filters)}", params


def _parse_timestamp(value: str) -> datetime:
    """Convert DB ISO timestamp string into datetime for API response."""
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # Support a common variant ending with "Z".
        if value.endswith("Z"):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        raise HTTPException(status_code=500, detail=f"Invalid timestamp format in DB: {value}")


def _json_loads(value, default):
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _extract_behavioral_timeline(row: sqlite3.Row) -> dict:
    row_keys = row.keys()
    timeline = _json_loads(
        row["behavioral_timeline"] if "behavioral_timeline" in row_keys else "{}",
        {},
    )
    if timeline.get("events") or timeline.get("replay_markers"):
        return timeline

    videodb_semantic = _json_loads(
        row["videodb_semantic"] if "videodb_semantic" in row_keys else "{}",
        {},
    )
    timeline = videodb_semantic.get("behavioral_timeline", {})
    if isinstance(timeline, dict) and (timeline.get("events") or timeline.get("replay_markers")):
        return timeline

    interaction_graph = _json_loads(
        row["interaction_graph"] if "interaction_graph" in row_keys else "{}",
        {},
    )
    timeline = interaction_graph.get("behavioral_timeline", {})
    if isinstance(timeline, dict):
        return timeline
    return {}


def _timeline_query_match(query: str, timeline_payload: str | dict) -> tuple[bool, str, dict]:
    try:
        from sentinel.intelligence.event_engine import lookup_replay_markers

        result = lookup_replay_markers(timeline_payload, query, limit=1)
    except Exception:
        return False, "", {}
    matches = result.get("matches", [])
    if not matches:
        return False, "", result
    marker = matches[0].get("replay_marker", {})
    label = marker.get("label", "behavioral event")
    timestamp = marker.get("timestamp", "00:00")
    return True, f"Behavioral timeline matched {label} at {timestamp}.", result


@app.get("/events", response_model=PaginatedEventsResponse)
def get_events(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1),
    sort_by: Literal["timestamp", "duration"] = "timestamp",
    order: Literal["asc", "desc"] = "desc",
    zone: Optional[str] = None,
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> PaginatedEventsResponse:
    """
    Return paginated events with optional zone/date filters.
    Uses a dedicated COUNT query for pagination metadata and a data query
    with LIMIT/OFFSET for page results.
    """
    # Safe mapping prevents SQL injection in ORDER BY fragments.
    sort_column_map = {
        "timestamp": "timestamp",
        "duration": "duration",
    }
    sort_column = sort_column_map[sort_by]
    sort_order = "ASC" if order == "asc" else "DESC"

    where_clause, filter_params = _build_filters(zone=zone, date=date)
    offset = (page - 1) * limit

    count_sql = f"SELECT COUNT(*) AS total FROM events{where_clause};"
    data_sql = (
        f"SELECT id, timestamp, zone, duration, avg_speed, clip_path, risk_level, summary, camera, event_type, objects_detected, people_count, confidence, reasoning, posture_history, interactions, scene_graph, videodb_semantic, floor_evidence, interaction_graph, scene_anomaly, track_memory, behavioral_timeline "
        f"FROM events{where_clause} "
        f"ORDER BY {sort_column} {sort_order} "
        f"LIMIT ? OFFSET ?;"
    )

    try:
        with _get_connection() as conn:
            total_row = conn.execute(count_sql, filter_params).fetchone()
            total_items = int(total_row["total"]) if total_row else 0

            rows = conn.execute(data_sql, [*filter_params, limit, offset]).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    events: List[EventResponse] = []
    for row in rows:
        event_id = str(row["id"])  # id column is TEXT by schema.
        
        # Safely handle missing columns during migration/first load
        risk_level = "LOW"
        if "risk_level" in row.keys() and row["risk_level"]:
            risk_level = str(row["risk_level"])
            
        summary = ""
        if "summary" in row.keys() and row["summary"]:
            summary = str(row["summary"])
            
        confidence = 0.0
        if "confidence" in row.keys() and row["confidence"] is not None:
            confidence = float(row["confidence"])
            
        reasoning = ""
        if "reasoning" in row.keys() and row["reasoning"]:
            reasoning = str(row["reasoning"])
            
        posture_history = "[]"
        if "posture_history" in row.keys() and row["posture_history"]:
            posture_history = str(row["posture_history"])
            
        interactions = "[]"
        if "interactions" in row.keys() and row["interactions"]:
            interactions = str(row["interactions"])
            
        scene_graph = "[]"
        if "scene_graph" in row.keys() and row["scene_graph"]:
            scene_graph = str(row["scene_graph"])

        videodb_semantic = "{}"
        if "videodb_semantic" in row.keys() and row["videodb_semantic"]:
            videodb_semantic = str(row["videodb_semantic"])
            
        floor_evidence = "{}"
        if "floor_evidence" in row.keys() and row["floor_evidence"]:
            floor_evidence = str(row["floor_evidence"])

        interaction_graph = "{}"
        if "interaction_graph" in row.keys() and row["interaction_graph"]:
            interaction_graph = str(row["interaction_graph"])

        scene_anomaly = "{}"
        if "scene_anomaly" in row.keys() and row["scene_anomaly"]:
            scene_anomaly = str(row["scene_anomaly"])

        track_memory = "[]"
        if "track_memory" in row.keys() and row["track_memory"]:
            track_memory = str(row["track_memory"])

        behavioral_timeline = "{}"
        if "behavioral_timeline" in row.keys() and row["behavioral_timeline"]:
            behavioral_timeline = str(row["behavioral_timeline"])

        events.append(
            EventResponse(
                id=event_id,
                timestamp=_parse_timestamp(str(row["timestamp"])),
                zone=str(row["zone"]),
                duration=float(row["duration"]),
                avg_speed=float(row["avg_speed"]) if row["avg_speed"] is not None else 0.0,
                clip_path=str(row["clip_path"]),
                risk_level=risk_level,
                summary=summary,
                camera=str(row["camera"]) if "camera" in row.keys() and row["camera"] else "",
                event_type=str(row["event_type"]) if "event_type" in row.keys() and row["event_type"] else "",
                objects_detected=str(row["objects_detected"]) if "objects_detected" in row.keys() and row["objects_detected"] else "[]",
                people_count=int(row["people_count"]) if "people_count" in row.keys() and row["people_count"] is not None else 1,
                confidence=confidence,
                reasoning=reasoning,
                posture_history=posture_history,
                interactions=interactions,
                scene_graph=scene_graph,
                videodb_semantic=videodb_semantic,
                floor_evidence=floor_evidence,
                interaction_graph=interaction_graph,
                scene_anomaly=scene_anomaly,
                track_memory=track_memory,
                behavioral_timeline=behavioral_timeline,
                clip_url=f"/clip/{event_id}",
                snapshot_url=f"/snapshot/{event_id}",
            )
        )

    total_pages = ceil(total_items / limit) if total_items > 0 else 0

    pagination = PaginationMeta(
        page=page,
        limit=limit,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1 and total_pages > 0,
    )

    return PaginatedEventsResponse(data=events, pagination=pagination)


@app.get("/clip/{event_id}")
def get_clip(event_id: str):
    """
    Return the clip file associated with an event ID.
    Supports both absolute and project-relative clip paths in DB.
    """
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT clip_path FROM events WHERE id = ?;",
                (event_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")

    clip_path = Path(str(row["clip_path"]))
    if not clip_path.is_absolute():
        clip_path = BASE_DIR / clip_path

    if not clip_path.exists() or not clip_path.is_file():
        raise HTTPException(status_code=404, detail="Clip file not found")

    return FileResponse(
        path=str(clip_path),
        media_type="video/mp4",
        headers={"Content-Disposition": "inline"}
    )


@app.get("/snapshot/{event_id}")
def get_snapshot(event_id: str):
    """Return the snapshot image associated with an event ID."""
    try:
        with _get_connection() as conn:
            if not _events_table_has_column(conn, "snapshot_path"):
                raise HTTPException(status_code=404, detail="Snapshot not available")
            row = conn.execute(
                "SELECT snapshot_path FROM events WHERE id = ?;",
                (event_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")

    snapshot_value = row["snapshot_path"]
    if snapshot_value is None or str(snapshot_value).strip() == "":
        raise HTTPException(status_code=404, detail="Snapshot not available")

    snapshot_path = Path(str(snapshot_value))
    if not snapshot_path.is_absolute():
        snapshot_path = BASE_DIR / snapshot_path

    if not snapshot_path.exists() or not snapshot_path.is_file():
        raise HTTPException(status_code=404, detail="Snapshot file not found")

    return FileResponse(
        path=str(snapshot_path),
        media_type="image/jpeg",
        headers={"Content-Disposition": "inline"}
    )


@app.get("/events/{event_id}/behavioral-timeline")
def get_behavioral_timeline(event_id: str):
    """Return standardized behavioral events, evidence chains, and replay markers."""
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT behavioral_timeline, videodb_semantic, interaction_graph FROM events WHERE id = ?;",
                (event_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")

    return {
        "event_id": event_id,
        "behavioral_timeline": _extract_behavioral_timeline(row),
    }


@app.get("/events/{event_id}/replay-query")
def replay_query(event_id: str, query: str = Query(..., min_length=1)):
    """Resolve a natural-language replay query to behavioral timeline markers."""
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT behavioral_timeline, videodb_semantic, interaction_graph FROM events WHERE id = ?;",
                (event_id,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")

    from sentinel.intelligence.event_engine import lookup_replay_markers

    timeline = _extract_behavioral_timeline(row)
    result = lookup_replay_markers(timeline, query)
    result["event_id"] = event_id
    return result


@app.get("/replay/search")
def search_replay_markers(query: str = Query(..., min_length=1), limit: int = Query(25, ge=1, le=100)):
    """Search recent events for replay markers matching a temporal behavior query."""
    try:
        with _get_connection() as conn:
            rows = conn.execute(
                "SELECT id, behavioral_timeline, videodb_semantic, interaction_graph FROM events ORDER BY timestamp DESC LIMIT ?;",
                (limit,),
            ).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}") from exc

    from sentinel.intelligence.event_engine import lookup_replay_markers

    matches = []
    for row in rows:
        timeline = _extract_behavioral_timeline(row)
        result = lookup_replay_markers(timeline, query, limit=3)
        for match in result.get("matches", []):
            matches.append({
                "event_id": row["id"],
                "event": match.get("event", {}),
                "replay_marker": match.get("replay_marker", {}),
            })

    return {"query": query, "match_count": len(matches), "matches": matches}

@app.get("/videodb/events")
def get_videodb_events_api(limit: int = 50):
    """Return the latest video intelligence events from VideoDB."""
    try:
        from edge.database import get_videodb_events
        events = get_videodb_events(limit=limit)
        return {"data": events}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}")

ACTIVE_PROCESS = None

@app.get("/feeds")
def get_feeds():
    """Return list of available video feeds."""
    videos_dir = BASE_DIR / "videos"
    feeds = []
    if videos_dir.exists():
        for file in videos_dir.iterdir():
            if file.suffix.lower() in [".mp4", ".mov", ".avi"]:
                name = file.stem
                if "abuse" in name.lower():
                    feed_type = "Abuse Detection Feed"
                elif "normal" in name.lower():
                    feed_type = "Lobby Feed"
                else:
                    feed_type = "Reception Feed"
                
                status = "active" if ACTIVE_PROCESS and ACTIVE_PROCESS.get("id") == file.name else "idle"
                feeds.append({
                    "id": file.name,
                    "name": name,
                    "type": feed_type,
                    "path": str(file),
                    "status": status
                })
    return {"data": feeds}

@app.post("/start-feed")
def start_feed(request: StartFeedRequest):
    """Set the active feed, clear previous events, and start processing."""
    global ACTIVE_PROCESS
    
    video_path = VIDEO_DIR / request.video
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video not found")
        
    print("[INFO] Feed selected")
    print(f"[INFO] Opening video: {video_path}")
    
    # Kill previous process
    if ACTIVE_PROCESS and ACTIVE_PROCESS["process"].poll() is None:
        print("[INFO] Feed stopped")
        ACTIVE_PROCESS["process"].terminate()
        try:
            ACTIVE_PROCESS["process"].wait(timeout=3)
        except subprocess.TimeoutExpired:
            ACTIVE_PROCESS["process"].kill()
        
    # Clear previous events
    try:
        with _get_connection() as conn:
            conn.execute("DELETE FROM events")
            conn.commit()
    except Exception as e:
        print(f"Error clearing events: {e}")
        
    print("[INFO] Detection started")
    
    # Start new process
    try:
        # Use venv python if available, else fallback to system python
        python_exe = str(BASE_DIR / "venv" / "bin" / "python")
        if not (BASE_DIR / "venv" / "bin" / "python").exists():
            python_exe = "python"
        process = subprocess.Popen([python_exe, "edge/loitering.py", str(video_path)], cwd=str(BASE_DIR))
        ACTIVE_PROCESS = {"id": request.video, "process": process}
        return {"status": "success", "message": f"Started processing {request.video}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start process: {e}")


# ── Import UploadFile at module level for the analyze-video endpoint ──────────
from fastapi import UploadFile, File as FastAPIFile

@app.post("/analyze-video")
async def analyze_video_real(
    video: Optional[UploadFile] = FastAPIFile(None),
    file: Optional[UploadFile] = FastAPIFile(None),
):
    """
    Accept a video file upload as multipart/form-data (field name 'video' OR 'file').
    Runs Google Gemini Files API vision analysis and returns structured JSON:

      {
        "status": "ok",
        "summary": str,
        "risk_level": "LOW" | "MEDIUM" | "HIGH",
        "confidence": float,
        "event_type": str,
        "reasoning": [str, ...],
        "timeline": [str, ...],
        "people_count": int,
        "review_priority": str,
        "scene_summary": str,
        "uncertainty_notes": str,
        "error": null
      }
    """
    upload = video or file
    return await _run_gemini_video_analysis(upload)




async def _run_gemini_video_analysis(upload) -> dict:
    """Core Gemini video analysis logic shared by /analyze-video endpoint."""
    import os
    import tempfile
    import mimetypes
    import json as _json

    if upload is None:
        raise HTTPException(
            status_code=422,
            detail="No video file received. Send multipart/form-data with field 'video' or 'file'.",
        )

    # --- Read upload ---
    try:
        file_bytes = await upload.read()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to read uploaded file: {exc}")

    if not file_bytes:
        raise HTTPException(status_code=422, detail="Uploaded file is empty.")

    original_name = getattr(upload, "filename", None) or "upload.mp4"
    suffix = Path(original_name).suffix.lower() or ".mp4"
    mime_type = mimetypes.guess_type(original_name)[0] or "video/mp4"

    print(f"[analyze-video] Received file: {original_name} ({len(file_bytes)} bytes, {mime_type})")

    # --- Gemini config ---
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env", override=True)
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        print("[analyze-video] GEMINI_API_KEY not set — returning diagnostic error")
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY not configured on server. Set it in .env.",
        )

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="google-generativeai package not installed on server.",
        )

    # --- Write to temp file (Gemini Files API needs a path) ---
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        print(f"[analyze-video] Uploading temp file to Gemini Files API: {tmp_path}")
        gemini_file = genai.upload_file(path=tmp_path, mime_type=mime_type)

        # Poll until ACTIVE
        import time
        for _ in range(30):
            status = genai.get_file(gemini_file.name).state.name
            if status == "ACTIVE":
                break
            if status == "FAILED":
                raise RuntimeError("Gemini file processing FAILED")
            time.sleep(2)
        else:
            raise RuntimeError("Gemini file did not become ACTIVE within timeout")

        print(f"[analyze-video] File ACTIVE. Running model inference...")

        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=(
                "You are a surveillance analysis AI. Analyze this CCTV video carefully. "
                "Be conservative — do not assume threat unless clear evidence exists. "
                "Return ONLY a valid JSON object, no markdown fences."
            ),
        )

        prompt = (
            "Analyze this CCTV surveillance video clip carefully. "
            "Identify all visible human activities, postures, interactions, and any anomalies. "
            "Return a JSON object with EXACTLY these fields:\n"
            "{\n"
            '  "summary": "1-3 sentence factual description of what is happening",\n'
            '  "review_priority": "none" | "watch" | "review" | "urgent",\n'
            '  "confidence": 0.0-1.0,\n'
            '  "event_type": "normal_activity" | "loitering" | "physical_altercation" | "crowd_gathering" | "fall_detected" | "review_required" | "inconclusive_observation",\n'
            '  "reasoning": ["reason 1", "reason 2", ...],\n'
            '  "timeline": ["00:00 - description", "00:05 - description", ...],\n'
            '  "people_count": integer,\n'
            '  "scene_summary": "brief scene context",\n'
            '  "uncertainty_notes": "what is unclear or ambiguous"\n'
            "}\n"
            "Do NOT return markdown. Return only the raw JSON object."
        )

        response = model.generate_content(
            [gemini_file, prompt],
            generation_config={"response_mime_type": "application/json", "temperature": 0.1},
        )

        raw_text = response.text.strip()
        print(f"[analyze-video] Gemini raw response ({len(raw_text)} chars): {raw_text[:200]}...")

        # Parse JSON
        try:
            result = _json.loads(raw_text)
        except _json.JSONDecodeError:
            # Try to extract JSON from text (sometimes Gemini wraps in markdown)
            import re
            m = re.search(r"\{.*\}", raw_text, re.DOTALL)
            if m:
                result = _json.loads(m.group(0))
            else:
                raise ValueError(f"Could not parse JSON from Gemini response: {raw_text[:300]}")

        # Normalize review_priority → risk_level
        review = (result.get("review_priority") or "watch").lower()
        risk_map = {"none": "LOW", "watch": "LOW", "review": "MEDIUM", "urgent": "HIGH"}
        risk_level = risk_map.get(review, "LOW")

        payload = {
            "status": "ok",
            "summary": result.get("summary", "Analysis complete."),
            "risk_level": risk_level,
            "review_priority": review,
            "confidence": float(result.get("confidence", 0.7)),
            "event_type": result.get("event_type", "inconclusive_observation"),
            "reasoning": result.get("reasoning", []),
            "timeline": result.get("timeline", []),
            "people_count": int(result.get("people_count", 1)),
            "scene_summary": result.get("scene_summary", ""),
            "uncertainty_notes": result.get("uncertainty_notes", ""),
            "error": None,
        }

        print(f"[analyze-video] Analysis complete. risk={risk_level}, confidence={payload['confidence']}")
        return payload

    except HTTPException:
        raise
    except Exception as exc:
        print(f"[analyze-video] Error during analysis: {exc}")
        raise HTTPException(status_code=500, detail=f"Gemini analysis failed: {str(exc)}")
    finally:
        # Clean up temp file
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@app.get("/health")
def health_check():
    """Simple health check endpoint for frontend connectivity probe."""
    import os
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env", override=True)
    return {
        "status": "ok",
        "gemini_key_set": bool(os.getenv("GEMINI_API_KEY")),
        "endpoints": ["/events", "/feeds", "/analyze-video", "/search", "/health"],
    }


@app.get("/search")
def search_events(query: str = Query(..., min_length=1)):
    """
    Search events using natural language.
    Utilizes Gemini to semantically match the user query against the structured metadata in the database.
    """
    import os
    import json
    import sqlite3
    
    # 1. Fetch recent events from database
    try:
        with _get_connection() as conn:
            # Load up to 100 recent events to reason over
            rows = conn.execute(
                "SELECT id, timestamp, zone, duration, avg_speed, risk_level, summary, event_type, people_count, posture_history, interactions, scene_graph, videodb_semantic, floor_evidence, interaction_graph, scene_anomaly, track_memory, behavioral_timeline FROM events ORDER BY timestamp DESC LIMIT 100;"
            ).fetchall()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database query failed: {exc}")
        
    if not rows:
        return {"data": [], "query": query, "message": "No events found in database to search."}

    # Convert rows to serializable dicts
    events_list = []
    for r in rows:
        events_list.append({
            "id": r["id"],
            "timestamp": r["timestamp"],
            "zone": r["zone"],
            "duration": r["duration"],
            "people_count": r["people_count"],
            "risk_level": r["risk_level"],
            "event_type": r["event_type"],
            "summary": r["summary"],
            "posture_history": r["posture_history"],
            "interactions": r["interactions"],
            "scene_graph": r["scene_graph"],
            "videodb_semantic": r["videodb_semantic"] if "videodb_semantic" in r.keys() else "{}",
            "floor_evidence": r["floor_evidence"] if "floor_evidence" in r.keys() else "{}",
            "interaction_graph": r["interaction_graph"] if "interaction_graph" in r.keys() else "{}",
            "scene_anomaly": r["scene_anomaly"] if "scene_anomaly" in r.keys() else "{}",
            "track_memory": r["track_memory"] if "track_memory" in r.keys() else "[]",
            "behavioral_timeline": r["behavioral_timeline"] if "behavioral_timeline" in r.keys() else "{}",
        })

    # 2. Call Gemini to perform semantic matching
    try:
        import google.generativeai as genai
        
        # Load environment variables from base dir
        from dotenv import load_dotenv
        load_dotenv(BASE_DIR / ".env")
        
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            print("[Search] GEMINI_API_KEY missing, using local search fallback.")
            return _local_search_fallback(query, events_list)

        genai.configure(api_key=api_key)
        system_instruction=(
            "You are the intelligent search indexing system for Sentinel, an enterprise AI surveillance platform.\n"
            "Your task is to match a user's natural language search query against a list of surveillance events with rich metadata.\n"
            "RULES:\n"
            "- Select only events that directly and objectively match the user's intent.\n"
            "- Utilize the floor_evidence, interaction_graph, scene_anomaly, and track_memory metrics to match advanced physical conditions.\n"
            "- Prefer behavioral_timeline replay markers for temporal queries like 'show destabilization moment' or 'show closest interaction'.\n"
            "- For queries like 'person lying on floor' or 'clips where someone fell', look for floor_evidence indicating 'floor_contact': true or posture crawling/lying/fallen.\n"
            "- For queries like 'individual following another person', inspect the interaction_graph for edges of type 'following/tailgating'.\n"
            "- For queries like 'show motion escalation', match rapid_convergence or motion_chaos_spike behavioral events.\n"
            "- For queries like 'people gathering near entrance', check the scene_anomaly congregation indicators, or count of active tracks.\n"
            "- For lowered posture near counters, use evidence_indicators (torso_lowered, counter_nearby) and possible_states (leaning, bending).\n"
            "- Avoid matching on deprecated threat labels; use floor_proximity_confidence, possible_states, and evidence_indicators.\n"
            "- Return a JSON object with a single key 'matches' containing an array of objects. Each object must have:\n"
            "  1. 'id': the exact string event ID.\n"
            "  2. 'reason': a brief 1-sentence explanation of why it matches."
        )
        
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=system_instruction
        )
        
        prompt = (
            f"User Search Query: \"{query}\"\n\n"
            f"CCTV Events Database:\n{json.dumps(events_list, indent=2)}\n\n"
            f"Output must follow the JSON schema:\n"
            f"{{\n"
            f"  \"matches\": [\n"
            f"    {{\n"
            f"      \"id\": \"event_id_string\",\n"
            f"      \"reason\": \"1-sentence match explanation (string)\"\n"
            f"    }}\n"
            f"  ]\n"
            f"}}"
        )
        
        response = model.generate_content(
            [prompt],
            generation_config={"response_mime_type": "application/json", "temperature": 0.1}
        )
        
        res_text = response.text.strip()
        search_res = json.loads(res_text)
        matches = search_res.get("matches", [])
        
        # Hydrate matching events with full responses (including stream URLs and advanced telemetry)
        matched_ids = {m["id"]: m["reason"] for m in matches}
        result_data = []
        for ev_dict in events_list:
            ev_id = ev_dict["id"]
            if ev_id in matched_ids:
                # Get the full event record
                with _get_connection() as conn:
                    row = conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone()
                    if row:
                        row_keys = row.keys()
                        result_data.append({
                            "id": ev_id,
                            "timestamp": _parse_timestamp(str(row["timestamp"])),
                            "zone": str(row["zone"]),
                            "duration": float(row["duration"]),
                            "avg_speed": float(row["avg_speed"]) if row["avg_speed"] is not None else 0.0,
                            "clip_path": str(row["clip_path"]),
                            "risk_level": str(row["risk_level"]) if "risk_level" in row_keys and row["risk_level"] else "LOW",
                            "summary": str(row["summary"]) if "summary" in row_keys and row["summary"] else "",
                            "camera": str(row["camera"]) if "camera" in row_keys and row["camera"] else "",
                            "event_type": str(row["event_type"]) if "event_type" in row_keys and row["event_type"] else "",
                            "objects_detected": str(row["objects_detected"]) if "objects_detected" in row_keys and row["objects_detected"] else "[]",
                            "people_count": int(row["people_count"]) if "people_count" in row_keys and row["people_count"] is not None else 1,
                            "confidence": float(row["confidence"]) if "confidence" in row_keys and row["confidence"] is not None else 0.0,
                            "reasoning": str(row["reasoning"]) if "reasoning" in row_keys and row["reasoning"] else "",
                            "posture_history": str(row["posture_history"]) if "posture_history" in row_keys and row["posture_history"] else "[]",
                            "interactions": str(row["interactions"]) if "interactions" in row_keys and row["interactions"] else "[]",
                            "scene_graph": str(row["scene_graph"]) if "scene_graph" in row_keys and row["scene_graph"] else "[]",
                            "videodb_semantic": str(row["videodb_semantic"]) if "videodb_semantic" in row_keys and row["videodb_semantic"] else "{}",
                            "floor_evidence": str(row["floor_evidence"]) if "floor_evidence" in row_keys and row["floor_evidence"] else "{}",
                            "interaction_graph": str(row["interaction_graph"]) if "interaction_graph" in row_keys and row["interaction_graph"] else "{}",
                            "scene_anomaly": str(row["scene_anomaly"]) if "scene_anomaly" in row_keys and row["scene_anomaly"] else "{}",
                            "track_memory": str(row["track_memory"]) if "track_memory" in row_keys and row["track_memory"] else "[]",
                            "behavioral_timeline": str(row["behavioral_timeline"]) if "behavioral_timeline" in row_keys and row["behavioral_timeline"] else "{}",
                            "clip_url": f"/clip/{ev_id}",
                            "snapshot_url": f"/snapshot/{ev_id}",
                            "search_match_reason": matched_ids[ev_id]
                        })
                        
        return {"data": result_data, "query": query}
        
    except Exception as e:
        print(f"[Search] Gemini search failed: {e}. Using local search fallback.")
        return _local_search_fallback(query, events_list)

def _local_search_fallback(query: str, events_list: list) -> dict:
    """Fallback search using keyword match in summary, zone, or event type."""
    import re
    q = query.lower()
    matched_events = []
    
    for ev in events_list:
        match = False
        reason = ""
        
        if q in str(ev["summary"]).lower():
            match = True
            reason = "Keyword matched event summary."
        elif q in str(ev["zone"]).lower():
            match = True
            reason = f"Keyword matched location: {ev['zone']}."
        elif q in str(ev["event_type"]).lower():
            match = True
            reason = f"Keyword matched event type: {ev['event_type']}."
        elif "fell" in q or "fall" in q:
            if "fallen" in str(ev["posture_history"]).lower() or "lying" in str(ev["posture_history"]).lower() or "high" in str(ev["risk_level"]).lower():
                match = True
                reason = "Matched lowered or floor-adjacent posture evidence."
        elif "people" in q or "person" in q:
            # Check for count query
            nums = re.findall(r'\d+', q)
            if nums:
                n = int(nums[0])
                if ev["people_count"] >= n:
                    match = True
                    reason = f"Contains at least {n} people (detected {ev['people_count']})."
        else:
            timeline_match, timeline_reason, _ = _timeline_query_match(
                query, ev.get("behavioral_timeline", "{}")
            )
            if timeline_match:
                match = True
                reason = timeline_reason

        if not match:
            timeline_match, timeline_reason, _ = _timeline_query_match(
                query, ev.get("behavioral_timeline", "{}")
            )
            if timeline_match:
                match = True
                reason = timeline_reason
                    
        if match:
            # Hydrate matching events
            ev_id = ev["id"]
            with _get_connection() as conn:
                row = conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone()
                if row:
                    row_keys = row.keys()
                    matched_events.append({
                        "id": ev_id,
                        "timestamp": _parse_timestamp(str(row["timestamp"])),
                        "zone": str(row["zone"]),
                        "duration": float(row["duration"]),
                        "avg_speed": float(row["avg_speed"]) if row["avg_speed"] is not None else 0.0,
                        "clip_path": str(row["clip_path"]),
                        "risk_level": str(row["risk_level"]) if "risk_level" in row_keys and row["risk_level"] else "LOW",
                        "summary": str(row["summary"]) if "summary" in row_keys and row["summary"] else "",
                        "camera": str(row["camera"]) if "camera" in row_keys and row["camera"] else "",
                        "event_type": str(row["event_type"]) if "event_type" in row_keys and row["event_type"] else "",
                        "objects_detected": str(row["objects_detected"]) if "objects_detected" in row_keys and row["objects_detected"] else "[]",
                        "people_count": int(row["people_count"]) if "people_count" in row_keys and row["people_count"] is not None else 1,
                        "confidence": float(row["confidence"]) if "confidence" in row_keys and row["confidence"] is not None else 0.0,
                        "reasoning": str(row["reasoning"]) if "reasoning" in row_keys and row["reasoning"] else "",
                        "posture_history": str(row["posture_history"]) if "posture_history" in row_keys and row["posture_history"] else "[]",
                        "interactions": str(row["interactions"]) if "interactions" in row_keys and row["interactions"] else "[]",
                        "scene_graph": str(row["scene_graph"]) if "scene_graph" in row_keys and row["scene_graph"] else "[]",
                        "videodb_semantic": str(row["videodb_semantic"]) if "videodb_semantic" in row_keys and row["videodb_semantic"] else "{}",
                        "floor_evidence": str(row["floor_evidence"]) if "floor_evidence" in row_keys and row["floor_evidence"] else "{}",
                        "interaction_graph": str(row["interaction_graph"]) if "interaction_graph" in row_keys and row["interaction_graph"] else "{}",
                        "scene_anomaly": str(row["scene_anomaly"]) if "scene_anomaly" in row_keys and row["scene_anomaly"] else "{}",
                        "track_memory": str(row["track_memory"]) if "track_memory" in row_keys and row["track_memory"] else "[]",
                        "behavioral_timeline": str(row["behavioral_timeline"]) if "behavioral_timeline" in row_keys and row["behavioral_timeline"] else "{}",
                        "clip_url": f"/clip/{ev_id}",
                        "snapshot_url": f"/snapshot/{ev_id}",
                        "search_match_reason": reason
                    })
    return {"data": matched_events, "query": query}

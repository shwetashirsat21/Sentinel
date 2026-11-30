import sqlite3
from datetime import datetime

DB_PATH = "events/events.db"


def insert_event(
    event_id, timestamp, zone, duration, avg_speed, clip_path, snapshot_path: str,
    risk_level: str = "LOW", summary: str = "", camera: str = "",
    event_type: str = "", objects_detected: str = "[]", people_count: int = 1,
    confidence: float = 0.0, reasoning: str = "", posture_history: str = "[]",
    interactions: str = "[]", scene_graph: str = "[]", videodb_semantic: str = "{}",
    floor_evidence: str = "{}", interaction_graph: str = "{}", scene_anomaly: str = "{}",
    track_memory: str = "[]", behavioral_timeline: str = "{}"
):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        timestamp TEXT,
        zone TEXT,
        duration REAL,
        avg_speed REAL,
        clip_path TEXT,
        snapshot_path TEXT,
        videodb_id TEXT,
        risk_level TEXT,
        summary TEXT,
        camera TEXT,
        event_type TEXT,
        objects_detected TEXT,
        people_count INTEGER,
        confidence REAL,
        reasoning TEXT,
        posture_history TEXT DEFAULT '[]',
        interactions TEXT DEFAULT '[]',
        scene_graph TEXT DEFAULT '[]',
        videodb_semantic TEXT DEFAULT '{}',
        floor_evidence TEXT DEFAULT '{}',
        interaction_graph TEXT DEFAULT '{}',
        scene_anomaly TEXT DEFAULT '{}',
        track_memory TEXT DEFAULT '[]',
        behavioral_timeline TEXT DEFAULT '{}'
    )
    """)

    existing_columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(events)").fetchall()
    }
    if "snapshot_path" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN snapshot_path TEXT")
    if "videodb_id" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN videodb_id TEXT")
    if "risk_level" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN risk_level TEXT DEFAULT 'LOW'")
    if "summary" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN summary TEXT DEFAULT ''")
    if "camera" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN camera TEXT DEFAULT ''")
    if "event_type" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN event_type TEXT DEFAULT ''")
    if "objects_detected" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN objects_detected TEXT DEFAULT '[]'")
    if "people_count" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN people_count INTEGER DEFAULT 1")
    if "confidence" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN confidence REAL DEFAULT 0.0")
    if "reasoning" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN reasoning TEXT DEFAULT ''")
    if "posture_history" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN posture_history TEXT DEFAULT '[]'")
    if "interactions" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN interactions TEXT DEFAULT '[]'")
    if "scene_graph" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN scene_graph TEXT DEFAULT '[]'")
    if "videodb_semantic" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN videodb_semantic TEXT DEFAULT '{}'")
    if "floor_evidence" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN floor_evidence TEXT DEFAULT '{}'")
    if "interaction_graph" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN interaction_graph TEXT DEFAULT '{}'")
    if "scene_anomaly" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN scene_anomaly TEXT DEFAULT '{}'")
    if "track_memory" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN track_memory TEXT DEFAULT '[]'")
    if "behavioral_timeline" not in existing_columns:
        cursor.execute("ALTER TABLE events ADD COLUMN behavioral_timeline TEXT DEFAULT '{}'")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS videodb_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        video_id TEXT,
        query TEXT,
        start_time REAL,
        end_time REAL,
        clip_url TEXT,
        timestamp_created TEXT
    )
    """)

    cursor.execute("""
    INSERT INTO events (
        id,
        timestamp,
        zone,
        duration,
        avg_speed,
        clip_path,
        snapshot_path,
        risk_level,
        summary,
        camera,
        event_type,
        objects_detected,
        people_count,
        confidence,
        reasoning,
        posture_history,
        interactions,
        scene_graph,
        videodb_semantic,
        floor_evidence,
        interaction_graph,
        scene_anomaly,
        track_memory,
        behavioral_timeline
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        event_id,
        timestamp.isoformat(),
        zone,
        duration,
        avg_speed,
        clip_path,
        snapshot_path,
        risk_level,
        summary,
        camera,
        event_type,
        objects_detected,
        people_count,
        confidence,
        reasoning,
        posture_history,
        interactions,
        scene_graph,
        videodb_semantic,
        floor_evidence,
        interaction_graph,
        scene_anomaly,
        track_memory,
        behavioral_timeline
    ))

    conn.commit()
    conn.close()


def insert_videodb_event(video_id, query, start_time, end_time, clip_url, summary, searchable_text, title=""):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS videodb_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        video_id TEXT,
        query TEXT,
        title TEXT,
        start_time REAL,
        end_time REAL,
        clip_url TEXT,
        summary TEXT,
        searchable_text TEXT,
        timestamp_created TEXT
    )
    """)
    
    # Handle schema migration safely
    existing_columns = {row[1] for row in cursor.execute("PRAGMA table_info(videodb_events)").fetchall()}
    if "summary" not in existing_columns:
        cursor.execute("ALTER TABLE videodb_events ADD COLUMN summary TEXT")
    if "searchable_text" not in existing_columns:
        cursor.execute("ALTER TABLE videodb_events ADD COLUMN searchable_text TEXT")
    if "title" not in existing_columns:
        cursor.execute("ALTER TABLE videodb_events ADD COLUMN title TEXT")

    cursor.execute("""
    INSERT INTO videodb_events (video_id, query, title, start_time, end_time, clip_url, summary, searchable_text, timestamp_created)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        video_id,
        query,
        title,
        start_time,
        end_time,
        clip_url,
        summary,
        searchable_text,
        datetime.utcnow().isoformat()
    ))
    conn.commit()
    conn.close()

def get_videodb_events(limit=50):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Check if table exists
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='videodb_events';")
    if not cursor.fetchone():
        return []

    cursor.execute("""
    SELECT * FROM videodb_events 
    ORDER BY timestamp_created DESC 
    LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

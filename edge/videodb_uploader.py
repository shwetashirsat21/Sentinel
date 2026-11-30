import threading
import sqlite3
import os

from dotenv import load_dotenv
from videodb import connect

load_dotenv(dotenv_path=".env", override=True)

# Initialize connection
try:
    conn = connect(api_key=os.getenv("VIDEO_DB_API_KEY"))
except Exception as e:
    print("[VideoDB] Connection failed:", e)
    conn = None

DB_PATH = "events/events.db"


def generate_videodb_semantic_timeline(event_id: str, yolo_metadata: dict) -> dict:
    """
    VideoDB semantic timeline generator using gemini-2.5-flash.
    Acts as VideoDB's semantic video understanding engine, converting perception metadata into a timeline.
    """
    import os
    import json
    import google.generativeai as genai
    from pathlib import Path

    # Configure Gemini
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        genai.configure(api_key=api_key)
    
    system_instruction = (
        "You are the VideoDB Semantic Video Understanding Engine.\n"
        "Your role is to parse factual YOLO/ByteTrack tracking metadata and reconstruct a highly detailed, professional chronological semantic timeline, scene summary, activity profile, and behavior assessment for CCTV surveillance review.\n"
        "Be extremely objective and precise. Translate tracking facts (postures, speed, interactions, zone, duration, trajectory_summary) into a clear narrative timeline of what occurred in the video.\n"
        "Make sure the timeline elements include precise time ranges (e.g. '00:00 - 00:04: ...') covering the event duration.\n"
        "Your output must strictly follow the JSON schema:\n"
        "{\n"
        "  \"timeline\": [\"string\", ...],\n"
        "  \"scene_summary\": \"string\",\n"
        "  \"activity_profile\": [\"string\", ...],\n"
        "  \"behavior_assessment\": \"string\"\n"
        "}"
    )

    try:
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=system_instruction
        )
        
        prompt = (
            f"Please generate the VideoDB semantic video understanding timeline and summaries for event ID {event_id} based on the following factual YOLO metadata:\n"
            f"{json.dumps(yolo_metadata, indent=2)}\n\n"
            f"Enforce the exact JSON response schema."
        )

        generation_config = {
            "response_mime_type": "application/json",
            "temperature": 0.1,
        }
        
        response = model.generate_content(
            prompt,
            generation_config=generation_config
        )
        
        result = json.loads(response.text.strip())
        return result
    except Exception as e:
        print(f"[VideoDB Semantic Engine] Error: {e}")
        # Fallback values
        duration = yolo_metadata.get("duration", 10.0)
        zone = yolo_metadata.get("zone", "monitored area")
        postures = yolo_metadata.get("postures", [])
        postures_str = " -> ".join(postures) if postures else "activity"
        return {
            "timeline": [
                f"00:00 - Event started in {zone}.",
                f"00:02 - Active targets showing postures: {postures_str}.",
                f"00:{int(duration):02d} - Event completed."
            ],
            "scene_summary": f"Factual activity detected in {zone} for {duration} seconds.",
            "activity_profile": postures,
            "behavior_assessment": "unknown/fallback due to generation error"
        }



def _upload_task(event_id, clip_path):
    if conn is None:
        print(f"[VideoDB] Skipped upload for {event_id}: Connection not available")
        return
    
    try:
        # Fetch rich metadata from database to set in VideoDB
        metadata_str = "{}"
        try:
            import json
            import sqlite3
            db_conn = sqlite3.connect(DB_PATH)
            db_conn.row_factory = sqlite3.Row
            cursor = db_conn.cursor()
            row = cursor.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if row:
                row_dict = dict(row)
                
                # Extract activities and postures
                posture_list = []
                try:
                    posture_list = json.loads(row_dict.get("posture_history") or "[]")
                except Exception:
                    pass
                
                interaction_list = []
                try:
                    interaction_list = json.loads(row_dict.get("interactions") or "[]")
                except Exception:
                    pass
                
                activities = set()
                for p in posture_list:
                    if isinstance(p, dict):
                        activities.add(p.get("posture", "walking"))
                    else:
                        activities.add(str(p))
                if interaction_list:
                    activities.add("interaction")
                
                # Evidence-first metadata for VideoDB semantic indexing (no threat labels)
                videodb_evidence = {}
                try:
                    semantic = json.loads(row_dict.get("videodb_semantic") or "{}")
                    videodb_evidence = semantic.get("videodb_evidence", {})
                except Exception:
                    pass

                possible_states = list(activities)
                if videodb_evidence.get("possible_states"):
                    possible_states = videodb_evidence["possible_states"]
                chain_ids = videodb_evidence.get("evidence_chain_ids", [])

                metadata = {
                    "people_count": row_dict.get("people_count", 0),
                    "possible_states": possible_states,
                    "evidence_indicators": videodb_evidence.get("evidence_indicators", []),
                    "torso_lowered": videodb_evidence.get("torso_lowered", False),
                    "low_velocity": videodb_evidence.get("low_velocity", False),
                    "counter_nearby": videodb_evidence.get("counter_nearby", False),
                    "motion_pattern": videodb_evidence.get("motion_pattern"),
                    "requires_review": videodb_evidence.get("requires_review", False),
                    "interpretation_confidence": videodb_evidence.get("interpretation_confidence"),
                    "interaction_detected": len(interaction_list) > 0,
                    "interactions": interaction_list,
                    "posture_history": posture_list,
                    "review_priority": str(row_dict.get("risk_level") or "LOW").lower(),
                    "summary": row_dict.get("summary" or ""),
                    "scene_graph": row_dict.get("scene_graph" or "[]"),
                    "event_type": row_dict.get("event_type" or ""),
                    "evidence_chain_ids": chain_ids,
                    "approach_events": videodb_evidence.get("approach_events", False),
                    "destabilization_events": videodb_evidence.get("destabilization_events", False),
                    "motion_chaos_index": videodb_evidence.get("motion_chaos_index"),
                    "max_approach_velocity": videodb_evidence.get("max_approach_velocity"),
                    "pursuit_telemetry": videodb_evidence.get("pursuit_telemetry", False),
                    "suppression_duration_max": videodb_evidence.get("suppression_duration_max"),
                }
                metadata_str = json.dumps(metadata)
            db_conn.close()
        except Exception as e:
            print(f"[VideoDB] Error fetching SQLite metadata for VideoDB: {e}")

        print(f"[VideoDB] Starting upload for event {event_id} ({clip_path})...")
        try:
            video = conn.upload(file_path=clip_path, description=metadata_str)
        except Exception:
            video = conn.upload(file_path=clip_path)
            try:
                video.update(name=f"Sentinel CCTV Event {event_id}", description=metadata_str)
            except Exception as update_err:
                print(f"[VideoDB] Video metadata update failed: {update_err}")

        print(f"[VideoDB] Upload complete! Video ID: {video.id}")
        
        # Update database
        db_conn = sqlite3.connect(DB_PATH)
        cursor = db_conn.cursor()
        cursor.execute("UPDATE events SET videodb_id = ? WHERE id = ?", (video.id, event_id))
        db_conn.commit()
        db_conn.close()

        print(f"[VideoDB] Database updated for {event_id}")
        
        # --- NEW: AI Video Intelligence ---
        print(f"[VideoDB] Indexing scenes and spoken words for video {video.id}...")
        try:
            video.index_scenes()
        except Exception as e:
            print(f"[VideoDB] Scene Indexing skipped/already done: {e}")
            
        try:
            video.index_spoken_words()
        except Exception as e:
            print(f"[VideoDB] Spoken Words Indexing skipped/already done: {e}")

        def generate_title_summary(query, start, end):
            title_map = {
                "person": "Person detected",
                "movement": "Movement detected",
                "someone": "Person activity detected",
                "activity": "General activity detected"
            }
            title = title_map.get(query, query.capitalize())
            summary = f"{title}. Activity observed between {round(start,1)}s and {round(end,1)}s."
            return title, summary

        queries = ["person", "movement", "someone", "activity"]

        from edge.database import insert_videodb_event
        
        processed_shots = set()

        for query in queries:
            print("[VideoDB] Query:", query)
            try:
                results = video.search(query, search_type="semantic")
                shots = results.get_shots() if hasattr(results, "get_shots") else []
                print("[VideoDB] Shots found:", len(shots))

                if not shots:
                    print("[VideoDB] No results for:", query)
                    continue

                for shot in shots:
                    start = shot.start
                    end = shot.end
                    
                    # Avoid duplicate inserts for same timestamps
                    shot_key = (round(start, 2), round(end, 2))
                    if shot_key in processed_shots:
                        continue

                    try:
                        clip = video.get_clip(start=start, end=end)
                        clip_url = clip.stream_url
                    except Exception as e:
                        print(f"[VideoDB] Clip generation failed: {e}")
                        continue

                    print("[VideoDB] Clip URL:", clip_url)
                    if not clip_url:
                        continue
                        
                    processed_shots.add(shot_key)

                    title, summary = generate_title_summary(query, start, end)

                    try:
                        text_content = video.get_transcript(start, end)
                        if not text_content:
                            text_content = query
                    except Exception:
                        text_content = query
                        
                    insert_videodb_event(
                        video_id=video.id, 
                        query=query, 
                        start_time=float(start), 
                        end_time=float(end), 
                        clip_url=clip_url, 
                        summary=summary, 
                        searchable_text=text_content,
                        title=title
                    )
                    print(f"[VideoDB] Stored event for query '{query}'")

            except Exception as e:
                print(f"[VideoDB] Error searching for {query}: {e}")
                continue

    except Exception as e:
        print(f"[VideoDB] Upload failed for {event_id}: {e}")


def upload_event_async(event_id, clip_path):
    thread = threading.Thread(target=_upload_task, args=(event_id, clip_path), daemon=True)
    thread.start()

import os
from dotenv import load_dotenv
from videodb import connect

load_dotenv(dotenv_path=".env", override=True)

conn = connect(api_key=os.getenv("VIDEO_DB_API_KEY"))
video = conn.get_collection().get_videos()[0]

video.index_scenes()

queries = ["person", "movement", "someone", "activity"]

for q in queries:
    print("\nQuery:", q)
    try:
        res = video.search(q, search_type="semantic")
        shots = res.get_shots()
        print("Shots:", shots)

        for s in shots:
            clip = video.get_clip(start=s.start, end=s.end)
            print("REAL URL:", clip.stream_url)

    except Exception as e:
        print("No result:", e)

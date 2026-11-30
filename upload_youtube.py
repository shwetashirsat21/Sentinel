import os
from dotenv import load_dotenv
from videodb import connect

load_dotenv(dotenv_path=".env", override=True)


def upload_youtube_and_stream(youtube_url):
    print("Connecting to VideoDB...")
    
    try:
        conn = connect(api_key=os.getenv("VIDEO_DB_API_KEY"))
    except Exception as e:
        print(f"Connection failed: {e}")
        return

    print(f"Uploading YouTube video: {youtube_url}")
    
    try:
        video = conn.upload(url=youtube_url)
        print(f"Upload successful! VideoDB ID: {video.id}")
        
        print("Generating stream link...")
        stream_link = video.generate_stream()

        print("\n" + "="*50)
        print("▶️ STREAM LINK GENERATED:")
        print(stream_link)
        print("="*50 + "\n")

        return stream_link

    except Exception as e:
        print(f"Upload error: {e}")


if __name__ == "__main__":
    sample_youtube_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    upload_youtube_and_stream(sample_youtube_url)

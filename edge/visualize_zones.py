import cv2
import json
import numpy as np

# Load zones
with open("edge/zones.json") as f:
    zones = json.load(f)

cap = cv2.VideoCapture("videos/sample.mp4")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    for zone_name, points in zones.items():
        pts = np.array(points, np.int32)
        pts = pts.reshape((-1, 1, 2))

        cv2.polylines(frame, [pts], isClosed=True, color=(255, 0, 0), thickness=2)
        cv2.putText(
            frame,
            zone_name,
            tuple(points[0]),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 0, 0),
            2
        )

    cv2.imshow("Zone Visualization", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
import cv2
import json
from ultralytics import YOLO
import numpy as np

# -------------------------------
# Point-in-Polygon (Ray Casting)
# -------------------------------
def point_in_polygon(x, y, polygon):
    inside = False
    n = len(polygon)
    px, py = polygon[0]

    for i in range(1, n + 1):
        cx, cy = polygon[i % n]
        if ((cy > y) != (py > y)) and \
           (x < (px - cx) * (y - cy) / (py - cy + 1e-9) + cx):
            inside = not inside
        px, py = cx, cy

    return inside


# -------------------------------
# Load Zones
# -------------------------------
with open("edge/zones.json") as f:
    ZONES = json.load(f)

# -------------------------------
# Model & Video
# -------------------------------
model = YOLO("yolov8n.pt")
cap = cv2.VideoCapture("videos/sample.mp4")

# -------------------------------
# Main Debug Loop
# -------------------------------
while True:
    ret, frame = cap.read()
    if not ret:
        break

    results = model.track(
        frame,
        persist=True,
        conf=0.4,
        tracker="bytetrack.yaml"
    )

    # Draw zones
    for zone_name, points in ZONES.items():
        pts = np.array(points, np.int32)
        pts = pts.reshape((-1, 1, 2))
        cv2.polylines(frame, [pts], True, (255, 0, 0), 2)
        cv2.putText(
            frame,
            zone_name,
            (pts[0][0][0], pts[0][0][1] - 5),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 0, 0),
            1
        )

    # Draw person center + zone hit
    for box in results[0].boxes:
        if box.id is None:
            continue

        x1, y1, x2, y2 = map(int, box.xyxy[0])
        cx = (x1 + x2) // 2
        cy = y2 - 5   # foot position

        cv2.circle(frame, (cx, cy), 5, (0, 0, 255), -1)

        cv2.putText(
            frame,
            f"({cx},{cy})",
            (cx + 8, cy - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (0, 255, 255),
            1
        )

        for zone_name, polygon in ZONES.items():
            if point_in_polygon(cx, cy, polygon):
                cv2.putText(
                    frame,
                    f"INSIDE {zone_name}",
                    (cx + 6, cy + 6),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 0, 255),
                    1
                )

    cv2.imshow("Zone Debug", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
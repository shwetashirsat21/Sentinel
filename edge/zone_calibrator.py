import cv2
import json

VIDEO_PATH = "videos/sample.mp4"
OUTPUT_FILE = "edge/zones.json"

zones = {}
current_zone_name = None
current_points = []

cap = cv2.VideoCapture(VIDEO_PATH)
ret, frame = cap.read()
cap.release()

if not ret:
    print("Error loading video frame")
    exit()

display_frame = frame.copy()


def redraw():
    global display_frame
    display_frame = frame.copy()

    # Draw saved zones
    for zone_name, points in zones.items():
        pts = [(int(x), int(y)) for x, y in points]
        cv2.polylines(display_frame, [cv2.UMat.from_array(
            cv2.UMat(pts).get())], True, (255, 0, 0), 2)
        if pts:
            cv2.putText(display_frame, zone_name, pts[0],
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)

    # Draw current polygon
    if len(current_points) > 0:
        for point in current_points:
            cv2.circle(display_frame, point, 5, (0, 0, 255), -1)

        if len(current_points) > 1:
            cv2.polylines(display_frame, [cv2.UMat.from_array(
                cv2.UMat(current_points).get())], False, (0, 255, 0), 2)


def mouse_callback(event, x, y, flags, param):
    global current_points
    if event == cv2.EVENT_LBUTTONDOWN:
        current_points.append((x, y))
        redraw()


cv2.namedWindow("Zone Calibrator")
cv2.setMouseCallback("Zone Calibrator", mouse_callback)

print("""
Instructions:
- Click to add points
- Press N to name and save zone
- Press R to reset current polygon
- Press S to save zones.json
- Press Q to quit
""")

while True:
    cv2.imshow("Zone Calibrator", display_frame)
    key = cv2.waitKey(1) & 0xFF

    if key == ord("n"):
        if len(current_points) < 3:
            print("Need at least 3 points")
            continue
        current_zone_name = input("Enter zone name: ")
        zones[current_zone_name] = current_points.copy()
        current_points = []
        redraw()
        print(f"Zone '{current_zone_name}' saved.")

    elif key == ord("r"):
        current_points = []
        redraw()
        print("Current polygon reset.")

    elif key == ord("s"):
        with open(OUTPUT_FILE, "w") as f:
            json.dump(zones, f, indent=4)
        print("zones.json saved.")

    elif key == ord("q"):
        break

cv2.destroyAllWindows()
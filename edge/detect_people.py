from ultralytics import YOLO
import cv2

# Load YOLOv8 lightweight model
model = YOLO("yolov8n.pt")

# Open video
cap = cv2.VideoCapture("videos/sample.mp4")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    # Run detection
    results = model(frame, conf=0.4)

    # Draw detections
    annotated_frame = results[0].plot()

    cv2.imshow("Human Detection", annotated_frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
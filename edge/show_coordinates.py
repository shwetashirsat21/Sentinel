import cv2

def mouse_event(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        print(f"[{x}, {y}]")

cap = cv2.VideoCapture("videos/sample.mp4")
cv2.namedWindow("Frame")
cv2.setMouseCallback("Frame", mouse_event)

while True:
    ret, frame = cap.read()
    if not ret:
        break

    cv2.imshow("Frame", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
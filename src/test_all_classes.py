
import cv2
from ultralytics import YOLO

from config.settings import YOLO_MODEL
from src.camera import TrafficCamera

model = YOLO(YOLO_MODEL)
camera = TrafficCamera()

try:
    camera.open()
    print("Camera connected. Press Q to quit.")

    while True:
        frame = camera.read()
        if frame is None:
            print("No camera frame received.")
            break

        # Deliberately do not filter classes in this diagnostic test.
        results = model.predict(
            frame,
            imgsz=960,
            conf=0.10,
            verbose=False,
        )

        annotated = frame.copy()

        for result in results:
            for box in result.boxes:
                class_id = int(box.cls[0].item())
                confidence = float(box.conf[0].item())
                x1, y1, x2, y2 = map(
                    int, box.xyxy[0].tolist()
                )

                label = (
                    f"{model.names[class_id]} "
                    f"{confidence:.2f}"
                )

                cv2.rectangle(
                    annotated,
                    (x1, y1),
                    (x2, y2),
                    (0, 255, 0),
                    2,
                )
                cv2.putText(
                    annotated,
                    label,
                    (x1, max(20, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2,
                )

        cv2.imshow("YOLO - All Classes Diagnostic", annotated)

        if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
            break

finally:
    camera.close()
    cv2.destroyAllWindows()
    cv2.waitKey(1)

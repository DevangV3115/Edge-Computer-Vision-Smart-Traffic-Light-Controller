
import cv2
from ultralytics import YOLO


class VehicleDetector:
    def __init__(self, model_path="models/best.pt", confidence=0.25):
        self.model = YOLO(model_path)
        self.confidence = confidence

        print("Loaded model classes:", self.model.names)

        # Your custom dataset should contain one class: vehicle
        self.vehicle_class_ids = [
            class_id
            for class_id, class_name in self.model.names.items()
            if class_name.lower() in [
                "vehicle", "car", "truck", "bus", "motorcycle"
            ]
        ]

    def process_frame(self, frame):
        results = self.model.predict(
            source=frame,
            imgsz=640,
            conf=self.confidence,
            iou=0.45,
            max_det=50,
            classes=self.vehicle_class_ids,
            verbose=False
        )

        result = results[0]

        vehicle_count = (
            len(result.boxes)
            if result.boxes is not None
            else 0
        )

        annotated_frame = result.plot()

        cv2.rectangle(
            annotated_frame,
            (5, 5),
            (350, 50),
            (0, 0, 0),
            -1
        )

        cv2.putText(
            annotated_frame,
            f"Vehicles detected: {vehicle_count}",
            (15, 35),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2
        )

        return annotated_frame, vehicle_count

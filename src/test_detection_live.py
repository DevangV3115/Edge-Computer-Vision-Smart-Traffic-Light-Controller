
import cv2

from src.camera import TrafficCamera
from src.detector import VehicleDetector


def main():
    detector = VehicleDetector()
    camera = TrafficCamera()

    try:
        camera.open()
        print("AI vehicle detection started. Press Q to quit.")

        while True:
            frame = camera.read()

            if frame is None:
                print("Camera frame unavailable.")
                break

            detections = detector.detect(frame)
            annotated = detector.draw(frame, detections)

            counts = {}
            for vehicle in detections:
                name = vehicle["class_name"]
                counts[name] = counts.get(name, 0) + 1

            summary = " | ".join(
                f"{name}: {count}"
                for name, count in sorted(counts.items())
            ) or "No vehicles detected"

            cv2.putText(
                annotated,
                summary,
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 255, 255),
                2,
            )

            cv2.imshow("Smart Traffic - YOLO Detection", annotated)

            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
                break

    except (ValueError, ConnectionError, RuntimeError) as error:
        print(f"Error: {error}")

    finally:
        camera.close()
        cv2.destroyAllWindows()
        cv2.waitKey(1)


if __name__ == "__main__":
    main()

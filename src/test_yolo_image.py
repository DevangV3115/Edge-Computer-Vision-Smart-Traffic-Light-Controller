
import cv2
from ultralytics import YOLO

model = YOLO("yolov8n.pt")

image = cv2.imread("data/sample/test_cars.jpg")

if image is None:
    raise FileNotFoundError(
        "Put a test image at data/sample/test_cars.jpg"
    )

results = model.predict(image, conf=0.10, imgsz=640, verbose=False)

for result in results:
    for box in result.boxes:
        class_id = int(box.cls[0].item())
        name = model.names[class_id]
        confidence = float(box.conf[0].item())
        print(f"{name}: {confidence:.2f}")

    annotated = result.plot()
    cv2.imshow("YOLO Image Test", annotated)
    cv2.waitKey(0)

cv2.destroyAllWindows()

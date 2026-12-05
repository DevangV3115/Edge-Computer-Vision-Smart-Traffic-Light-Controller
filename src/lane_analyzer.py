
import cv2
import numpy as np


class LaneAnalyzer:
    """Count detected vehicles in four virtual road approaches."""

    def __init__(self, lane_count=4):
        if lane_count != 4:
            raise ValueError("Exactly four approaches are required.")

        # Coordinates are normalized: (x, y) from 0.0 to 1.0.
        # These regions match the approximate layout in your screenshot.
        self.approaches = [
            {
                "lane": 1,
                "name": "NORTH",
                "polygon": [
                    (0.35, 0.02), (0.65, 0.02),
                    (0.65, 0.35), (0.35, 0.35)
                ],
                "color": (0, 220, 100)
            },
            {
                "lane": 2,
                "name": "SOUTH",
                "polygon": [
                    (0.35, 0.65), (0.65, 0.65),
                    (0.65, 0.98), (0.35, 0.98)
                ],
                "color": (0, 165, 255)
            },
            {
                "lane": 3,
                "name": "EAST",
                "polygon": [
                    (0.65, 0.35), (0.98, 0.35),
                    (0.98, 0.65), (0.65, 0.65)
                ],
                "color": (200, 0, 255)
            },
            {
                "lane": 4,
                "name": "WEST",
                "polygon": [
                    (0.02, 0.35), (0.35, 0.35),
                    (0.35, 0.65), (0.02, 0.65)
                ],
                "color": (255, 150, 0)
            }
        ]

        # Avoid counting a single giant false detection as a vehicle.
        self.max_box_area_ratio = 0.40

    def analyze(self, frame, detections):
        height, width = frame.shape[:2]
        overlay = frame.copy()
        polygons = {}

        counts = {
            f"Lane {a['lane']} - {a['name']}": 0
            for a in self.approaches
        }

        # Build lane polygons in the current frame's coordinates.
        for approach in self.approaches:
            points = np.array([
                (
                    round(x * (width - 1)),
                    round(y * (height - 1))
                )
                for x, y in approach["polygon"]
            ], dtype=np.int32)

            polygons[approach["name"]] = points
            cv2.fillPoly(overlay, [points], approach["color"])

        frame = cv2.addWeighted(overlay, 0.12, frame, 0.88, 0)

        boxes = getattr(detections, "boxes", None)

        if boxes is not None and len(boxes) > 0:
            xyxy = boxes.xyxy.cpu().numpy()

            # Ultralytics normally rescales boxes to the original image.
            # This additional safeguard handles a frame-size mismatch.
            orig_shape = getattr(detections, "orig_shape", None)

            if orig_shape is not None:
                original_h, original_w = orig_shape[:2]

                if original_w > 0 and original_h > 0:
                    scale_x = width / original_w
                    scale_y = height / original_h
                    xyxy[:, [0, 2]] *= scale_x
                    xyxy[:, [1, 3]] *= scale_y

            for x1, y1, x2, y2 in xyxy:
                x1 = float(np.clip(x1, 0, width - 1))
                x2 = float(np.clip(x2, 0, width - 1))
                y1 = float(np.clip(y1, 0, height - 1))
                y2 = float(np.clip(y2, 0, height - 1))

                if x2 <= x1 or y2 <= y1:
                    continue

                box_area = (x2 - x1) * (y2 - y1)
                frame_area = width * height

                # Reject giant boxes likely caused by bad detections.
                if box_area / frame_area > self.max_box_area_ratio:
                    continue

                # Use the lower-center point, near where the vehicle
                # touches the road, rather than the box's visual center.
                points_to_test = [
                    ((x1 + x2) / 2, y2 - 1),
                    ((x1 + x2) / 2, (y1 + y2) / 2)
                ]

                assigned_approach = None

                for point in points_to_test:
                    for approach in self.approaches:
                        inside = cv2.pointPolygonTest(
                            polygons[approach["name"]],
                            (float(point[0]), float(point[1])),
                            False
                        )

                        if inside >= 0:
                            assigned_approach = approach
                            break

                    if assigned_approach is not None:
                        break

                # Count each detection in at most one lane.
                if assigned_approach is not None:
                    key = (
                        f"Lane {assigned_approach['lane']} - "
                        f"{assigned_approach['name']}"
                    )
                    counts[key] += 1

        # Draw lane boundaries.
        for approach in self.approaches:
            cv2.polylines(
                frame,
                [polygons[approach["name"]]],
                True,
                approach["color"],
                2
            )

        # Draw the central junction.
        left = int(width * 0.41)
        right = int(width * 0.59)
        top = int(height * 0.41)
        bottom = int(height * 0.59)

        cv2.rectangle(
            frame, (left, top), (right, bottom),
            (255, 255, 255), 2
        )

        cv2.putText(
            frame,
            "JUNCTION",
            (left + 5, (top + bottom) // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            2
        )

        # Lane-count display.
        panel_height = 68
        cv2.rectangle(
            frame, (0, 0), (width, panel_height),
            (0, 0, 0), -1
        )

        positions = {
            "NORTH": (10, 25),
            "SOUTH": (10, 52),
            "EAST": (width // 2, 25),
            "WEST": (width // 2, 52)
        }

        for approach in self.approaches:
            key = (
                f"Lane {approach['lane']} - "
                f"{approach['name']}"
            )

            x, y = positions[approach["name"]]
            label = (
                f"LANE {approach['lane']} "
                f"{approach['name']}: {counts[key]}"
            )

            cv2.putText(
                frame,
                label,
                (x, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.62,
                approach["color"],
                2
            )

        return frame, counts

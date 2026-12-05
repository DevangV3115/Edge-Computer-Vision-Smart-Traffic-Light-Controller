import argparse
import cv2
from pathlib import Path

from src.camera import TrafficCamera
from src.detector import VehicleDetector
from src.lane_analyzer import LaneAnalyzer
from src.traffic_decision import TrafficDecision
from src.esp32_bridge import ESP32Bridge
from src.dashboard_publisher import DashboardPublisher
from src.environment_relay import EnvironmentRelay
from config.settings import CAMERA_URL, CONFIDENCE_THRESHOLD, IMAGE_SIZE


def main():
    parser = argparse.ArgumentParser(
        description="AI-Based Smart Traffic Light Controller"
    )

    parser.add_argument(
        "--camera-url",
        default=None,
        help="Phone IP Webcam video URL; defaults to CAMERA_URL in settings.py"
    )

    parser.add_argument(
        "--mqtt-broker",
        required=True,
        help="IP address of the computer running the MQTT broker"
    )

    parser.add_argument(
        "--model",
        default="models/best.pt",
        help="Path to the trained YOLO model"
    )

    args = parser.parse_args()

    camera_url = args.camera_url or CAMERA_URL
    model_path = Path(args.model)

    if not model_path.is_file():
        raise FileNotFoundError(
            f"Model not found: {model_path.resolve()}"
        )

    detector = VehicleDetector(
        str(model_path),
        confidence=CONFIDENCE_THRESHOLD,
    )

    lane_analyzer = LaneAnalyzer(lane_count=4)
    traffic_decision = TrafficDecision()

    direction_to_lane = {
        "NORTH": 1,
        "SOUTH": 2,
        "EAST": 3,
        "WEST": 4
    }

    camera = TrafficCamera(camera_url=camera_url)
    bridge = ESP32Bridge(
        broker_host=args.mqtt_broker
    )

    window_name = "AI Smart Traffic - Four-Way Intersection"

    last_command = None

    # Dashboard: disabled automatically if environment variables are missing.
    dashboard = DashboardPublisher.from_env()
    environment = None

    try:
        bridge.connect()
        print("MQTT broker connected.")
        environment = EnvironmentRelay.from_env(args.mqtt_broker)

        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, 1200, 700)

        with camera:
            print("Camera connected.")
            print("AI vehicle detection started.")
            print("Adaptive traffic control started.")
            print("Press Q or Esc to quit.\n")

            while True:
                frame = camera.read()

                if frame is None:
                    print("\nNo frame received from the camera.")
                    break

                # 1. Detect vehicles using the trained YOLO model.
                results = detector.model.predict(
                    source=frame,
                    imgsz=960,
                    conf=detector.confidence,
                    iou=0.45,
                    max_det=50,
                    verbose=False,
                )

                result = results[0]

                # 2. Draw detection boxes and confidence scores.
                annotated_frame = result.plot()

                # 3. Count detected vehicles in the four approach zones.
                annotated_frame, lane_counts = lane_analyzer.analyze(
                    annotated_frame,
                    result
                )

                # 4. Choose the direction and signal phase.
                decision = traffic_decision.update(lane_counts)

                direction = decision["direction"]
                phase = decision["phase"]

                command_key = (direction, phase)

                if command_key != last_command:
                    lane_number = direction_to_lane[direction]

                    if phase == "GREEN":
                        signal = "GREEN"
                        duration = decision["green_duration"]

                    elif phase == "YELLOW":
                        signal = "YELLOW"
                        duration = traffic_decision.yellow_seconds

                    else:
                        # ESP32 firmware sets all lanes to RED.
                        signal = "RED"
                        duration = traffic_decision.all_red_seconds

                    bridge.send_signal(
                        lane=lane_number,
                        signal=signal,
                        duration=duration
                    )

                    last_command = command_key

                    # Dashboard: report after MQTT method returns normally.
                    # Assumes send_signal raises on publish failure.
                    # Verify this contract in esp32_bridge.py.
                    if dashboard is not None:
                        accepted = dashboard.signal_changed(
                            active_lane=None if phase == "ALL_RED" else direction,
                            phase=phase,
                            duration_seconds=duration,
                            lane_counts=lane_counts,
                            force_new_phase=True,
                        )
                        if not accepted:
                            print("\nDashboard rejected phase telemetry.")

                    print(
                        f"\nTraffic command: {direction} | "
                        f"Lane {lane_number} | {signal} | "
                        f"{duration} seconds"
                    )

                # Dashboard: keep counts current without resetting phase start.
                # Network I/O is performed by the publisher's worker thread.
                if dashboard is not None:
                    dashboard.update_counts(lane_counts)

                # 5. Show vehicle counts and the active traffic phase.
                count_text = " | ".join(
                    f"{name}: {count}"
                    for name, count in lane_counts.items()
                )

                print(
                    f"{count_text} || "
                    f"Active: {direction} {phase}",
                    end="\r",
                    flush=True
                )

                # 6. Resize only the displayed frame.
                frame_height, frame_width = annotated_frame.shape[:2]

                max_width = 1200
                max_height = 650

                scale = min(
                    max_width / frame_width,
                    max_height / frame_height,
                    1.0
                )

                if scale < 1.0:
                    display_frame = cv2.resize(
                        annotated_frame,
                        (
                            int(frame_width * scale),
                            int(frame_height * scale)
                        ),
                        interpolation=cv2.INTER_AREA
                    )
                else:
                    display_frame = annotated_frame

                cv2.imshow(window_name, display_frame)

                key = cv2.waitKey(1) & 0xFF

                if key in (ord("q"), 27):
                    break

    except (
        ValueError,
        ConnectionError,
        RuntimeError,
        OSError
    ) as error:
        print(f"\nTraffic system error: {error}")

    finally:
        if environment is not None:
            environment.close()
        # Dashboard: stop the worker without waiting on network requests.
        if dashboard is not None:
            dashboard.close()

        camera.close()
        bridge.close()
        cv2.destroyAllWindows()

        print("\nSmart traffic system stopped.")


if __name__ == "__main__":
    main()

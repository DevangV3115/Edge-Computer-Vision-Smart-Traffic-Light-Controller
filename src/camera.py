from threading import Condition, Thread

import cv2

from config.settings import CAMERA_URL


class TrafficCamera:
    """Keep the newest frame from the phone's IP Webcam stream."""

    def __init__(self, camera_url=CAMERA_URL):
        self.camera_url = camera_url
        self._condition = Condition()
        self._reader = None
        self._latest_frame = None
        self._running = False

    def open(self):
        if self._reader is not None and self._reader.is_alive():
            raise RuntimeError("Camera is already open or still closing.")

        if not self.camera_url or self.camera_url == "PASTE_YOUR_IP_WEBCAM_VIDEO_URL_HERE":
            raise ValueError("Set CAMERA_URL to your phone's IP Webcam video URL.")

        capture = cv2.VideoCapture(
            self.camera_url,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000,
            ],
        )
        if not capture.isOpened():
            capture.release()
            raise ConnectionError("Cannot open the phone camera stream. Check its URL.")

        with self._condition:
            self._latest_frame = None
            self._running = True

        self._reader = Thread(target=self._read_stream, args=(capture,), daemon=True)
        self._reader.start()
        return self

    def _read_stream(self, capture):
        try:
            while True:
                success, frame = capture.read()
                with self._condition:
                    if not self._running or not success or frame is None:
                        break
                    self._latest_frame = frame
                    self._condition.notify_all()
        finally:
            capture.release()
            with self._condition:
                self._running = False
                self._condition.notify_all()

    def read(self):
        if self._reader is None:
            raise RuntimeError("Camera is not open. Call open() first.")

        with self._condition:
            self._condition.wait_for(
                lambda: self._latest_frame is not None or not self._running,
                timeout=5,
            )
            frame = self._latest_frame
            self._latest_frame = None
            return frame

    def close(self):
        if self._reader is None:
            return

        with self._condition:
            self._running = False
            self._latest_frame = None
            self._condition.notify_all()

        self._reader.join(timeout=4)
        if not self._reader.is_alive():
            self._reader = None

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def main():
    camera = TrafficCamera()

    try:
        camera.open()
        print("Camera connected. Press Q to quit.")

        while True:
            frame = camera.read()

            if frame is None:
                print("No frame received from the camera.")
                break

            cv2.imshow("Smart Traffic - Phone Camera", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    except (ValueError, ConnectionError, RuntimeError) as error:
        print(f"Camera error: {error}")

    finally:
        camera.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

import os
from pathlib import Path


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
MODELS_DIR = PROJECT_ROOT / "models"

# Camera configuration (Use phone's mobile hotspot IP for zero Wi-Fi lag)
# Camera configuration
CAMERA_URL = os.getenv(
    "TRAFFIC_CAMERA_URL",
    "http://172.16.185.175:8080/video"
)

# YOLO vehicle detection
# Point directly to your custom trained weights (or exported NCNN folder)
YOLO_MODEL = os.getenv("YOLO_MODEL", str(MODELS_DIR / "best.pt"))
CONFIDENCE_THRESHOLD = 0.55
IMAGE_SIZE = 768         

# Custom trained class IDs (Check your data.yaml! Custom models start at 0, not 2, 3, 5, 7)
VEHICLE_CLASSES = {
    0: "car",
    # Add other classes from your data.yaml if you trained multiple (e.g., 1: "truck")
}

# Traffic system
LANE_COUNT = 4

# ESP32 HTTP connection (Make sure this matches the IP printed in ESP32 Serial Monitor)
ESP32_BASE_URL = os.getenv(
    "TRAFFIC_ESP32_URL",
    "http://192.168.1.50"
).rstrip("/")

ESP32_COMMAND_ENDPOINT = "/set_lane"
ESP32_STATUS_ENDPOINT = "/status"
ESP32_TIMEOUT_SECONDS = 0.8   # Lowered from 3s so a slow ESP32 response doesn't freeze video

# Signal timing (seconds)
MIN_GREEN_SECONDS = 10
MAX_GREEN_SECONDS = 30
YELLOW_SECONDS = 3
ALL_RED_SECONDS = 1

# Main processing loop
PROCESS_EVERY_N_FRAMES = 4    # Increased from 2 to keep live video smooth
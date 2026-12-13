"""Find objects in a room photo with MediaPipe."""

import base64
import binascii
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

MODEL_DIR = Path(__file__).parent / "models"
SCORE_THRESHOLD = 0.35
MAX_RESULTS = 25

_DETECTOR = None


def load_detector():
    """Load the MediaPipe object detector from models/."""
    return vision.ObjectDetector.create_from_options(
        vision.ObjectDetectorOptions(
            base_options=BaseOptions(
                model_asset_path=str(MODEL_DIR / "efficientdet_lite0.tflite")
            ),
            score_threshold=SCORE_THRESHOLD,
            max_results=MAX_RESULTS,
        )
    )


def get_detector():
    """Load the detector on first use and reuse it afterwards."""
    global _DETECTOR  # pylint: disable=global-statement
    if _DETECTOR is None:
        _DETECTOR = load_detector()
    return _DETECTOR


def decode_image(encoded):
    """Base64 (optionally a data URL) to a BGR image. ValueError if invalid."""
    if "," in encoded and encoded.startswith("data:"):
        encoded = encoded.split(",", 1)[1]
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("image is not valid base64") from exc
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("data is not an image")
    return image


def to_mp_image(bgr):
    """BGR numpy image to a MediaPipe RGB image."""
    rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)


def detect_objects(detector, bgr):
    """Return [{label, confidence, bbox: [x1, y1, x2, y2]}, ...]."""
    result = detector.detect(to_mp_image(bgr))
    found = []
    for detection in result.detections:
        box = detection.bounding_box
        best = detection.categories[0]
        found.append(
            {
                "label": best.category_name,
                "confidence": round(float(best.score), 3),
                "bbox": [
                    box.origin_x,
                    box.origin_y,
                    box.origin_x + box.width,
                    box.origin_y + box.height,
                ],
            }
        )
    return found

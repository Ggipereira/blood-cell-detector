"""Model loading and image analysis for the Blood Cell Detector app.

TensorFlow is imported only when a segmentation or classification model is
used, so the detection-only path starts quickly.
"""

from collections import Counter

import cv2
import numpy as np
from huggingface_hub import hf_hub_download
from PIL import Image
from scipy import ndimage

# label shown in the app -> (Hugging Face repo, file)
YOLO_MODELS = {
    "YOLO 640 px": ("mecaleca/blood-cell-detector-yolo-ds1-640", "best640.pt"),
    "YOLO 320 px": ("mecaleca/blood-cell-detector-yolo-ds1-320", "best320.pt"),
    "YOLO fine-tuned": (
        "mecaleca/blood-cell-detector-yolo-ds2-automatic-fine-tuning",
        "best.pt",
    ),
}
UNET_NAME = "U-Net"
UNET_MODEL = ("Gabriel-26/U_NET_1.0", "modelo_sangue_unet_sam.keras")
CLASSIFIERS = {
    "EfficientNet": (
        "Gabriel-26/Especialista_WBC_efficientnet",
        "modelo_especialista_wbc.keras",
    ),
    "Custom CNN": ("Gabriel-26/CNN_from_scratch", "modelo_do_zero.keras"),
}

CELL_TYPES = ("RBC", "WBC", "Platelet")
WBC_TYPES = ("Basophil", "Eosinophil", "Lymphocyte", "Monocyte", "Neutrophil")

# U-Net output: 0 = background, then the classes below
UNET_CLASSES = {1: "RBC", 2: "WBC", 3: "Platelet"}
UNET_COLOURS = {1: (0, 255, 80), 2: (255, 50, 255), 3: (255, 200, 0)}
# Smallest region (in pixels) counted as a cell, to ignore fragments
MIN_CELL_AREA = {1: 300, 2: 500, 3: 50}


# ---------- Loading ----------


def load_yolo(name):
    from ultralytics import YOLO

    return YOLO(hf_hub_download(*YOLO_MODELS[name]))


def load_keras(repo_id, filename):
    from tensorflow import keras

    # compile=False: the training losses are not needed for inference
    return keras.models.load_model(hf_hub_download(repo_id, filename), compile=False)


# ---------- Detection (YOLO) ----------


def standard_name(name):
    """Map a model's class name to RBC, WBC or Platelet."""
    name = name.lower()
    if "rbc" in name or "red" in name:
        return "RBC"
    if "wbc" in name or "white" in name:
        return "WBC"
    if "platelet" in name or "plt" in name:
        return "Platelet"
    return None


def detect(image, model, conf=0.25):
    """Run YOLO on a PIL image.

    Pass the PIL image itself: Ultralytics reads NumPy arrays as BGR, so an RGB
    array would reach the model with its red and blue channels swapped.
    """
    return model.predict(source=image.convert("RGB"), conf=conf, verbose=False)[0]


def draw_detections(result):
    return result.plot()[:, :, ::-1]  # plot() returns BGR


def count_detections(result):
    found = Counter(standard_name(result.names[int(i)]) for i in result.boxes.cls)
    return {cell: found[cell] for cell in CELL_TYPES}


def wbc_crops_from_boxes(image, result, pad=5):
    crops = []
    width, height = image.size
    for box, class_id in zip(result.boxes.xyxy.tolist(), result.boxes.cls.tolist()):
        if standard_name(result.names[int(class_id)]) != "WBC":
            continue
        x1, y1, x2, y2 = map(int, box)
        crops.append(
            image.crop(
                (max(0, x1 - pad), max(0, y1 - pad), min(width, x2 + pad), min(height, y2 + pad))
            )
        )
    return crops


# ---------- Segmentation (U-Net) ----------


def segment(image, model):
    """Return a class mask with the same size as the image."""
    small = np.asarray(image.convert("RGB").resize((256, 256)), dtype=np.float32) / 255.0
    prediction = model.predict(small[np.newaxis], verbose=0)[0]
    mask = np.argmax(prediction, axis=-1).astype(np.uint8)
    return np.asarray(Image.fromarray(mask).resize(image.size, Image.NEAREST))


def draw_mask(image, mask, alpha=0.7):
    picture = np.asarray(image.convert("RGB"), dtype=np.float32).copy()
    for class_id, colour in UNET_COLOURS.items():
        region = mask == class_id
        picture[region] = picture[region] * (1 - alpha) + np.array(colour) * alpha
    return picture.astype(np.uint8)


def _regions(mask, class_id):
    """Bounding slices of each region large enough to be a cell."""
    labels, _ = ndimage.label(mask == class_id)
    areas = np.bincount(labels.ravel())
    return [
        box
        for i, box in enumerate(ndimage.find_objects(labels), start=1)
        if areas[i] >= MIN_CELL_AREA[class_id]
    ]


def count_mask(mask):
    return {name: len(_regions(mask, class_id)) for class_id, name in UNET_CLASSES.items()}


def wbc_crops_from_mask(image, mask, pad=10):
    width, height = image.size
    return [
        image.crop(
            (
                max(0, cols.start - pad),
                max(0, rows.start - pad),
                min(width, cols.stop + pad),
                min(height, rows.stop + pad),
            )
        )
        for rows, cols in _regions(mask, 2)
    ]


# ---------- White blood cell classification ----------


def centre_on_nucleus(crop):
    """Crop around the largest purple region (the nucleus) and resize to 224 px."""
    pixels = np.asarray(crop.convert("RGB"))
    hsv = cv2.cvtColor(pixels, cv2.COLOR_RGB2HSV)
    purple = cv2.inRange(hsv, np.array([100, 40, 40]), np.array([170, 255, 255]))
    contours, _ = cv2.findContours(purple, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        x, y, w, h = cv2.boundingRect(max(contours, key=cv2.contourArea))
        size = int(max(w, h) * 2.5)
        padded = cv2.copyMakeBorder(pixels, size, size, size, size, cv2.BORDER_REFLECT)
        x1 = x + w // 2 + size - size // 2
        y1 = y + h // 2 + size - size // 2
        pixels = padded[y1 : y1 + size, x1 : x1 + size]
    return cv2.resize(pixels, (224, 224), interpolation=cv2.INTER_LINEAR)


def classify(crop, model, classifier):
    """Return (white blood cell type, probability) for one crop."""
    if classifier == "EfficientNet":
        from tensorflow.keras.applications.efficientnet import preprocess_input

        pixels = preprocess_input(centre_on_nucleus(crop).astype(np.float32))
    else:
        pixels = np.asarray(crop.convert("RGB").resize((128, 128)), dtype=np.float32) / 255.0
    probabilities = model.predict(pixels[np.newaxis], verbose=0)[0]
    best = int(np.argmax(probabilities))
    return WBC_TYPES[best], float(probabilities[best])

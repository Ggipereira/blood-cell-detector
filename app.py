from collections import Counter
from pathlib import Path

import streamlit as st
from PIL import Image

import detector

ROOT = Path(__file__).parent
EXAMPLES = sorted((ROOT / "examples").iterdir())
REPO = "https://github.com/Ggipereira/blood-cell-detector"

st.set_page_config(page_title="Blood Cell Detector", page_icon="🔬", layout="centered")


@st.cache_resource(show_spinner=False)
def get_yolo(name):
    return detector.load_yolo(name)


@st.cache_resource(show_spinner=False)
def get_keras(repo_id, filename):
    return detector.load_keras(repo_id, filename)


def choose_image():
    source = st.radio("Image", ["Example", "Upload", "Camera"], horizontal=True)
    if source == "Upload":
        file = st.file_uploader("Blood smear image", type=["png", "jpg", "jpeg"])
        return Image.open(file).convert("RGB") if file else None
    if source == "Camera":
        file = st.camera_input("Photograph a blood smear")
        return Image.open(file).convert("RGB") if file else None
    number = st.selectbox(
        "Example",
        range(len(EXAMPLES)),
        format_func=lambda i: f"Blood sample {i + 1}",
        key="example",
    )
    return Image.open(EXAMPLES[number]).convert("RGB")


def analyse(image, name, conf):
    """Return (annotated image, cell counts, white blood cell crops)."""
    if name == detector.UNET_NAME:
        mask = detector.segment(image, get_keras(*detector.UNET_MODEL))
        return (
            detector.draw_mask(image, mask),
            detector.count_mask(mask),
            detector.wbc_crops_from_mask(image, mask),
        )
    result = detector.detect(image, get_yolo(name), conf)
    return (
        detector.draw_detections(result),
        detector.count_detections(result),
        detector.wbc_crops_from_boxes(image, result),
    )


with st.sidebar:
    st.subheader("About")
    st.write(
        "A student project from the Samsung Innovation Campus AI course at NOVA FCT. "
        "It compares ways of finding blood cells in microscope images."
    )
    st.link_button("Code on GitHub", REPO)
    st.caption("Academic demo. Not a medical device and not for clinical use.")

st.title("🔬 Blood Cell Detector")
st.write(
    "Find and count red blood cells (RBC), white blood cells (WBC) and platelets "
    "in a blood smear image."
)

image = choose_image()
if image:
    st.image(image, width=320)

models = st.pills(
    "Models to compare",
    [*detector.YOLO_MODELS, detector.UNET_NAME],
    selection_mode="multi",
    default=["YOLO 640 px"],
    key="models",
)
classifiers = st.pills(
    "White blood cell type (optional)",
    list(detector.CLASSIFIERS),
    selection_mode="multi",
    key="classifiers",
)
conf = st.slider(
    "Confidence threshold (YOLO)",
    0.10,
    0.95,
    0.25,
    0.05,
    help="Higher shows fewer, more certain detections.",
)

if st.button("Analyse image", type="primary", width="stretch", disabled=image is None):
    if not models:
        st.warning("Choose at least one model.")
        st.stop()

    results = {}
    for name in models:
        with st.spinner(f"Running {name}. The first run downloads the model."):
            results[name] = analyse(image, name, conf)

    st.subheader("Results")
    for column, (name, (picture, counts, _)) in zip(st.columns(len(results)), results.items()):
        column.image(picture, caption=name, width="stretch")
        if name == detector.UNET_NAME:
            column.caption("🟢 RBC  🟣 WBC  🟡 Platelet")
        for cell, count in counts.items():
            column.metric(cell, count)

    if classifiers:
        st.info(
            "White blood cell types are experimental. The classifiers were trained on "
            "one dataset and often answer Neutrophil for images from other sources."
        )
    for classifier in classifiers:
        st.subheader(f"White blood cell types: {classifier}")
        for name, (_, _, crops) in results.items():
            st.markdown(f"**Cells found by {name}**")
            if not crops:
                st.info("No white blood cells found.")
                continue
            with st.spinner(f"Running {classifier}"):
                model = get_keras(*detector.CLASSIFIERS[classifier])
                types = [detector.classify(crop, model, classifier) for crop in crops]
            st.write(", ".join(f"{n} × {t}" for t, n in Counter(t for t, _ in types).items()))
            columns = st.columns(4)
            for i, (crop, (wbc_type, probability)) in enumerate(zip(crops, types)):
                columns[i % 4].image(
                    crop, caption=f"{wbc_type}, {probability:.0%}", width="stretch"
                )

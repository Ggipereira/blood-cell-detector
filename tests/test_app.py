"""End-to-end checks. The first run downloads the models from Hugging Face.

Run with: python -m pytest
"""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

import detector

ROOT = Path(__file__).parent.parent
ALL_MODELS = [*detector.YOLO_MODELS, detector.UNET_NAME]


class FakeModel:
    """Records what would be passed to YOLO."""

    def predict(self, source, **_):
        self.source = source
        return [None]


def test_yolo_receives_the_pil_image_so_colours_are_not_swapped():
    model = FakeModel()
    detector.detect(Image.new("RGB", (8, 8), (255, 0, 0)), model)
    assert isinstance(model.source, Image.Image)


@pytest.mark.parametrize(
    "name, expected",
    [("Platelets", "Platelet"), ("wbc", "WBC"), ("Red cell", "RBC"), ("dust", None)],
)
def test_standard_name(name, expected):
    assert detector.standard_name(name) == expected


def test_mask_counts_ignore_fragments():
    mask = np.zeros((100, 100), dtype=np.uint8)
    mask[0:30, 0:30] = 2  # one white cell
    mask[60:63, 60:63] = 2  # a fragment
    assert detector.count_mask(mask) == {"RBC": 0, "WBC": 1, "Platelet": 0}


def test_detector_finds_the_white_cell_in_an_example():
    image = Image.open(ROOT / "examples" / "BloodImage_00002.jpg").convert("RGB")
    counts = detector.count_detections(
        detector.detect(image, detector.load_yolo("YOLO 640 px"))
    )
    assert counts["WBC"] == 1 and counts["RBC"] > 20


def test_app_runs_every_model():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=240).run()
    assert not app.exception
    app.session_state["models"] = ALL_MODELS
    app.session_state["classifiers"] = list(detector.CLASSIFIERS)
    app.run()
    app.button[0].click().run()
    assert not app.exception
    assert len(app.metric) == 3 * len(ALL_MODELS)


def test_team_page_opens():
    app = AppTest.from_file(str(ROOT / "pages" / "3_our_team.py")).run()
    assert not app.exception

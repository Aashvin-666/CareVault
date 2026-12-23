import importlib.util
import pathlib

from PIL import Image


def test_generator_creates_stamped_docs(tmp_path):
    spec = importlib.util.spec_from_file_location("gen", pathlib.Path(__file__).resolve().parents[2] / "scripts" / "generate_test_docs.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    paths = m.generate(tmp_path)
    assert len(paths) == 2
    for path in paths:
        with Image.open(path) as image:
            assert image.size == (1240, 1754)
    assert "SYNTHETIC TEST DOCUMENT" in m.STAMP and "NOT VALID FOR MEDICAL USE" in m.STAMP

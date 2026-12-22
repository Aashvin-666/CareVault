"""Generate clearly stamped SYNTHETIC Indian lab reports and prescriptions (PNG)."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

STAMP = "SYNTHETIC TEST DOCUMENT - NOT VALID FOR MEDICAL USE"

def _font(size: int):
    for n in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default()

def _page(lines: list[str], title: str) -> Image.Image:
    im = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(im)
    d.text((60, 40), STAMP, fill=(200, 0, 0), font=_font(30))
    d.text((60, 110), title, fill="black", font=_font(40))
    y = 190
    for ln in lines:
        d.text((60, y), ln, fill="black", font=_font(28))
        y += 52
    d.text((60, 1690), STAMP, fill=(200, 0, 0), font=_font(26))
    return im

LAB = ["Patient: TEST PATIENT A    Age/Sex: 54/M    Date: 2026-01-15", "Specimen: Blood (EDTA)", "",
       "Test                     Result   Unit      Reference Interval",
       "Haemoglobin              11.2     g/dL      13.0 - 17.0      L",
       "Total WBC Count          7800     /cu.mm    4000 - 11000",
       "Platelet Count           2.1      lakh/cu.mm 1.5 - 4.5",
       "Fasting Blood Glucose    112      mg/dL     70 - 100         H",
       "HbA1c                    6.1      %         4.0 - 5.6        H",
       "Serum Creatinine         0.9      mg/dL     0.7 - 1.3"]
RX = ["Dr. TEST DOCTOR, MBBS    Reg. No: SYNTH-0000    Date: 2026-01-15", "Patient: TEST PATIENT B", "", "Rx",
      "1. Tab. Paracetamol 500 mg   1-0-1   x 5d   PC",
      "2. Tab. Metformin 500 mg     1-0-1   x 30d  AC",
      "3. Syp. Cough Syrup 5 ml     TDS     x 3d",
      "4. Tab. Pantoprazole 40 mg   OD      x 14d  AC",
      "5. Tab. Sample Drug 10 mg    SOS", "", "Review after 2 weeks"]

def generate(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, lines, title in (("synthetic_lab_report.png", LAB, "LABORATORY REPORT (SAMPLE)"),
                               ("synthetic_prescription.png", RX, "PRESCRIPTION (SAMPLE)")):
        p = out / name
        _page(lines, title).save(p)
        paths.append(p)
    return paths

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "synthetic"))
    for p in generate(Path(ap.parse_args().out)):
        print(p)

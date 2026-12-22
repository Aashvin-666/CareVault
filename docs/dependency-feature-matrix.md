# Dependency / Feature Matrix
| Feature | Required deps | Optional | Stage |
|---|---|---|---|
| Auth/Profiles | FastAPI, SQLAlchemy, Alembic, argon2-cffi | - | 1 |
| PWA UI | React 19, Vite, Tailwind v4, vite-plugin-pwa | - | 1 |
| OCR | PyMuPDF, OpenCV, Pillow, Tesseract | PaddleOCR, EasyOCR | 2 |
| Datasets | SQLite FTS5 (catalogue only) | - | 3 |
| Reports | ReportLab | - | 5 |
| Barcodes | - | zxing-cpp/pyzbar | 6 |
| Mobile pairing | mkcert | - | 6 |

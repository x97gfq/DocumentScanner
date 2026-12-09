# syntax=docker/dockerfile:1
FROM python:3.12-slim

# The OCR version (Tesseract, Ghostscript, OCRmyPDF) is kept in shelved/full-ocr/.

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# syntax=docker/dockerfile:1
FROM python:3.12-slim

# tesseract-ocr-osd: orientation detection for --rotate-pages; ghostscript: required by OCRmyPDF
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-osd ghostscript \
 && rm -rf /var/lib/apt/lists/*

# Replace Debian's English model with the more accurate (slower) tessdata_best one.
# For other languages, add the tesseract-ocr-<lang> package above (or another ADD line here).
ADD --checksum=sha256:8280aed0782fe27257a68ea10fe7ef324ca0f8d85bd2fd145d1c2b560bcb66ba \
    https://github.com/tesseract-ocr/tessdata_best/raw/4.1.0/eng.traineddata \
    /usr/share/tesseract-ocr/5/tessdata/eng.traineddata
RUN chmod 644 /usr/share/tesseract-ocr/5/tessdata/eng.traineddata

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

ENV DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

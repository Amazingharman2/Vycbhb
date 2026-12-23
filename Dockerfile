FROM python:3.11-slim

WORKDIR /app

# सिस्टम डिपेंडेंसीज़ इंस्टॉल करें (रूट यूज़र के रूप में)
RUN apt-get update && apt-get install -y \
    wget \
    gnupg \
    ca-certificates \
    libgbm1 \
    libnss3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgdk-pixbuf2.0-0 \
    libgtk-3-0 \
    libasound2 \
    libxshmfence1 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# पायथन डिपेंडेंसीज़ इंस्टॉल करें
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chromium ब्राउज़र इंस्टॉल करें (रूट यूज़र के रूप में, कोई sudo ज़रूरत नहीं)
RUN python -m playwright install chromium --with-deps

# एप्लिकेशन फाइल्स कॉपी करें
COPY ashura_browser.py .

# पोर्ट एक्सपोज़ करें
EXPOSE 10000

# एनवायरनमेंट वेरिएबल्स
ENV PYTHONUNBUFFERED=1
ENV PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright

# स्क्रिप्ट चलाएं
CMD ["python", "ashura_browser.py"]

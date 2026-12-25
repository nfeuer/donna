FROM python:3.12-slim

WORKDIR /app

# Install Google Chrome (real TLS fingerprint, not headless-Chromium)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget ca-certificates fonts-liberation \
    libglib2.0-0 libnss3 libnspr4 libdbus-1-3 libatk1.0-0 \
    libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0 \
    libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libpango-1.0-0 libcairo2 libasound2 && \
    wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && \
    apt-get install -y /tmp/chrome.deb && \
    rm /tmp/chrome.deb && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium

COPY server.py egress_proxy.py ./

EXPOSE 3100
ENV BROWSER_DATA_DIR=/data/browser

CMD ["python", "server.py"]

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends wget gnupg ca-certificates \
    xvfb x11vnc novnc websockify fluxbox \
    && wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
    && apt-get install -y --no-install-recommends /tmp/chrome.deb \
    && rm -f /tmp/chrome.deb && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir nodriver requests
COPY googlevoice /app/googlevoice
COPY texter.py /app/texter.py
COPY loginmode.py /app/loginmode.py
COPY loginmode2.py /app/loginmode2.py
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh
WORKDIR /app
CMD ["sh", "/app/start.sh"]

FROM python:3.12-slim
WORKDIR /app
RUN useradd -r -u 10002 -s /usr/sbin/nologin collector
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN mkdir -p /data && chown collector:collector /data
USER collector
ENV BIND=0.0.0.0 PORT=8787 DB_PATH=/data/visits.db
EXPOSE 8787
CMD ["python", "-u", "app.py"]

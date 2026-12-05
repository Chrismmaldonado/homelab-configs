FROM python:3.12-alpine
WORKDIR /app
COPY notifier.py .
RUN adduser -D -H app \
    && mkdir -p /data \
    && chown -R app:app /app /data
USER app
ENV POLL_SECONDS=90
CMD ["python", "-u", "notifier.py"]

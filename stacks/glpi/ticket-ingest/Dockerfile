FROM python:3.12-alpine
WORKDIR /app
COPY server.py .
RUN adduser -D -H app && chown -R app:app /app
USER app
ENV BIND=0.0.0.0 PORT=3041
EXPOSE 3041
CMD ["python", "-u", "server.py"]

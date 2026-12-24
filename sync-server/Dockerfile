FROM python:3.12-slim
WORKDIR /app
COPY app.py .
ENV PORT=8787
ENV SYNC_PIN=123456
ENV DATA_DIR=/data
VOLUME ["/data"]
EXPOSE 8787
CMD ["python", "app.py"]

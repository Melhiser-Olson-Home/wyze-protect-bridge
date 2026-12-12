FROM python:3.13-slim

WORKDIR /app
COPY server.py ui.py /app/

ENV PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]

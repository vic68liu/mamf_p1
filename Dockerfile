FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV MAMF_CONFIG_DIR=/app/config/round \
    MAMF_STATE_DIR=/app/state \
    PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "mamf.api:app", "--host", "0.0.0.0", "--port", "8000"]

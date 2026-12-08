FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --upgrade "pip>=26.3,<27" "setuptools>=84.1,<85" \
    && pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 deskbuddy \
    && useradd --uid 10001 --gid 10001 --no-create-home deskbuddy \
    && install -d -o 10001 -g 10001 -m 0700 /data /data/backups
COPY backend/ ./
USER 10001:10001
CMD ["python", "-m", "serve"]

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py bg.png JetBrainsMono-Bold.ttf ./
COPY bot ./bot

RUN chmod 0555 /app \
    && find /app/bot -type d -exec chmod 0555 {} + \
    && find /app/bot -type f -exec chmod 0444 {} + \
    && chmod 0444 /app/main.py /app/bg.png /app/JetBrainsMono-Bold.ttf \
    && groupadd --system app \
    && useradd --system --gid app --no-create-home --shell /usr/sbin/nologin app

USER app

CMD ["python3", "main.py"]

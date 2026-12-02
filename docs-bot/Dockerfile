FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml constraints.txt ./
COPY docsbot ./docsbot
RUN pip install --no-cache-dir -c constraints.txt . && useradd --system --uid 10001 docsbot
USER docsbot

EXPOSE 8000
CMD ["docsbot", "serve", "--host", "0.0.0.0", "--port", "8000"]

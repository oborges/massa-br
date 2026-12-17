# Roda o massa-br Studio em contêiner (qualquer sistema com Docker ou Podman).
# A partir da RAIZ do repositório:
#   docker build -f studio/Dockerfile -t massa-br-studio .
#   docker run --rm -p 8765:8765 massa-br-studio
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install ".[studio]"
COPY studio ./studio

RUN useradd --create-home studio
USER studio
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/info')"
CMD ["uvicorn", "studio.app:app", "--host", "0.0.0.0", "--port", "8765"]

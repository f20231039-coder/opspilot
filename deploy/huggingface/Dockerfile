# OpsPilot API as a Hugging Face Docker Space (free CPU: 2 vCPU, 16 GB RAM).
# Built from the folder scripts/deploy_space.py assembles: code, configs and the prebuilt index (data/).
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.9.* && useradd -m -u 1000 app
USER app
ENV HOME=/home/app HF_HOME=/home/app/.hf UV_LINK_MODE=copy PATH=/home/app/app/.venv/bin:$PATH
WORKDIR /home/app/app

COPY --chown=app pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=app src ./src
COPY --chown=app configs ./configs
RUN uv sync --frozen --no-dev
# Bake the search model into the image, so a cold start does not download 2 GB.
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3')"
COPY --chown=app data ./data

# Public deployment: run caps on, GitHub simulated (no token here), no paid fallback model.
ENV OPSPILOT_HOSTED__ENABLED=true \
    OPSPILOT_CONNECTORS__MODE=mock \
    OPSPILOT_GITHUB__SANDBOX_REPO=demo/opspilot-sandbox \
    OPSPILOT_MODELS__FALLBACK=""

EXPOSE 7860
CMD ["uvicorn", "opspilot.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "7860"]

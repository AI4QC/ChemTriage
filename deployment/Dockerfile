# ChemConsensus Docker Image
# Multi-stage build for minimal image size

FROM python:3.12-slim AS base

WORKDIR /app

# System dependencies for RDKit
RUN apt-get update && apt-get install -y --no-install-recommends \
    libboost-all-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast dependency resolution
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy project files
COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY data/ ./data/

# Install with lab profile (core + LLM, no heavy ML/RAG)
RUN uv pip install --system ".[lab]"

# Create non-root user for security
RUN useradd --create-home appuser && \
    mkdir -p /app/logs && \
    chown -R appuser:appuser /app
USER appuser

# Health check
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

EXPOSE 8501

# Default: run Streamlit dashboard
CMD ["python", "-m", "streamlit", "run", "src/chemconsensus/dashboard.py", \
     "--server.port=8501", "--server.address=0.0.0.0", \
     "--server.headless=true"]

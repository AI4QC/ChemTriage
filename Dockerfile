FROM python:3.11-slim

LABEL maintainer="Zongmin Zhang"
LABEL description="ChemConsensus: Multi-Agent Safety Framework for Chemical Synthesis"

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast dependency management
RUN pip install uv

# Copy project files
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
COPY data/ data/
COPY tests/ tests/

# Install the project
RUN uv pip install -e ".[dev]" --system

# Default: show help
ENTRYPOINT ["python", "-m", "chemconsensus.main"]
CMD ["--help"]

FROM python:3.11-slim

LABEL org.opencontainers.image.title="Decision Intelligence PyMC Analytical Runtime"
LABEL org.opencontainers.image.description="Isolated runtime for PyMC Bayesian risk modeling under ADR-009"
LABEL org.opencontainers.image.version="5.16.2"

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Create unprivileged runtime user
RUN useradd -m -u 10001 pymcuser
USER pymcuser

CMD ["python3"]

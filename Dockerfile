FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential=12.9 pkg-config=1.8.1-1 swig=4.1.0-0.2 \
    libcdio-dev=2.1.0-4 libiso9660-dev=2.1.0-4 \
    libsndfile1-dev=1.2.0-1+deb12u1 zlib1g-dev=1:1.2.13.dfsg-1+deb12u1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# pycdio's setup.py imports a sibling module and contains a Python 2 API reference.
RUN python -m venv /opt/audit && /opt/audit/bin/pip install --no-cache-dir \
    setuptools==84.2.1 wheel==0.48.0 packaging==26.4 && \
    PYTHONPATH=. CFLAGS=-DPyString_FromString=PyUnicode_FromString \
    /opt/audit/bin/pip install --no-cache-dir --no-build-isolation --no-deps -r requirements.txt && \
    /opt/audit/bin/pip check

FROM base AS ml-builder
COPY requirements-ml.txt .
RUN python -m venv /opt/ml && /opt/ml/bin/pip install --no-cache-dir \
    --only-binary=:all: --no-deps -r requirements-ml.txt && /opt/ml/bin/pip check

FROM base AS service
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg=7:5.1.9-0+deb12u1 flac=1.4.2+ds-2 libdiscid0=0.6.2-3 \
    libcdio19=2.1.0-4 libiso9660-11=2.1.0-4 libsndfile1=1.2.0-1+deb12u1 \
    libgomp1=12.2.0-14+deb12u1 tzdata=2026f-0+deb12u1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /opt/audit /opt/audit
ENV PATH="/opt/audit/bin:${PATH}" HOME=/tmp MUSIC_ROOT=/music DATA_ROOT=/data
WORKDIR /srv
COPY LICENSE ./LICENSE
COPY app/ ./app/
COPY scripts/ ./scripts/
USER 1000:1000
RUN arver --help >/dev/null && flac-detective --help >/dev/null && python -c 'import cdio, discid, soundfile'
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3).close()"]
CMD ["python", "-m", "app.server"]

FROM service AS runtime-ml
COPY --from=ml-builder /opt/ml /opt/ml
ENV ML_PYTHON=/opt/ml/bin/python
RUN /opt/ml/bin/python -c 'from flac_detective.analysis.new_scoring.rules.ml_classifier import _load_model, is_calibrated; assert _load_model() is not None and is_calibrated()'

FROM service AS runtime

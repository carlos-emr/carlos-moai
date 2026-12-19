# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only
FROM python:3.13-slim-trixie@sha256:8babce8949bb000dab731bfbba037feafc24364b72a509d4d7ef925dd4ac8fac AS dependencies
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MOAI_DATA=/data MOAI_TESSDATA=/opt/tessdata
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=bind,source=packages,target=/packages <<'SH'
set -eu
if ls /packages/*.whl >/dev/null 2>&1; then export PIP_NO_INDEX=1; fi
pip install --require-hashes --no-cache-dir --disable-pip-version-check --only-binary=:all: --find-links=/packages -r requirements.txt
mkdir -p /opt/tessdata
if test -f /packages/eng.traineddata; then
  cp /packages/eng.traineddata /opt/tessdata/
else
  python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata', '/opt/tessdata/eng.traineddata')"
fi
echo '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2  /opt/tessdata/eng.traineddata' | sha256sum -c -
if test -f /packages/fra.traineddata; then
  cp /packages/fra.traineddata /opt/tessdata/
else
  python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/fra.traineddata', '/opt/tessdata/fra.traineddata')"
fi
echo 'ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca  /opt/tessdata/fra.traineddata' | sha256sum -c -
chmod 644 /opt/tessdata/*.traineddata
groupadd --gid 10001 moai
useradd -M -d /app -u 10001 -g moai moai
install -d -m 0700 -o moai -g moai /data
SH
RUN --mount=type=bind,source=ai-packages,target=/ai-packages --mount=type=bind,source=requirements-ai.txt,target=/ai.txt <<'SH'
set -eu
if ls /ai-packages/*.whl >/dev/null 2>&1; then export PIP_NO_INDEX=1; fi
pip install --disable-pip-version-check --no-cache-dir --require-hashes --only-binary=:all: --find-links=/ai-packages -r /ai.txt
python -c "import cv2, onnxruntime, pydantic, rapidfuzz, sentencepiece, spacy; spacy.blank('xx')"
SH

FROM dependencies AS runtime
LABEL org.opencontainers.image.version="0.8-alpha"
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN --mount=type=bind,source=.,target=/src <<'SH'
set -eu
cp -R /src/LICENSE /src/manage.py /src/moai /src/tests /src/contracts /src/defaults /src/examples /src/requirements-ai.txt /app/
mkdir public && chmod -R a+rX /app
SH
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "moai.wsgi:application", "--bind=0.0.0.0:8000", "--no-control-socket", "--workers=1", "--threads=4", "--timeout=60", "--worker-tmp-dir=/tmp"]

FROM runtime AS benchmark
USER root
RUN --mount=type=bind,source=packages,target=/packages --mount=type=bind,source=bench,target=/src --mount=type=bind,source=requirements-benchmark.txt,target=/bench.txt <<'SH'
set -eu
if ls /packages/reportlab*.whl >/dev/null 2>&1; then export PIP_NO_INDEX=1; fi; pip install --disable-pip-version-check --no-deps --no-cache-dir --only-binary=:all: --require-hashes --find-links=/packages -r /bench.txt
cp -R /src /app/bench
chmod -R a+rX /app/bench
SH
USER 10001:10001
CMD ["python", "-m", "bench"]

FROM runtime AS office

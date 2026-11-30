FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# OpenCV system libraries
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install pipenv
COPY Pipfile Pipfile.lock ./

# cpu (default): small CPU-only torch. cuda: NVIDIA GPU build, see docker-compose.gpu.yml
# The "-i" line pipenv writes would override the extra index, so it is dropped.
ARG TORCH_VARIANT=cpu
RUN case "$TORCH_VARIANT" in \
        cpu) EXTRA_INDEX="--extra-index-url https://download.pytorch.org/whl/cpu" ;; \
        cuda) EXTRA_INDEX="" ;; \
        *) echo "TORCH_VARIANT must be cpu or cuda" >&2; exit 1 ;; \
    esac \
    && pipenv requirements | grep -v '^-i ' > requirements.txt \
    && pip install $EXTRA_INDEX -r requirements.txt \
    && rm requirements.txt

COPY . .

# Bake YOLO weights into the image
RUN python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

EXPOSE 5001
CMD ["python", "-m", "ml_client.app"]

# PR Kitchen

[![Web app CI](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/web-app.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/web-app.yml)
[![ML client CI](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/ml-client.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/ml-client.yml)

PR Kitchen estimates restaurant wait times and room busyness from uploaded photos. For a line photo, the app counts the people in line and uses the average service time you enter to estimate your wait. For a room photo, it counts the people and estimates how busy the room is, using the seating capacity if you provide it.

The app runs in three Docker containers. Flask serves the web interface, a YOLO-based machine learning service detects people, and MongoDB stores analyses for the history page.

## Team members

- [Jade Leong](https://github.com/jade-leong)
- [Risha Chada](https://github.com/rishachada)
- [Sanjana Chauhan](https://github.com/schauhans)
- [Seth DeRusha](https://github.com/sethderusha)
- [Yufei Huang](https://github.com/yufeiihuang)

## Task board

[PR Kitchen task board](https://github.com/orgs/software-students-fall2026/projects/106)

## Setup

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) or Docker Engine with Docker Compose
- Python 3.14 and [Pipenv](https://pipenv.pypa.io/) for local Python development

### Configure

From the repository root, copy the example configuration:

```bash
cp env.example .env
```

In Windows PowerShell, use `Copy-Item env.example .env`.

Generate a Flask session key:

```bash
python3 -c 'import secrets; print(secrets.token_hex(32))'
```

Replace the placeholder on the `SECRET_KEY=` line in your local `.env` with the generated value. Keep only the placeholder in the committed `env.example`.

### Run with Docker

From the repository root, run:

```bash
docker compose up --build
```

Open <http://localhost:5050>.

The ML client uses a CPU-only build of PyTorch by default. On a machine with an NVIDIA GPU and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), you can use the GPU build:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

### Run locally

Start MongoDB:

```bash
docker run --name mongodb -d -p 27017:27017 mongo
```

From the repository root, start the ML client:

```bash
cd machine-learning-client
pipenv sync --dev
pipenv run python -m ml_client.app
```

In another terminal, start from the repository root and run the web app:

```bash
cd web-app
pipenv sync --dev
pipenv run flask --app app run --port 5050
```

Open <http://localhost:5050>.

## Database and configuration

Docker Compose starts MongoDB using the official MongoDB image. For local development, use the MongoDB container from the **Run locally** section.

- `MONGO_URI` sets the MongoDB address. Use `mongodb://localhost:27017` when running the Python services locally. Docker Compose uses `mongodb://mongodb:27017` inside the containers.
- `MONGO_DBNAME` sets the database name. The default is `prkitchen`.
- `ML_CLIENT_URL` tells Flask where to reach the ML service. The local default is `http://localhost:5001`.
- `SECRET_KEY` signs Flask login sessions. Generate a fresh value and set it in your local `.env`.
- `YOLO_MODEL` selects the people-detection model. The example uses `yolov8n.pt`.
- `YOLO_CONFIDENCE` sets the minimum confidence for a detection. The example uses `0.25`.
- `DOCKERHUB_USERNAME` identifies the Docker Hub account used for image names. Use your team’s configured account.

No starter data is needed. The database starts empty and gains records as photos are analyzed.

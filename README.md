# PR Kitchen

[![web-app](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/web-app.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/web-app.yml)
[![ml-client](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/ml-client.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-PR-kitchen/actions/workflows/ml-client.yml)

This web app estimates restaurant wait times and room busyness from uploaded photos. For a line photo, the app counts the people in line and combines that count with the average service time you enter to estimate your wait. For a room photo, it counts the people and estimates how busy the room is, using the seating capacity if you provide it.

The app runs in three Docker containers. Flask serves the web interface, a YOLO-based machine learning service detects people, and MongoDB stores analyses for the history page.

Team Members:
- [Jade Leong](https://github.com/jade-leong)
- [Risha Chada](https://github.com/rishachada)
- [Sanjana Chauhan](https://github.com/schauhans)
- [Seth DeRusha](https://github.com/sethderusha)
- [Yufei Huang](https://github.com/yufeiihuang)

## Setup

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- For local development: Python 3.14 and [pipenv](https://pipenv.pypa.io/)

### Configure
 
```bash
cp env.example .env
```

### Run with Docker
 
```bash
docker compose up --build
```

The web app runs at <http://localhost:5050>.

The ML client uses a CPU-only build of PyTorch by default, which is what runs on Macs (containers can't use the Mac's GPU). On a machine with an NVIDIA GPU and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), you can use the GPU build instead:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```
 
### Run locally

```bash
docker run --name mongodb -d -p 27017:27017 mongo

cd machine-learning-client
pipenv install --dev
pipenv run python -m ml_client.app

# in another terminal
cd web-app
pipenv install --dev
pipenv run flask --app app run --port 5050
```

## Database

The database is MongoDB, run in a Docker container from MongoDB's official image.

- **With Docker Compose:** `docker compose up --build` starts the database along with the other containers.
- **Locally:** start it with `docker run --name mongodb -d -p 27017:27017 mongo` (see "Run locally" above).
The database settings are in `.env` (copied from `env.example`):

- `MONGO_URI`: the database address (`mongodb://localhost:27017`). Docker Compose sets this to `mongodb://mongodb:27017` for the containers.
- `MONGO_DBNAME`: the database name (`prkitchen`).
No starter data is needed. The database starts empty, and the machine learning client adds results as photos are analyzed.

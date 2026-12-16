# iView

iView is a web platform for managing and analyzing electron-microscopy images of plant
tissues. It brings image management, AI-assisted annotation, model training and
prediction, measurement, statistics and serial-section 3D reconstruction into one
browser-based workflow.

This repository contains the source code of the parts of the platform described in the
paper: the web front end, the back end with its database schema, the task workers and the
model service.

## Online demo

A running instance of iView is available at <http://xtlab.hzau.edu.cn/emview>.
Sign in with the demo account:

- Username: `iview_demo`
- Password: `demo@2026`

The demo account is an ordinary user in the *Public demo* research group, which holds the
example images and tasks. Everyone who uses this account sees the same data, so please do
not upload confidential images.

## Features

| Area | What it does |
|---|---|
| Accounts and projects | Users, roles and permissions, research groups, projects, shared dictionaries (microscopes, sample types, organs, target structures) |
| Image library | Upload (TIFF, JPEG, PNG, BMP, MRC; DM3/DM4 with the optional HyperSpy reader) with metadata, scale-bar reading and calibration, browsing and filtering, experiment groups, archive, download |
| Annotation | Polygon and mask annotation, AI pre-labeling, interactive SAM 2 segmentation, annotation tasks with review |
| Models | Dataset building, YOLO and nnU-Net training, evaluation, publishing, batch prediction |
| Measurement and statistics | Object measures in calibrated units, image- and replicate-level summaries, group comparison with statistical tests, tables and figures |
| Serial sections | Stack import and calibration, slice alignment, SAM 2-assisted segmentation, mask versions, surface-mesh reconstruction, export of label volumes and meshes (napari, TIFF, OME-Zarr, GLB/STL) |

## Architecture

    browser ── frontend (Vue 3, Element Plus, ECharts, three.js)
                  │  /emview/api, /emview/media
                  ▼
              backend (FastAPI) ──── MySQL      (metadata, annotations, results)
                  │      │      └─── MinIO      (object storage)
                  │      └────────── Redis      (cache, task queue)
                  ▼
              worker (Celery: upload processing, AI, statistics, 3D reconstruction)
                  │
                  ▼
              model service (X-AnyLabeling-Server + iView models, GPU)

| Folder | Contents |
|---|---|
| `frontend/` | Vue 3 single-page application (built with Vite) |
| `backend/` | FastAPI application: `routers/` (HTTP API), `services/` (business logic), `models/mysql/` (database tables, SQLAlchemy ORM), `tasks/` (Celery tasks), `core/` (training, serial-section processing), `ai_workers/` (local inference adapters), `utils/` |
| `backend/scripts/` | `init_platform.py` (tables, dictionaries, first administrator) |
| `database/` | `schema.sql`, the MySQL schema generated from the ORM models (reference only; the back end creates missing tables at start-up) |
| `model-server/` | the iView additions to X-AnyLabeling-Server and scripts to install and run it |
| `docker/`, `docker-compose.yml` | container set-up for all services |

## Quick start with Docker

Requirements: Docker with Compose; for the model service, an NVIDIA GPU with the
NVIDIA Container Toolkit.

    cp .env.example .env              # then fill in the passwords and secrets
    docker compose up -d --build                  # web application without AI models
    docker compose --profile gpu up -d --build    # ... or including the model service
    docker compose exec backend python scripts/init_platform.py --admin-user admin

Download the model weights (iView models from Zenodo, doi:10.5281/zenodo.25184360, and SAM 2.1)
into the model service:

    docker compose --profile gpu run --rm model-server bash download_weights.sh /opt/xal
    docker compose --profile gpu restart model-server

Open `http://localhost:5001/emview/` and sign in as the administrator.

## Manual installation

Requirements: Python 3.10, Node.js 20, MySQL 8, Redis 7, MinIO, Tesseract OCR.

Create a MySQL user with rights on the database named in `DB_NAME` (`init_platform.py`
creates the database itself), and start MinIO with `EMVIEW_MINIO_ACCESS_KEY` and
`EMVIEW_MINIO_SECRET_KEY` from `.env` as its root user and password:

    mysql -u root -p -e "CREATE USER 'iview'@'localhost' IDENTIFIED BY '<DB_PASSWORD>';
                         GRANT ALL PRIVILEGES ON emview.* TO 'iview'@'localhost';"

    # back end
    cd backend
    python -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    cp ../.env.example ../.env          # fill in; set DB_HOST, MINIO_ENDPOINT, XAL_URL
    python scripts/init_platform.py --admin-user admin
    uvicorn app:app --host 0.0.0.0 --port 5001
    celery -A tasks.celery_app worker -Q ingest,ai,stats,default     # in a second shell
    # on macOS add --pool solo: PyTorch training cannot run in a forked worker there

    # front end (development server with hot reload on port 5173)
    cd frontend
    npm ci
    npm run dev
    # or build once; the back end serves backend/static/dist
    npm run build
    mkdir -p ../backend/static && rm -rf ../backend/static/dist && cp -r dist ../backend/static/dist

    # model service (GPU machine; CPU works too, see model-server/README.md)
    cd model-server && bash install.sh

All settings are read from environment variables or the `.env` file in the repository root;
`.env.example` lists them. The back end refuses to start when a required secret is missing.

## Database

The back end creates any missing tables from the ORM models in `backend/models/mysql/`
when it starts. `database/schema.sql` shows the resulting MySQL schema.
`backend/scripts/seed_data.json` holds the starter dictionaries and roles that
`init_platform.py` inserts.

## License

iView is released under the GNU Affero General Public License v3.0 (see `LICENSE`).
Third-party components and their licenses are listed in `NOTICE`.

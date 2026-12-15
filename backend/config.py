"""iView back-end settings.

Every value that depends on the installation (addresses, ports, paths, credentials)
is read from environment variables. Secrets have no default: the server refuses to
start when a required secret is missing. See .env.example in the repository root.
"""
import os


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name, "1" if default else "0").lower()
    return raw in ("1", "true", "yes", "on")


def _load_env_file(path: str) -> None:
    """Load KEY=VALUE lines into os.environ; variables already set take precedence."""
    if not path or not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def _require_secret(name: str) -> str:
    """Return a required secret; raise if it is missing (the value is never logged)."""
    value = _env(name)
    if not value:
        raise RuntimeError(
            f"Missing required setting {name}: set it in the environment or in {ENV_FILE}"
        )
    return value


BACKEND_ROOT = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = _env("IVIEW_ENV_FILE", os.path.join(os.path.dirname(BACKEND_ROOT), ".env"))
_load_env_file(ENV_FILE)


# ============ Basics ============
# URL prefix of the API, the media files and the front end (must match frontend/src/api/config.js)
PROJECT_NAME = "emview"
PORT = _env_int("PORT", 5001)


# ============ MySQL ============
DB_HOST = _env("DB_HOST", "localhost")
DB_PORT = _env("DB_PORT", "3306")
DB_USER = _env("DB_USER", "iview")
DB_PASSWORD = _env("DB_PASSWORD")
DB_NAME = _env("DB_NAME", "emview")
DB_CHARSET = _env("DB_CHARSET", "utf8mb4")

DATABASE_URL = (
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset={DB_CHARSET}"
)
# Server-level connection (no database name), used to create the database on first start
DATABASE_ROOT_URL = (
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/?charset={DB_CHARSET}"
)


# ============ JWT ============
JWT_SECRET_KEY = _require_secret("EMVIEW_JWT_SECRET")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = _env_int("JWT_EXPIRE_MINUTES", 1440)


# ============ E-mail notifications (optional) ============
EMAIL_HOST = _env("EMAIL_HOST")
EMAIL_PORT = _env_int("EMAIL_PORT", 465)
EMAIL_USER = _env("EMAIL_USER")
EMAIL_PASSWORD = _env("EMAIL_PASSWORD")
EMAIL_USE_SSL = _env_bool("EMAIL_USE_SSL", True)
EMAIL_NOTIFY_ENABLED = _env_bool("EMVIEW_NOTIFY", False)
# Write messages to data/email_outbox instead of sending them (for testing)
EMAIL_FILE_SINK = _env_bool("EMVIEW_EMAIL_SINK", False)
EMAIL_SINK_DIR = "data/email_outbox"
EMAIL_NOTIFY_ADMIN = _env("EMAIL_NOTIFY_ADMIN")


# ============ Redis (cache and Celery broker) ============
REDIS_HOST = _env("REDIS_HOST", "127.0.0.1")
REDIS_PORT = _env_int("REDIS_PORT", 6379)
REDIS_PASSWORD = _env("REDIS_PASSWORD") or None
REDIS_DB_CACHE = 0
REDIS_DB_CELERY_BROKER = 1
REDIS_DB_CELERY_BACKEND = 2


def _redis_url(db_index: int) -> str:
    """Build a redis:// URL for one Redis database index."""
    auth = f":{REDIS_PASSWORD}@" if REDIS_PASSWORD else ""
    return f"redis://{auth}{REDIS_HOST}:{REDIS_PORT}/{db_index}"


REDIS_URL_CACHE = _redis_url(REDIS_DB_CACHE)
CELERY_BROKER_URL = _redis_url(REDIS_DB_CELERY_BROKER)
CELERY_RESULT_BACKEND = _redis_url(REDIS_DB_CELERY_BACKEND)


# ============ MinIO object storage ============
MINIO_ENDPOINT = _env("MINIO_ENDPOINT", "127.0.0.1:9000")
MINIO_ACCESS_KEY = _require_secret("EMVIEW_MINIO_ACCESS_KEY")
MINIO_SECRET_KEY = _require_secret("EMVIEW_MINIO_SECRET_KEY")
MINIO_SECURE = _env_bool("MINIO_SECURE", False)
MINIO_BUCKETS = {
    "raw": "emview-raw",
    "normalized": "emview-norm",
    "masks": "emview-masks",
    "overlays": "emview-overlays",
    "exports": "emview-exports",
    "reports": "emview-reports",
}


# ============ Celery ============
CELERY_QUEUES = ("ingest", "ai", "stats", "default")
CELERY_TASK_TIME_LIMIT = 1800
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = _env("CELERY_TIMEZONE", "UTC")


# ============ AI inference ============
# auto: cuda:0 on Linux/Windows when available, mps on macOS, otherwise cpu
AI_DEVICE = _env("AI_DEVICE", "auto")
AI_MODEL_DIR = "static/ai_models"
# Local fallback weights for the organelle model (the model service is used when available)
PLANT_ORGANELLE_YOLO_WEIGHTS = "static/ai_models/yolo/plant_organelle_seg/best.pt"
PLANT_ORGANELLE_YOLO_MODEL_ID = "organelle7_instance__v1"
YOLO_INFER_IMGSZ = 1024
YOLO_SKIP_CLASS_NAMES = ("background", "bg")
NNUNET_MIN_OBJECT_AREA = 32
# nnU-Net v2 uses torch.compile by default; keep it off unless the compiler toolchain works
NNUNET_COMPILE = _env_bool("NNUNET_COMPILE", False)
# Same default as the model service (organelle7_instance conf_threshold)
AI_DEFAULT_CONF_THRESHOLD = 0.25
AI_BATCH_SIZE = 4

# Test-set evaluation: 0 means all test images; with a limit the report states the number used
MODEL_EVAL_MAX_SAMPLES = 0
# Mask IoU threshold for instance matching in evaluation
MODEL_EVAL_IOU_THRESHOLD = 0.5
# Images whose mean prediction confidence is below this value are suggested for review first
ACTIVE_LEARNING_MIN_CONF = 0.6
ACTIVE_LEARNING_DEFAULT_LIMIT = 10
# Two annotators' polygons of the same class with IoU above this value count as a conflict
ANNOTATION_CONFLICT_IOU_THRESHOLD = 0.5

# PCA clustering preview: image-level shape measures, PCA and k-means
PCA_CLUSTER_DEFAULT_K = 3
PCA_CLUSTER_MAX_SAMPLES = 500

# Local SAM 2 (Hydra config name and weights); the model service is used when available
SAM2_DEFAULT_MODEL_ID = "sam2_hiera_tiny"
SAM2_MODEL_CFG = "configs/sam2.1/sam2.1_hiera_t.yaml"
SAM2_CHECKPOINT = "static/ai_models/sam2/sam2.1_hiera_tiny.pt"
SAM2_POINTS_PER_SIDE = 16
SAM2_MAX_OBJECTS = 80
# Minimum ROI side for brush/contour prompts (point prompts use SAM2_ROI_SIZE)
SAM2_MASK_MIN_ROI = 128
SAM2_ROI_PADDING = 160
SAM2_ROI_SIZE = 2048
SAM2_MAX_IMAGE_SIZE = 1024

# Optional image-quality scoring weights (JSON calibration, optional MLP .pt)
IQA_WEIGHTS = "static/ai_models/iqa/calibration_v1.json"
IQA_DL_WEIGHTS = "static/ai_models/iqa/metrics_mlp_v1.pt"


# ============ Files and limits ============
# Data root (images, masks, exports); relative paths are resolved from backend/
DATA_DIR = _env("IVIEW_DATA_DIR", "../data")
LOG_DIR = _env("IVIEW_LOG_DIR", "logs")
UPLOAD_MAX_SIZE = 200 * 1024 * 1024
UPLOAD_BATCH_MAX_FILES = 200
# Upload chunk size; keep it below the request-body limit of any reverse proxy in front
UPLOAD_CHUNK_BYTES = 512 * 1024
UPLOAD_GATEWAY_BODY_LIMIT = 700 * 1024
UPLOAD_CHUNK_SESSION_TTL_SEC = 6 * 3600
GALLERY_PDF_MAX_IMAGES = 40
GALLERY_PDF_MAX_IMAGE_BYTES = 8 * 1024 * 1024
LABEL_UPLOAD_MAX_BYTES = 100 * 1024 * 1024
LABEL_ZIP_MAX_FILES = 500
LABEL_ZIP_MAX_UNCOMPRESSED = 200 * 1024 * 1024
COCO_UPLOAD_MAX_BYTES = LABEL_UPLOAD_MAX_BYTES
MODEL_UPLOAD_MAX_BYTES = 600 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = (".tif", ".tiff", ".jpg", ".jpeg", ".png", ".bmp")
# Raw electron-microscopy formats (dm3/dm4 via HyperSpy, mrc via mrcfile)
ALLOWED_EM_RAW_EXTENSIONS = (".dm3", ".dm4", ".mrc")

# Automatic quality check after upload (off: 16-bit TIFFs are often misjudged)
INGEST_AUTO_QC = False
# Try to read the scale bar after upload (a failure does not block the upload)
INGEST_AUTO_SCALE = True
# Extensions that get a normalized PNG copy for display (the original file is kept)
INGEST_NORMALIZE_EXTENSIONS = (".bmp", ".jpg", ".jpeg", ".tif", ".tiff")
INGEST_NORMALIZE_RASTER = True
INGEST_NORMALIZE_BMP = INGEST_NORMALIZE_RASTER

# Tesseract executable for scale-bar OCR; empty means look it up on PATH
TESSERACT_CMD = _env("TESSERACT_CMD")

# Scale plausibility check.
# pixel size x image width x magnification is roughly constant for one microscope (in um).
# Keys are "MICROSCOPE@IMAGE_WIDTH" or "MICROSCOPE"; leave empty to use the median of
# calibrated images of the same microscope. Example: {"TEM@4608": 62800.0}
SCALE_MICROSCOPE_CONSTANT_UM: dict = {}
# Minimum number of calibrated images of the same microscope for the median reference
SCALE_CONSTANT_MIN_PEERS = 5
# Relative deviation from the median reference that marks a scale for review
SCALE_CONSTANT_TOLERANCE = 0.20
# Tolerance when a configured constant is used; can be relaxed per key
SCALE_PRESET_CONSTANT_TOLERANCE = 0.05
SCALE_PRESET_CONSTANT_TOLERANCE_BY_KEY: dict = {}
# Plausible pixel-size range (um/px); values outside are marked for review
SCALE_PIXEL_SIZE_RANGE_UM = (1e-5, 50.0)
# Relative difference between the scale-bar reading and the file-header pixel size that
# marks a scale for review
SCALE_HEADER_TOLERANCE = 0.05

# Mock training (force_mock / seed_*) is for test installations only
TRAINING_ALLOW_MOCK = _env_bool("TRAINING_ALLOW_MOCK", False)


# ============ Model service (X-AnyLabeling-Server with the iView models) ============
XANYLABELING_SERVER_ENABLED = _env_bool("XAL_ENABLED", True)
XANYLABELING_SERVER_URL = _env("XAL_URL", "http://127.0.0.1:8008")
# Must match the API key configured in the model service
XANYLABELING_SERVER_API_KEY = _require_secret("EMVIEW_XAL_API_KEY")
XANYLABELING_SERVER_TIMEOUT = 300
XANYLABELING_SERVER_PORT = _env_int("XAL_PORT", 8008)
XANYLABELING_SERVER_GPU_DEVICES = [0]
XANYLABELING_SERVER_GPU_PREFER = 0
XANYLABELING_SERVER_GPU_DEVICE = _env("XAL_GPU_DEVICE", "cuda:0")
XANYLABELING_SERVER_DEFAULT_MODEL = "organelle7_instance"
# Address shown to users for desktop clients; empty hides it
XANYLABELING_SERVER_PUBLIC_URL = _env("EMVIEW_XAL_PUBLIC_URL")
# Pre-labeling back end: auto (model service when reachable) | local | xal_server
ANNOTATION_PRELABEL_BACKEND = "auto"
XANYLABELING_SERVER_PRELABEL_ENABLED = True
XAL_PRELABEL_MAX_RETRIES = 5
XAL_PRELABEL_RETRY_DELAY_SEC = 60
# Install folder of the model service (model YAML files are written there on publish)
XANYLABELING_SERVER_ROOT = _env("XAL_ROOT", os.path.join(os.path.dirname(BACKEND_ROOT), "model-server"))
# Folder that holds the released model weights
XAL_WEIGHTS_DIR = _env("XAL_WEIGHTS_DIR", os.path.join(XANYLABELING_SERVER_ROOT, "weights", "iview"))
XANYLABELING_SERVER_AUTO_SYNC_ON_REGISTER = True
# When a model is published, write its model-service configuration
XANYLABELING_SERVER_AUTO_SYNC_ON_PUBLISH = True
# Restart the model service after publishing so that new YOLO weights are loaded
XANYLABELING_SERVER_RELOAD_ON_PUBLISH = _env_bool("XAL_RELOAD_ON_PUBLISH", False)

# Interactive models offered on the annotation page when the model service cannot be read
XAL_INTERACTIVE_DEFAULT_MODEL_ID = "sam2_hiera_tiny"
XAL_INTERACTIVE_MODEL_CHOICES = [
    "sam2_hiera_tiny",
    "micro_sam_vit_b_em_organelles",
]
# Pinned micro-SAM package version
MICRO_SAM_PACKAGE_VERSION = "1.8.2"


# ============ CORS ============
# Extra allowed origins: comma-separated list in EMVIEW_CORS_ORIGINS
CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5001",
    "http://127.0.0.1:5001",
] + [o.strip() for o in _env("EMVIEW_CORS_ORIGINS").split(",") if o.strip()]


# ============ URL prefixes ============
API_PREFIX = f"/{PROJECT_NAME}/api"
MEDIA_PREFIX = f"/{PROJECT_NAME}/media"

# ============ Read-only demo accounts ============
# Users with these roles or user names cannot save, change or delete anything;
# compute-only requests (SAM prompts, 3D previews) are still allowed.
DEMO_READONLY_ROLES = ("reviewer",)
DEMO_READONLY_USERNAMES = tuple(
    u.strip() for u in _env("DEMO_READONLY_USERNAMES", "reviewer").split(",") if u.strip()
)

# OpenAPI documentation (/docs); off in production
OPENAPI_ENABLED = _env_bool("OPENAPI_ENABLED", False)

# Sub-folders of data/ that are never served as static media (use the download API instead)
MEDIA_STATIC_BLOCKED_PREFIXES = (
    "exports/",
    "reports/",
    "email_outbox/",
    "models/",
    "annotation_tasks/",
    "minio/",
)

# Maximum pixels per image (larger images are rejected as decompression bombs)
IMAGE_MAX_PIXELS = 1_000_000_000

# Media authentication cookie (set at sign-in and by /auth/me; HttpOnly)
MEDIA_COOKIE_NAME = "emview_media_token"


# ============ Serial sections (SBF-SEM stacks) ============
# One project holds one stack; every slice is one image row.
# Stack state, alignment, segmentation and reconstruction files live in data/sbfsem/{stack_id}/
SBFSEM_SUBDIR = "sbfsem"
SBFSEM_MASK_SUBDIR = "masks/sbfsem"
# Default physical calibration (um); overridden by pixel_um / slice_z_um of the stack
SBFSEM_IMAGE_PIXEL_UM = 0.01125
SBFSEM_SLICE_Z_UM = 0.5
# 3D mesh algorithm: surface_nets (VTK/PyVista) or skimage (marching cubes)
SBFSEM_MESH_ENGINE = _env("SBFSEM_MESH_ENGINE", "surface_nets")
# Maximum width of browse previews
SBFSEM_PREVIEW_MAX_WIDTH = 2400
# Width of cached browse previews (matches the front-end default)
SBFSEM_PREVIEW_CACHE_WIDTH = 1024
SBFSEM_PREVIEW_CACHE_AUTO = True
SBFSEM_PREVIEW_CACHE_ASYNC = True
SBFSEM_ALIGNMENT_ASYNC = True
# Longest side of segmentation masks (px); applies to new stacks
SBFSEM_MASK_MAX_WIDTH = 2048
# XY voxel refinement before meshing (2 halves the voxel edge)
SBFSEM_MESH_XY_REFINE = 2
# Laplacian smoothing iterations (0 = off) and strength (0.2-0.5)
SBFSEM_MESH_SMOOTH_ITERATIONS = 4
SBFSEM_MESH_SMOOTH_LAMBDA = 0.33
# GLB simplification: kept fraction of faces in previews and in final reconstructions
SBFSEM_GLB_PREVIEW_DECIMATE_RATIO = 0.4
SBFSEM_GLB_FORMAL_DECIMATE_RATIO = 0.92
# Block-browser downsampling
SBFSEM_BLOCK_PREVIEW_Z_STEP = 2
SBFSEM_BLOCK_PREVIEW_MAX_XY = 320
SBFSEM_BLOCK_PRINT_Z_STEP = 2
SBFSEM_BLOCK_PRINT_MAX_XY = 384
SBFSEM_BLOCK_LARGE_XY_THRESHOLD = 2048
SBFSEM_BLOCK_HIGH_Z_SOFT = 500
SBFSEM_BLOCK_HIGH_Z_HARD = 1000
SBFSEM_BLOCK_HIGH_Z_EXTREME = 2000
# Block-browser downsampling for stacks below SBFSEM_BLOCK_LARGE_XY_THRESHOLD
SBFSEM_VOLUME_BRICK_PREVIEW_Z_STEP = 2
SBFSEM_VOLUME_BRICK_PREVIEW_MAX_XY = 384
# Without a cache, stacks with at least this many slices build the block-browser brick in Celery
SBFSEM_VOLUME_BRICK_ASYNC_SLICE_THRESHOLD = 600

# SAM 2 / SAM 3 for stacks run on the model service
SBFSEM_SAM2_DEFAULT_MODEL = XAL_INTERACTIVE_DEFAULT_MODEL_ID
SBFSEM_SAM3_DEFAULT_MODEL = "segment_anything_3"
# Local SAM 2 fallback when the model service is unavailable (empty checkpoint = off)
SBFSEM_SAM2_MODEL_CFG = "configs/sam2/sam2_hiera_t.yaml"
SBFSEM_SAM2_CHECKPOINT = _env("SBFSEM_SAM2_CHECKPOINT")
SBFSEM_SAM2_DEVICE = "auto"
# Send the browse-preview JPEG to the model service instead of the full-size slice
SBFSEM_SAM2_USE_PREVIEW_INFERENCE = True

# MinIO object storage connection utility
import os
from typing import BinaryIO, Optional

from minio import Minio
from minio.error import S3Error
import urllib3

import config
from utils.log_util import get_logger


logger = get_logger("minio_db")


_minio_client: Optional[Minio] = None
_minio_probe_done = False


def reset_minio_client() -> None:
    """Clear the MinIO client cache (if MinIO starts after the backend, restart the backend or call this and then ensure_buckets)"""
    global _minio_client, _minio_probe_done
    _minio_client = None
    _minio_probe_done = False


def _ensure_buckets_on(client: Minio) -> None:
    """Ensure the business buckets exist on the connected client"""
    for key, bucket in config.MINIO_BUCKETS.items():
        try:
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket)
                logger.info("Creating MinIO bucket: %s", bucket)
        except S3Error as exc:
            logger.warning("MinIO bucket check failed %s: %s", bucket, exc)


def get_minio() -> Optional[Minio]:
    """Get the MinIO client

    Returns:
        Minio instance; None if the connection fails (lets the platform degrade to no-object-storage mode)
    """
    global _minio_client, _minio_probe_done
    if _minio_client is not None:
        return _minio_client
    if _minio_probe_done:
        return None
    _minio_probe_done = True
    try:
        client = Minio(
            endpoint=config.MINIO_ENDPOINT,
            access_key=config.MINIO_ACCESS_KEY,
            secret_key=config.MINIO_SECRET_KEY,
            secure=config.MINIO_SECURE,
            http_client=urllib3.PoolManager(
                timeout=urllib3.Timeout(connect=2.0, read=5.0),
                retries=False,
            ),
        )
        # Self-check: list buckets
        list(client.list_buckets())
        _minio_client = client
        logger.info("MinIO connected %s", config.MINIO_ENDPOINT)
        _ensure_buckets_on(client)
        return _minio_client
    except Exception as exc:
        logger.warning(
            "MinIO connection failed; falling back to local file storage (not retried in this process): %s", exc)
        return None


def get_storage_overview() -> dict:
    """Count objects and volume of each business bucket (for the dashboard overview)

    Returns:
        status: ok / unavailable
        total_objects / total_bytes
        buckets: [{key, bucket, objects, bytes}, ...]
    """
    client = get_minio()
    if client is None:
        return {
            "status": "unavailable",
            "total_objects": 0,
            "total_bytes": 0,
            "buckets": [],
        }
    buckets_out = []
    total_objects = 0
    total_bytes = 0
    for key, bucket_name in config.MINIO_BUCKETS.items():
        obj_count = 0
        size_sum = 0
        try:
            for obj in client.list_objects(bucket_name, recursive=True):
                obj_count += 1
                size_sum += int(getattr(obj, "size", 0) or 0)
        except Exception as exc:
            logger.warning("MinIO listing failed %s: %s", bucket_name, exc)
            buckets_out.append({
                "key": key,
                "bucket": bucket_name,
                "objects": 0,
                "bytes": 0,
                "error": str(exc),
            })
            continue
        total_objects += obj_count
        total_bytes += size_sum
        buckets_out.append({
            "key": key,
            "bucket": bucket_name,
            "objects": obj_count,
            "bytes": size_sum,
        })
    return {
        "status": "ok",
        "total_objects": total_objects,
        "total_bytes": total_bytes,
        "buckets": buckets_out,
    }


def ensure_buckets() -> None:
    """Ensure all business buckets exist"""
    client = get_minio()
    if client is None:
        return
    _ensure_buckets_on(client)


def put_object(bucket_key: str, object_name: str, data: BinaryIO, length: int,
               content_type: str = "application/octet-stream") -> bool:
    """Upload an object to the given bucket

    Args:
        bucket_key: key of MINIO_BUCKETS (raw/normalized/...)
        object_name: object path
        data: binary stream
        length: stream length
        content_type: MIME type

    Returns:
        whether the upload succeeded
    """
    client = get_minio()
    if client is None:
        return False
    bucket = config.MINIO_BUCKETS.get(bucket_key)
    if not bucket:
        logger.error("Unknown bucket key: %s", bucket_key)
        return False
    try:
        client.put_object(bucket, object_name, data, length, content_type=content_type)
        return True
    except Exception as exc:
        logger.error("MinIO upload failed %s/%s: %s", bucket, object_name, exc)
        return False


def object_exists(bucket_key: str, object_name: str) -> bool:
    """Check whether the object already exists in MinIO

    Args:
        bucket_key: key of MINIO_BUCKETS
        object_name: object key

    Returns:
        whether it exists; False when MinIO is unavailable
    """
    client = get_minio()
    if client is None:
        return False
    bucket = config.MINIO_BUCKETS.get(bucket_key)
    if not bucket:
        return False
    key = object_name.replace(os.sep, "/")
    try:
        client.stat_object(bucket, key)
        return True
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchObject", "NoSuchBucket"):
            return False
        logger.warning("MinIO stat failed %s/%s: %s", bucket, key, exc)
        return False
    except Exception as exc:
        logger.warning("MinIO stat error %s/%s: %s", bucket, key, exc)
        return False


def download_object_file(bucket_key: str, object_name: str, abs_path: str) -> bool:
    """Download an object from MinIO to a local file

    Args:
        bucket_key: key of MINIO_BUCKETS
        object_name: object key (same as the path relative to data/)
        abs_path: absolute local path

    Returns:
        whether the download succeeded
    """
    client = get_minio()
    if client is None:
        return False
    bucket = config.MINIO_BUCKETS.get(bucket_key)
    if not bucket:
        logger.error("Unknown bucket key: %s", bucket_key)
        return False
    key = object_name.replace(os.sep, "/")
    try:
        parent = os.path.dirname(abs_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        client.fget_object(bucket, key, abs_path)
        logger.info("MinIO download succeeded %s/%s -> %s", bucket, key, abs_path)
        return True
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchObject", "NoSuchBucket"):
            return False
        logger.warning("MinIO download failed %s/%s: %s", bucket, key, exc)
        return False
    except Exception as exc:
        logger.warning("MinIO download error %s/%s: %s", bucket, key, exc)
        return False


def put_object_file(bucket_key: str, object_name: str, abs_path: str,
                    content_type: str = "application/octet-stream") -> bool:
    """Upload from a local file to MinIO

    Args:
        bucket_key: key of MINIO_BUCKETS
        object_name: object key (preferably same as the path relative to data/)
        abs_path: absolute local path
        content_type: MIME type
    """
    client = get_minio()
    if client is None:
        return False
    bucket = config.MINIO_BUCKETS.get(bucket_key)
    if not bucket:
        logger.error("Unknown bucket key: %s", bucket_key)
        return False
    if not os.path.isfile(abs_path):
        return False
    try:
        size = os.path.getsize(abs_path)
        with open(abs_path, "rb") as fp:
            client.put_object(bucket, object_name.replace(os.sep, "/"), fp, size,
                              content_type=content_type)
        logger.info("MinIO sync succeeded %s/%s", bucket, object_name)
        return True
    except Exception as exc:
        logger.error("MinIO file upload failed %s/%s: %s", bucket, object_name, exc)
        return False

import json
from typing import Any, Optional

import redis

import config
from utils.log_util import get_logger


logger = get_logger("redis_db")


_redis_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    """Get the shared Redis client

    Returns:
        redis.Redis singleton
    """
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=config.REDIS_HOST,
            port=config.REDIS_PORT,
            db=config.REDIS_DB_CACHE,
            password=config.REDIS_PASSWORD,
            decode_responses=True,
        )
        try:
            _redis_client.ping()
            logger.info("Redis connected %s:%d", config.REDIS_HOST, config.REDIS_PORT)
        except Exception as exc:
            logger.warning("Redis connection failed: %s", exc)
    return _redis_client


def cache_set(key: str, value: Any, ttl: int = 3600) -> bool:
    """Write to the cache with automatic JSON serialization

    Args:
        key: key name
        value: any JSON-serializable object
        ttl: expiry in seconds

    Returns:
        whether the write succeeded
    """
    try:
        return bool(get_redis().setex(key, ttl, json.dumps(value, ensure_ascii=False)))
    except Exception as exc:
        logger.warning("cache_set failed: %s", exc)
        return False


def cache_get(key: str) -> Any:
    """Read from the cache

    Args:
        key: key name

    Returns:
        deserialized object or None
    """
    try:
        data = get_redis().get(key)
        return json.loads(data) if data else None
    except Exception as exc:
        logger.warning("cache_get failed: %s", exc)
        return None


def publish_progress(channel: str, payload: dict) -> None:
    """Publish task progress via pubsub and write it to the cache for polling

    Args:
        channel: channel name, e.g. task:{task_id} or training:{training_id}
        payload: progress dict
    """
    try:
        body = json.dumps(payload, ensure_ascii=False)
        client = get_redis()
        client.publish(channel, body)
        cache_key = f"{channel}:last"
        client.setex(cache_key, 86400, body)
    except Exception as exc:
        logger.warning("publish_progress failed: %s", exc)


def get_progress(channel: str) -> Optional[dict]:
    """Read the most recent progress cache

    Args:
        channel: same channel name as in publish_progress

    Returns:
        progress dict or None
    """
    try:
        cache_key = f"{channel}:last"
        data = get_redis().get(cache_key)
        return json.loads(data) if data else None
    except Exception as exc:
        logger.warning("get_progress failed: %s", exc)
        return None


def append_training_log(training_id: str, message: str,
                        level: str = "info") -> None:
    """Append a training job log (Redis list, polled by the front end for display)

    Args:
        training_id: training job ID
        message: log text
        level: info / warning / error
    """
    from datetime import datetime
    try:
        entry = json.dumps({
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "level": level,
            "message": message,
        }, ensure_ascii=False)
        client = get_redis()
        key = f"training:{training_id}:logs"
        client.rpush(key, entry)
        client.ltrim(key, -500, -1)
        client.expire(key, 86400 * 7)
    except Exception as exc:
        logger.warning("append_training_log failed: %s", exc)


def get_training_logs(training_id: str, tail: int = 200) -> list:
    """Read the most recent logs of a training job

    Args:
        training_id: training job ID
        tail: maximum number of entries to return

    Returns:
        [{ts, level, message}, ...]
    """
    try:
        key = f"training:{training_id}:logs"
        rows = get_redis().lrange(key, max(-int(tail), -500), -1)
        out = []
        for row in rows or []:
            try:
                out.append(json.loads(row))
            except Exception:
                out.append({"ts": "", "level": "info", "message": str(row)})
        return out
    except Exception as exc:
        logger.warning("get_training_logs failed: %s", exc)
    return []


def delete_training_logs(training_id: str) -> None:
    """Delete the Redis logs of a training job"""
    if not training_id:
        return
    try:
        get_redis().delete(f"training:{training_id}:logs")
    except Exception as exc:
        logger.warning("delete_training_logs failed: %s", exc)


def append_job_log(job_key: str, message: str, level: str = "info") -> None:
    """Append a generic job log (Redis list, polled by the front end)

    Args:
        job_key: e.g. lm_task:{task_id}
        message: log text
        level: info / warning / error
    """
    from datetime import datetime
    try:
        entry = json.dumps({
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "level": level,
            "message": message,
        }, ensure_ascii=False)
        client = get_redis()
        key = f"{job_key}:logs"
        client.rpush(key, entry)
        client.ltrim(key, -500, -1)
        client.expire(key, 86400 * 7)
    except Exception as exc:
        logger.warning("append_job_log failed: %s", exc)


def get_job_logs(job_key: str, tail: int = 200) -> list:
    """Read the most recent logs of a generic job"""
    try:
        key = f"{job_key}:logs"
        rows = get_redis().lrange(key, max(-int(tail), -500), -1)
        out = []
        for row in rows or []:
            try:
                out.append(json.loads(row))
            except Exception:
                out.append({"ts": "", "level": "info", "message": str(row)})
        return out
    except Exception as exc:
        logger.warning("get_job_logs failed: %s", exc)
    return []


def clear_job_logs(job_key: str) -> None:
    """Clear the Redis logs of a generic job"""
    if not job_key:
        return
    try:
        get_redis().delete(f"{job_key}:logs")
    except Exception as exc:
        logger.warning("clear_job_logs failed: %s", exc)

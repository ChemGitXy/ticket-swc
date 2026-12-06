from __future__ import annotations

import time
from functools import lru_cache

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import rate_limited, service_unavailable


@lru_cache(maxsize=4)
def _build_redis_client(url: str) -> Redis:
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )


def get_redis() -> Redis:
    settings = get_settings()
    return _build_redis_client(settings.redis_url)


def reset_redis_cache() -> None:
    _build_redis_client.cache_clear()


def enforce_rate_limit(
    bucket: str,
    identifier: str,
    limit: int,
    window_seconds: int,
    message: str = "请求过于频繁，请稍后再试",
) -> None:
    """基于固定时间窗口计数器的 Redis 限流；若 Redis 故障则按安全策略失败关闭（返回 503）。"""
    client = get_redis()
    slot = int(time.time() // window_seconds)
    key = f"rl:{bucket}:{identifier}:{slot}"
    try:
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds + 2)
        count, _ = pipe.execute()
    except RedisError as exc:
        raise service_unavailable("安全限流服务暂时不可用，请稍后重试") from exc

    if int(count) > limit:
        raise rate_limited(message)

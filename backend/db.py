"""DB 연결 헬퍼."""
from contextlib import contextmanager
from functools import lru_cache

import psycopg
from psycopg.rows import dict_row

from . import config


@contextmanager
def pg_conn():
    """요청 단위 트랜잭션. 예외가 나면 롤백, 정상 종료 시 커밋."""
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row, connect_timeout=5) as conn:
        yield conn


@lru_cache(maxsize=1)
def _mongo_client():
    if config.MONGO_URI.startswith("mongomock://"):
        import mongomock

        return mongomock.MongoClient()
    from pymongo import MongoClient

    return MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000)


def mongo_db():
    return _mongo_client()[config.MONGO_DB]

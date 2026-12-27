"""外存记忆存储层：MySQL 存全量历史（长期），Redis 缓存最近 N 条（短期热缓存）。
职责单一：只管消息的存取，不管 Agent 逻辑。
凭据全部走环境变量，不写死、不打印。
"""
import json
import os

import pymysql
import redis
from langchain_core.messages import messages_from_dict, messages_to_dict

MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
MYSQL_USER = os.environ.get("MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
MYSQL_DB = os.environ.get("MYSQL_DB", "agent_memory")
REDIS_HOST = os.environ.get("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))

SESSION = "demo"          # 会话 ID，不同会话各存一份
CACHE_SIZE = 4            # Redis 只缓存最近 4 条消息
TABLE = "chat_memory"


def _conn():
    return pymysql.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        charset="utf8mb4",
        database=MYSQL_DB,
        connect_timeout=5,
    )


def init_db():
    """建库建表，幂等（重复跑不报错）。只做一次。"""
    conn = pymysql.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        charset="utf8mb4",
        connect_timeout=5,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {MYSQL_DB} DEFAULT CHARACTER SET utf8mb4")
            # 建完库要显式切过去，否则 CREATE TABLE 不知道往哪个库放（1046 No database selected）
            conn.select_db(MYSQL_DB)
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS {TABLE} (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    session VARCHAR(64) NOT NULL,
                    seq INT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY uniq_session_seq (session, seq)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
        conn.commit()
    finally:
        conn.close()
    print(f"[MySQL] 库 {MYSQL_DB} / 表 {TABLE} 就绪")


def _redis():
    return redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        socket_connect_timeout=5,
        decode_responses=True,
        protocol=2,  # 本机 Redis 不支持 RESP3，显式指定避免每次调用刷警告
    )


def _cache_key():
    return f"chat:{SESSION}:recent"


def save_all(history):
    """把整段历史写入 MySQL（全量覆盖），并刷新 Redis 缓存。"""
    data = messages_to_dict(history)
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {TABLE} WHERE session=%s", (SESSION,))
            for seq, item in enumerate(data):
                cur.execute(
                    f"INSERT INTO {TABLE} (session, seq, payload) VALUES (%s, %s, %s)",
                    (SESSION, seq, json.dumps(item, ensure_ascii=False)),
                )
        conn.commit()
    finally:
        conn.close()

    r = _redis()
    key = _cache_key()
    r.delete(key)
    for item in data[-CACHE_SIZE:]:
        r.rpush(key, json.dumps(item, ensure_ascii=False))
    print(f"[存储] 全量写 MySQL {len(data)} 条；Redis 缓存最近 {min(len(data), CACHE_SIZE)} 条")


def load_recent():
    """从 Redis 读最近 N 条。缓存空就返回空列表。"""
    r = _redis()
    items = r.lrange(_cache_key(), 0, -1)
    if not items:
        return []
    return messages_from_dict([json.loads(x) for x in items])


def load_all_from_mysql():
    """从 MySQL 读全量历史（缓存未命中时的兜底/长期记忆）。"""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT payload FROM {TABLE} WHERE session=%s ORDER BY seq", (SESSION,)
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    if not rows:
        return []
    return messages_from_dict([json.loads(row[0]) for row in rows])


def warm_cache_from_mysql():
    """从 MySQL 全量历史回填 Redis 缓存（启动时调用一次）。"""
    all_msgs = load_all_from_mysql()
    if not all_msgs:
        return []
    data = messages_to_dict(all_msgs)
    r = _redis()
    key = _cache_key()
    r.delete(key)
    for item in data[-CACHE_SIZE:]:
        r.rpush(key, json.dumps(item, ensure_ascii=False))
    print(f"[Redis] 从 MySQL 回填缓存 {min(len(data), CACHE_SIZE)} 条")
    return all_msgs

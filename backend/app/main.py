from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import time
from typing import Dict, List, Optional
import uuid

import boto3
from boto3.dynamodb.conditions import Key
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
import redis
from redis.cluster import RedisCluster

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]
REDIS_CLUSTER = os.environ.get("REDIS_CLUSTER", "false").lower() == "true"
INIT_DB_ON_STARTUP = os.environ.get("INIT_DB_ON_STARTUP", "true").lower() == "true"
CHAT_TABLE_NAME = os.environ.get("CHAT_TABLE_NAME", "").strip()
COGNITO_REGION = os.environ.get("COGNITO_REGION", "").strip()
JWT_DEV_TOKEN = os.environ.get("JWT_DEV_TOKEN", "local-dev-token")
GEO_KEY = "parties:geo"

rdb = (
    RedisCluster.from_url(REDIS_URL, decode_responses=True)
    if REDIS_CLUSTER
    else redis.Redis.from_url(REDIS_URL, decode_responses=True)
)

chat_table = (
    boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "ap-northeast-2")).Table(CHAT_TABLE_NAME)
    if CHAT_TABLE_NAME
    else None
)

cognito_client = (
    boto3.client("cognito-idp", region_name=COGNITO_REGION, config=Config(signature_version=UNSIGNED))
    if COGNITO_REGION
    else None
)

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS parties (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(120) NOT NULL,
    party_type VARCHAR(20) NOT NULL CHECK (party_type IN ('DELIVERY', 'CARPOOL')),
    host_name VARCHAR(60) NOT NULL,
    min_order_amount INTEGER NOT NULL DEFAULT 0,
    max_members INTEGER NOT NULL DEFAULT 4,
    pickup_label VARCHAR(120) NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    location GEOGRAPHY(POINT, 4326) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'MATCHED', 'CLOSED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_parties_location ON parties USING GIST (location);

CREATE TABLE IF NOT EXISTS settlements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    party_id UUID NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
    member_name VARCHAR(60) NOT NULL,
    amount INTEGER NOT NULL,
    is_paid BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    party_id UUID NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
    sender_name VARCHAR(60) NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

SEED_SQL = """
INSERT INTO parties (title, party_type, host_name, min_order_amount, max_members, pickup_label, lat, lon, location)
VALUES
    ('기숙사 치킨 공동배달', 'DELIVERY', 'minsu', 20000, 3, '기숙사 정문', 37.29967, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.29967), 4326)::geography),
    ('야식 족발 반반', 'DELIVERY', 'jiyeon', 32000, 4, '원룸 단지 입구', 37.30467, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.30467), 4326)::geography),
    ('아침 등교 카풀', 'CARPOOL', 'hyunwoo', 0, 3, '역전 버스정류장', 37.31067, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.31067), 4326)::geography),
    ('외곽 카페 배달(2km 초과)', 'DELIVERY', 'sora', 18000, 2, '외곽 거점', 37.32167, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.32167), 4326)::geography);
"""


def get_conn():
    return psycopg.connect(DATABASE_URL, connect_timeout=5, row_factory=dict_row)


def init_db_and_sync():
    last_err = None
    for _ in range(6):
        try:
            with get_conn() as conn:
                if INIT_DB_ON_STARTUP:
                    conn.execute(SCHEMA_SQL)
                    cnt = conn.execute("SELECT COUNT(*) AS cnt FROM parties").fetchone()["cnt"]
                    if cnt == 0:
                        conn.execute(SEED_SQL)
                rows = conn.execute("SELECT id, lat, lon FROM parties WHERE status = 'OPEN'").fetchall()
            for row in rows:
                rdb.geoadd(GEO_KEY, (row["lon"], row["lat"], str(row["id"])))
            return
        except Exception as err:
            last_err = err
            time.sleep(2)
    raise last_err


class ConnectionManager:
    def __init__(self):
        self.rooms: Dict[str, List[WebSocket]] = {}

    async def connect(self, room_id: str, websocket: WebSocket):
        await websocket.accept()
        self.rooms.setdefault(room_id, []).append(websocket)

    def disconnect(self, room_id: str, websocket: WebSocket):
        sockets = self.rooms.get(room_id, [])
        if websocket in sockets:
            sockets.remove(websocket)

    async def broadcast(self, room_id: str, payload: dict):
        for ws in list(self.rooms.get(room_id, [])):
            await ws.send_json(payload)


manager = ConnectionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_and_sync()
    yield


app = FastAPI(title="RouteMate API", lifespan=lifespan)


class PartyCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    party_type: str = Field(..., pattern="^(DELIVERY|CARPOOL)$")
    host_name: str = Field(..., min_length=1, max_length=60)
    min_order_amount: int = Field(default=0, ge=0)
    max_members: int = Field(default=4, ge=2, le=10)
    pickup_label: str = Field(..., min_length=1, max_length=120)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


class SettlementCreate(BaseModel):
    member_name: str = Field(..., min_length=1, max_length=60)
    amount: int = Field(..., ge=0)


class SettlementUpdate(BaseModel):
    is_paid: bool


def verify_token(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if cognito_client is not None:
        try:
            resp = cognito_client.get_user(AccessToken=token)
            return {"user": resp["Username"], "provider": "cognito"}
        except ClientError:
            raise HTTPException(status_code=401, detail="Invalid Cognito access token")
    if token != JWT_DEV_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid token")
    return {"user": "local-user", "provider": "dev"}


@app.get("/health")
def health():
    with get_conn() as conn:
        conn.execute("SELECT 1").fetchone()
    rdb.ping()
    return {"status": "ok", "chat_store": "dynamodb" if chat_table else "postgres"}


@app.get("/api/me")
def me(claims: dict = Depends(verify_token)):
    return claims


@app.post("/api/parties", status_code=201)
def create_party(body: PartyCreate):
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO parties (
                title, party_type, host_name, min_order_amount,
                max_members, pickup_label, lat, lon, location
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s,
                ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
            )
            RETURNING id, title, party_type, host_name, min_order_amount,
                      max_members, pickup_label, lat, lon, status, created_at
            """,
            (
                body.title, body.party_type, body.host_name, body.min_order_amount,
                body.max_members, body.pickup_label, body.lat, body.lon,
                body.lon, body.lat,
            ),
        ).fetchone()
    rdb.geoadd(GEO_KEY, (body.lon, body.lat, str(row["id"])))
    return row


@app.get("/api/parties/search")
def search_parties(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_m: int = Query(default=1000, ge=500, le=2000),
    engine: str = Query(default="valkey", pattern="^(postgis|valkey)$"),
):
    if engine == "postgis":
        t0 = time.perf_counter()
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, title, party_type, host_name, min_order_amount,
                       max_members, pickup_label, lat, lon, status,
                       ST_Distance(
                           location,
                           ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                       ) AS distance_m
                FROM parties
                WHERE status = 'OPEN'
                  AND ST_DWithin(
                      location,
                      ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                      %s
                  )
                ORDER BY distance_m ASC
                """,
                (lon, lat, lon, lat, radius_m),
            ).fetchall()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        for r in rows:
            r["distance_m"] = round(float(r["distance_m"]), 1)
        return {"engine": "postgis", "radius_m": radius_m, "query_elapsed_ms": elapsed_ms, "count": len(rows), "items": rows}

    t0 = time.perf_counter()
    hits = rdb.geosearch(GEO_KEY, longitude=lon, latitude=lat, radius=radius_m, unit="m", withdist=True, sort="ASC")
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
    if not hits:
        return {"engine": "valkey", "radius_m": radius_m, "query_elapsed_ms": elapsed_ms, "count": 0, "items": []}

    ids = [str(item[0]) for item in hits]
    dist_map = {str(item[0]): round(float(item[1]), 1) for item in hits}
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, party_type, host_name, min_order_amount,
                   max_members, pickup_label, lat, lon, status
            FROM parties
            WHERE id = ANY(%s::uuid[]) AND status = 'OPEN'
            """,
            (ids,),
        ).fetchall()
    row_map = {str(r["id"]): r for r in rows}
    ordered = []
    for pid in ids:
        if pid in row_map:
            item = row_map[pid]
            item["distance_m"] = dist_map[pid]
            ordered.append(item)
    return {"engine": "valkey", "radius_m": radius_m, "query_elapsed_ms": elapsed_ms, "count": len(ordered), "items": ordered}


@app.post("/api/parties/{party_id}/settlements", status_code=201)
def add_settlement(party_id: uuid.UUID, body: SettlementCreate):
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO settlements (party_id, member_name, amount)
            VALUES (%s, %s, %s)
            RETURNING id, party_id, member_name, amount, is_paid, updated_at
            """,
            (party_id, body.member_name, body.amount),
        ).fetchone()
    return row


@app.get("/api/parties/{party_id}/settlements")
def list_settlements(party_id: uuid.UUID):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, party_id, member_name, amount, is_paid, updated_at
            FROM settlements
            WHERE party_id = %s
            ORDER BY updated_at ASC
            """,
            (party_id,),
        ).fetchall()
    return rows


@app.patch("/api/settlements/{settlement_id}")
def update_settlement(settlement_id: uuid.UUID, body: SettlementUpdate):
    with get_conn() as conn:
        row = conn.execute(
            """
            UPDATE settlements
            SET is_paid = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING id, party_id, member_name, amount, is_paid, updated_at
            """,
            (body.is_paid, settlement_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Settlement not found")
    return row


@app.get("/api/parties/{party_id}/messages")
def list_messages(party_id: uuid.UUID):
    if chat_table is not None:
        resp = chat_table.query(
            KeyConditionExpression=Key("partyId").eq(str(party_id)),
            ScanIndexForward=True,
        )
        return [
            {
                "id": it["id"],
                "party_id": it["partyId"],
                "sender_name": it["sender_name"],
                "content": it["content"],
                "created_at": it["created_at"],
            }
            for it in resp.get("Items", [])
        ]
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, party_id, sender_name, content, created_at
            FROM chat_messages
            WHERE party_id = %s
            ORDER BY created_at ASC
            """,
            (party_id,),
        ).fetchall()
    return rows


@app.websocket("/ws/{party_id}")
async def party_chat(websocket: WebSocket, party_id: uuid.UUID):
    room_id = str(party_id)
    await manager.connect(room_id, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            sender = str(data.get("sender_name", "anon"))[:60]
            content = str(data.get("content", "")).strip()
            if not content:
                continue
            if chat_table is not None:
                msg_id = str(uuid.uuid4())
                now_iso = datetime.now(timezone.utc).isoformat()
                item = {
                    "partyId": room_id,
                    "createdAt": f"{now_iso}#{msg_id[:8]}",
                    "id": msg_id,
                    "sender_name": sender,
                    "content": content,
                    "created_at": now_iso,
                    "ttl": int(time.time()) + 86400,
                }
                chat_table.put_item(Item=item)
                payload = {
                    "id": msg_id,
                    "party_id": room_id,
                    "sender_name": sender,
                    "content": content,
                    "created_at": now_iso,
                }
            else:
                with get_conn() as conn:
                    saved = conn.execute(
                        """
                        INSERT INTO chat_messages (party_id, sender_name, content)
                        VALUES (%s, %s, %s)
                        RETURNING id, sender_name, content, created_at
                        """,
                        (party_id, sender, content),
                    ).fetchone()
                payload = {
                    "id": str(saved["id"]),
                    "party_id": room_id,
                    "sender_name": saved["sender_name"],
                    "content": saved["content"],
                    "created_at": saved["created_at"].isoformat(),
                }
            await manager.broadcast(room_id, payload)
    except WebSocketDisconnect:
        manager.disconnect(room_id, websocket)

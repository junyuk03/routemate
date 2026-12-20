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

INSERT INTO parties (title, party_type, host_name, min_order_amount, max_members, pickup_label, lat, lon, location)
VALUES
    ('기숙사 치킨 공동배달', 'DELIVERY', 'minsu', 20000, 3, '기숙사 정문', 37.29967, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.29967), 4326)::geography),
    ('야식 족발 반반', 'DELIVERY', 'jiyeon', 32000, 4, '원룸 단지 입구', 37.30467, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.30467), 4326)::geography),
    ('아침 등교 카풀', 'CARPOOL', 'hyunwoo', 0, 3, '역전 버스정류장', 37.31067, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.31067), 4326)::geography),
    ('외곽 카페 배달(2km 초과)', 'DELIVERY', 'sora', 18000, 2, '외곽 거점', 37.32167, 126.83559, ST_SetSRID(ST_MakePoint(126.83559, 37.32167), 4326)::geography);

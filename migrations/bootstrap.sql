-- Run this once in DBeaver against the orderstream database if Alembic is not
-- available yet. The alembic_version row marks the equivalent initial
-- migration as applied so Alembic can manage future revisions normally.
BEGIN;

CREATE TABLE IF NOT EXISTS order_state (
    tenant_id VARCHAR(100) NOT NULL,
    order_id VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL,
    event_ts BIGINT NOT NULL,
    version BIGINT NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_order_state_status
        CHECK (status IN ('PLACED', 'SHIPPED', 'DELIVERED', 'CANCELLED')),
    CONSTRAINT order_state_pkey PRIMARY KEY (tenant_id, order_id)
);

CREATE INDEX IF NOT EXISTS ix_order_state_tenant_active
    ON order_state (tenant_id, status, order_id);

CREATE TABLE IF NOT EXISTS order_events (
    id SERIAL PRIMARY KEY,
    tenant_id VARCHAR(100) NOT NULL,
    order_id VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL,
    event_ts BIGINT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_order_event_identity
        UNIQUE (tenant_id, order_id, event_ts, status)
);

CREATE INDEX IF NOT EXISTS ix_order_events_tenant_order_ts
    ON order_events (tenant_id, order_id, event_ts, id);

CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

INSERT INTO alembic_version (version_num)
VALUES ('0001_initial')
ON CONFLICT (version_num) DO NOTHING;

COMMIT;

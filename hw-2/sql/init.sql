CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS ods;
CREATE SCHEMA IF NOT EXISTS dds;
CREATE SCHEMA IF NOT EXISTS control;

CREATE TABLE raw.population_batches (
    batch_id TEXT PRIMARY KEY,
    observed_at TIMESTAMPTZ NOT NULL UNIQUE,
    file_sha256 CHAR(64) NOT NULL,
    source_url TEXT NOT NULL,
    source_updated_at DATE NOT NULL,
    scope JSONB NOT NULL,
    record_count INTEGER NOT NULL CHECK (record_count > 0),
    status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received', 'applied')),
    received_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    applied_at TIMESTAMPTZ
);

CREATE TABLE raw.population_records (
    batch_id TEXT NOT NULL REFERENCES raw.population_batches,
    row_no INTEGER NOT NULL,
    payload JSONB NOT NULL,
    PRIMARY KEY (batch_id, row_no)
);

CREATE TABLE ods.population (
    country_code CHAR(3) NOT NULL CHECK (country_code ~ '^[A-Z]{3}$'),
    country_name TEXT NOT NULL CHECK (length(trim(country_name)) > 0),
    year SMALLINT NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    population BIGINT NOT NULL CHECK (population >= 0),
    indicator_code TEXT NOT NULL CHECK (indicator_code = 'SP.POP.TOTL'),
    row_hash CHAR(32) NOT NULL,
    batch_id TEXT NOT NULL REFERENCES raw.population_batches,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (country_code, year)
);

CREATE TABLE dds.population_history (
    country_code CHAR(3) NOT NULL,
    country_name TEXT NOT NULL,
    year SMALLINT NOT NULL,
    population BIGINT NOT NULL CHECK (population >= 0),
    indicator_code TEXT NOT NULL,
    row_hash CHAR(32) NOT NULL,
    batch_id TEXT NOT NULL REFERENCES raw.population_batches,
    valid_from TIMESTAMPTZ NOT NULL,
    valid_to TIMESTAMPTZ,
    is_current BOOLEAN GENERATED ALWAYS AS (valid_to IS NULL) STORED,
    PRIMARY KEY (country_code, year, valid_from),
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    EXCLUDE USING gist (
        country_code WITH =,
        year WITH =,
        tstzrange(valid_from, valid_to, '[)') WITH &&
    )
);

CREATE UNIQUE INDEX one_current_population
ON dds.population_history (country_code, year) WHERE is_current;

CREATE TABLE control.pipeline_state (
    pipeline_id TEXT PRIMARY KEY,
    last_batch_id TEXT REFERENCES raw.population_batches,
    last_observed_at TIMESTAMPTZ,
    scope JSONB
);
INSERT INTO control.pipeline_state (pipeline_id) VALUES ('population');

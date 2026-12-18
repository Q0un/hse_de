CREATE SCHEMA IF NOT EXISTS prepared;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE TABLE IF NOT EXISTS prepared.country (
    country_code text PRIMARY KEY,
    country_name text NOT NULL,
    region_code text NOT NULL,
    region_name text NOT NULL
);
CREATE TABLE IF NOT EXISTS prepared.population (
    country_code text REFERENCES prepared.country,
    year integer CHECK (year BETWEEN 1960 AND 2024),
    population bigint NOT NULL CHECK (population >= 0),
    indicator text NOT NULL CHECK (indicator = 'SP.POP.TOTL'),
    PRIMARY KEY (country_code, year)
);
CREATE TABLE IF NOT EXISTS mart.population_by_region (
    region_code text,
    year integer,
    region_name text NOT NULL,
    population_total bigint NOT NULL,
    country_count integer NOT NULL,
    previous_year_population bigint,
    growth_people bigint,
    growth_pct numeric(12,6),
    PRIMARY KEY (region_code, year)
);
CREATE TABLE IF NOT EXISTS mart.source_state (LIKE prepared.population INCLUDING ALL);

CREATE TEMP TABLE population_delta ON COMMIT DROP AS
SELECT s.*, o.country_code IS NULL AS is_new
FROM stg.population_typed s
LEFT JOIN ods.population o USING (country_code, year)
WHERE o.country_code IS NULL OR o.row_hash IS DISTINCT FROM s.row_hash;

CREATE TEMP TABLE population_removed ON COMMIT DROP AS
SELECT o.country_code, o.year FROM ods.population o
WHERE NOT EXISTS (
    SELECT 1 FROM stg.population_typed s
    WHERE s.country_code = o.country_code AND s.year = o.year
);

UPDATE dds.population_history h
SET valid_to = %(observed_at)s
WHERE h.is_current AND EXISTS (
    SELECT 1 FROM (
        SELECT country_code, year FROM population_delta
        UNION SELECT country_code, year FROM population_removed
    ) changed
    WHERE changed.country_code = h.country_code AND changed.year = h.year
);

INSERT INTO dds.population_history
    (country_code, country_name, year, population, indicator_code, row_hash, batch_id, valid_from)
SELECT country_code, country_name, year, population, indicator_code, row_hash,
    %(batch_id)s, %(observed_at)s
FROM population_delta;

DELETE FROM ods.population o USING population_removed r
WHERE o.country_code = r.country_code AND o.year = r.year;

INSERT INTO ods.population AS target
    (country_code, country_name, year, population, indicator_code, row_hash, batch_id)
SELECT country_code, country_name, year, population, indicator_code, row_hash, %(batch_id)s
FROM population_delta
ON CONFLICT (country_code, year) DO UPDATE SET
    country_name = EXCLUDED.country_name,
    population = EXCLUDED.population,
    indicator_code = EXCLUDED.indicator_code,
    row_hash = EXCLUDED.row_hash,
    batch_id = EXCLUDED.batch_id,
    loaded_at = CURRENT_TIMESTAMP;

SELECT
    (SELECT count(*) FROM population_delta WHERE is_new) AS inserted,
    (SELECT count(*) FROM population_delta WHERE NOT is_new) AS updated,
    (SELECT count(*) FROM population_removed) AS deleted;

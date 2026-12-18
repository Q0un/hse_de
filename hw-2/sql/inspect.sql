SELECT batch_id, observed_at, record_count, status, file_sha256
FROM raw.population_batches ORDER BY observed_at;
SELECT batch_id, row_no, payload FROM raw.population_records ORDER BY batch_id, row_no;
SELECT * FROM stg.population_typed ORDER BY country_code, year;
SELECT * FROM ods.population ORDER BY country_code, year;
SELECT country_code, year, population, valid_from, valid_to, is_current, batch_id
FROM dds.population_history ORDER BY country_code, year, valid_from;
SELECT * FROM control.pipeline_state;

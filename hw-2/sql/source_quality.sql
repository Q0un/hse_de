SELECT
    CASE WHEN count(*) = 0 THEN 1 ELSE 0 END AS empty_input,
    (SELECT count(*) FROM (
        SELECT country_code, year FROM stg.population_typed
        GROUP BY country_code, year HAVING count(*) > 1
    ) duplicate_keys) AS duplicate_keys,
    count(*) FILTER (WHERE country_code IS NULL OR country_name IS NULL
        OR country_name = '' OR year IS NULL OR population IS NULL
        OR indicator_code IS NULL) AS missing_required,
    count(*) FILTER (WHERE population < 0) AS negative_population,
    count(*) FILTER (WHERE indicator_code <> 'SP.POP.TOTL') AS wrong_indicator,
    count(*) FILTER (WHERE country_code NOT IN (
        SELECT jsonb_array_elements_text(scope -> 'countries')
        FROM raw.population_batches WHERE batch_id = %(batch_id)s
    )) AS wrong_country,
    count(*) FILTER (WHERE year NOT BETWEEN
        (SELECT (scope ->> 'start_year')::integer FROM raw.population_batches WHERE batch_id = %(batch_id)s)
        AND (SELECT (scope ->> 'end_year')::integer FROM raw.population_batches WHERE batch_id = %(batch_id)s)
    ) AS wrong_year
FROM stg.population_typed;

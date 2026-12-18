SELECT
    (SELECT count(*) FROM (
        SELECT country_code, year FROM ods.population
        GROUP BY country_code, year HAVING count(*) > 1
    ) duplicates) AS duplicate_keys,
    (SELECT count(*) FROM ods.population
        WHERE country_name IS NULL OR country_name = '' OR population IS NULL
        OR population < 0 OR indicator_code <> 'SP.POP.TOTL') AS invalid_population,
    (SELECT count(*) FROM (
        SELECT country_code, year FROM dds.population_history WHERE is_current
        GROUP BY country_code, year HAVING count(*) > 1
    ) duplicates) AS multiple_current,
    (SELECT count(*) FROM dds.population_history a
        JOIN dds.population_history b ON a.country_code = b.country_code
            AND a.year = b.year AND a.valid_from < b.valid_from
        WHERE tstzrange(a.valid_from, a.valid_to, '[)')
            && tstzrange(b.valid_from, b.valid_to, '[)')) AS overlapping_intervals,
    (SELECT count(*) FROM ods.population o
        FULL JOIN (SELECT * FROM dds.population_history WHERE is_current) h
            USING (country_code, year)
        WHERE o.country_code IS NULL OR h.country_code IS NULL
            OR (o.country_name, o.population, o.indicator_code, o.row_hash)
                IS DISTINCT FROM (h.country_name, h.population, h.indicator_code, h.row_hash)
    ) AS current_history_mismatch;

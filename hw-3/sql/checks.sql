SELECT 'key_and_required_fields' AS check_name, count(*) AS failures
FROM (
    SELECT region_code, year
    FROM mart.population_by_region
    GROUP BY region_code, year
    HAVING count(*) <> 1 OR region_code IS NULL OR year IS NULL
       OR count(region_name) <> count(*) OR count(population_total) <> count(*)
       OR count(country_count) <> count(*)
) invalid
UNION ALL
SELECT 'metrics_against_details', count(*)
FROM (
    WITH detail AS (
        SELECT c.region_code, p.year, sum(p.population)::bigint AS total,
               count(*)::integer AS countries, max(c.region_name) AS region_name
        FROM prepared.population p JOIN prepared.country c USING (country_code)
        WHERE p.indicator = 'SP.POP.TOTL' AND p.population >= 0
        GROUP BY c.region_code, p.year
        HAVING count(*) = (SELECT count(*) FROM prepared.country c2
                          WHERE c2.region_code = c.region_code)
    ), independent AS (
        SELECT d.region_code, d.year, d.region_name, d.total, d.countries,
               p.total AS previous_total, d.total - p.total AS growth_people,
               round(100.0 * (d.total - p.total) / nullif(p.total, 0), 6) AS growth_pct
        FROM detail d LEFT JOIN detail p
          ON p.region_code = d.region_code AND p.year = d.year - 1
    )
    SELECT i.region_code
    FROM independent i FULL JOIN mart.population_by_region m USING (region_code, year)
    WHERE (i.region_name, i.total, i.countries, i.previous_total, i.growth_people, i.growth_pct)
          IS DISTINCT FROM
          (m.region_name, m.population_total, m.country_count,
           m.previous_year_population, m.growth_people, m.growth_pct)
) mismatch;

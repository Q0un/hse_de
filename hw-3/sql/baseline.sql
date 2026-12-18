WITH expected AS (
    SELECT region_code, count(*) AS countries
    FROM prepared.country
    GROUP BY region_code
), grouped AS MATERIALIZED (
    SELECT c.region_code, p.year, max(c.region_name) AS region_name,
           sum(p.population)::bigint AS population_total,
           count(*)::integer AS country_count
    FROM prepared.population p
    JOIN prepared.country c USING (country_code)
    JOIN expected e USING (region_code)
    JOIN scope_groups s ON s.region_code = c.region_code AND s.year = p.year
    WHERE p.indicator = 'SP.POP.TOTL' AND p.population >= 0
    GROUP BY c.region_code, p.year, e.countries
    HAVING count(*) = e.countries
), previous AS MATERIALIZED (
    SELECT g.*, (SELECT p.population_total FROM grouped p
                 WHERE p.region_code = g.region_code AND p.year = g.year - 1)
                 AS previous_year_population
    FROM grouped g
)
SELECT region_code, year, region_name, population_total, country_count,
       previous_year_population,
       population_total - previous_year_population AS growth_people,
       round(100.0 * (population_total - previous_year_population)
             / nullif(previous_year_population, 0), 6) AS growth_pct
FROM previous

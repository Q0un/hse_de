{{ config(materialized='table') }}

WITH typed AS (
    SELECT
        batch_id,
        row_no,
        country_code,
        country_name,
        year_text::smallint AS year,
        population_text::bigint AS population,
        indicator_code
    FROM {{ ref('population_flat') }}
    WHERE batch_id = '{{ var("batch_id") }}'
)
SELECT
    typed.*,
    md5(jsonb_build_array(country_name, population, indicator_code)::text) AS row_hash
FROM typed

{{ config(materialized='view') }}

SELECT
    batch_id,
    row_no,
    upper(trim(payload ->> 'countryiso3code')) AS country_code,
    trim(payload #>> '{country,value}') AS country_name,
    payload ->> 'date' AS year_text,
    payload ->> 'value' AS population_text,
    payload #>> '{indicator,id}' AS indicator_code
FROM {{ source('raw', 'population_records') }}

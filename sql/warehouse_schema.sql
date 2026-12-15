-- EuroGrid Intelligence
-- Gold analytical warehouse schema


-- ==========================================
-- 1. COUNTRY DIMENSION
-- ==========================================

CREATE TABLE dim_country (

    iso3_code VARCHAR PRIMARY KEY,

    country_name VARCHAR NOT NULL,

    wb_region VARCHAR,

    income_group VARCHAR,

    capital_city VARCHAR,

    capital_latitude DOUBLE,

    capital_longitude DOUBLE

);


-- ==========================================
-- 2. YEAR DIMENSION
-- ==========================================

CREATE TABLE dim_year (

    year INTEGER PRIMARY KEY,

    decade INTEGER NOT NULL,

    CHECK (year BETWEEN 1985 AND 2025)

);


-- ==========================================
-- 3. ENERGY SOURCE DIMENSION
-- ==========================================

CREATE TABLE dim_energy_source (

    energy_source VARCHAR PRIMARY KEY,

    energy_category VARCHAR NOT NULL,

    is_aggregated_source BOOLEAN NOT NULL

);


-- ==========================================
-- 4. ELECTRICITY GENERATION FACT
-- ==========================================

CREATE TABLE fact_generation (

    iso3_code VARCHAR NOT NULL,

    year INTEGER NOT NULL,

    energy_source VARCHAR NOT NULL,

    generation_twh DOUBLE NOT NULL,

    emissions_mtco2e DOUBLE,

    emissions_intensity DOUBLE,

    source_share_pct DOUBLE,

    PRIMARY KEY (
        iso3_code,
        year,
        energy_source
    ),

    FOREIGN KEY (iso3_code)
        REFERENCES dim_country(iso3_code),

    FOREIGN KEY (year)
        REFERENCES dim_year(year),

    FOREIGN KEY (energy_source)
        REFERENCES dim_energy_source(energy_source),

    CHECK (
        generation_twh >= 0
        AND ISFINITE(generation_twh)
    )

);


-- ==========================================
-- 5. POPULATION FACT
-- ==========================================

CREATE TABLE fact_population (

    iso3_code VARCHAR NOT NULL,

    year INTEGER NOT NULL,

    population BIGINT NOT NULL,

    PRIMARY KEY (
        iso3_code,
        year
    ),

    FOREIGN KEY (iso3_code)
        REFERENCES dim_country(iso3_code),

    FOREIGN KEY (year)
        REFERENCES dim_year(year),

    CHECK (population > 0)

);


-- ==========================================
-- 6. COUNTRY-YEAR KPI TABLE
-- ==========================================

CREATE TABLE agg_country_year_kpis (

    iso3_code VARCHAR NOT NULL,

    year INTEGER NOT NULL,

    total_generation_twh DOUBLE,

    renewable_generation_twh DOUBLE,

    fossil_generation_twh DOUBLE,

    nuclear_generation_twh DOUBLE,

    total_emissions_mtco2e DOUBLE,

    population BIGINT NOT NULL,

    renewable_share_pct DOUBLE,

    fossil_share_pct DOUBLE,

    generation_per_capita_kwh DOUBLE,

    emissions_intensity DOUBLE,

    PRIMARY KEY (
        iso3_code,
        year
    ),

    FOREIGN KEY (iso3_code)
        REFERENCES dim_country(iso3_code),

    FOREIGN KEY (year)
        REFERENCES dim_year(year),

    CHECK (population > 0),

    CHECK (
        total_generation_twh IS NULL
        OR total_generation_twh >= 0
    )

);

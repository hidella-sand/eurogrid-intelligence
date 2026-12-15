import math
import shutil
from pathlib import Path

import duckdb
import pytest


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/gold/eurogrid.duckdb"

EXPECTED_COUNTS = {
    "dim_country": 37,
    "dim_year": 41,
    "dim_energy_source": 20,
    "fact_generation": 24386,
    "fact_population": 1299,
    "agg_country_year_kpis": 1299,
}


# 2. Read-only database fixture
@pytest.fixture(scope="module")
def con():

    assert DATABASE.is_file(), "Warehouse does not exist"

    connection = duckdb.connect(
        str(DATABASE),
        read_only=True,
    )

    yield connection

    connection.close()


# 3. Test the physical table inventory
def test_table_inventory(con):

    tables = {
        row[0]
        for row in con.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'main'
              AND table_type = 'BASE TABLE'
        """).fetchall()
    }

    assert tables == set(EXPECTED_COUNTS)


# 4. Test individual table record counts
@pytest.mark.parametrize(
    "table, expected_count",
    EXPECTED_COUNTS.items(),
)
def test_table_counts(con, table, expected_count):

    actual_count = con.execute(
        f"SELECT COUNT(*) FROM {table}"
    ).fetchall()[0][0]

    assert actual_count == expected_count


# 5. Test the physical constraint inventory
def test_constraint_inventory(con):

    constraints = dict(
        con.execute("""
            SELECT
                constraint_type,
                COUNT(*)
            FROM duckdb_constraints()
            WHERE schema_name = 'main'
            GROUP BY constraint_type
        """).fetchall()
    )

    assert constraints["PRIMARY KEY"] == 6

    assert constraints["FOREIGN KEY"] == 7


# 6. Verify country-year integration coverage
def test_country_year_coverage(con):

    generation_keys = set(
        con.execute("""
            SELECT DISTINCT iso3_code, year
            FROM fact_generation
        """).fetchall()
    )

    population_keys = set(
        con.execute("""
            SELECT iso3_code, year
            FROM fact_population
        """).fetchall()
    )

    kpi_keys = set(
        con.execute("""
            SELECT iso3_code, year
            FROM agg_country_year_kpis
        """).fetchall()
    )

    assert len(generation_keys) == 1299

    assert generation_keys == population_keys

    assert generation_keys == kpi_keys


# 7. Ensure excluded categories are absent
def test_generation_scope(con):

    invalid_records = con.execute("""
        SELECT COUNT(*)
        FROM fact_generation
        WHERE energy_source IN (
            'Demand',
            'Net imports'
        )
    """).fetchall()[0][0]

    assert invalid_records == 0


# 8. Numerical comparison utilities
def safe_divide(numerator, denominator):

    if numerator is None or denominator in (None, 0):

        return None

    return numerator / denominator


def compare_values(actual, expected, context):

    if expected is None:

        assert actual is None, context

    else:

        assert actual is not None, context

        assert math.isclose(
            actual,
            expected,
            rel_tol=1e-9,
            abs_tol=1e-8,
        ), (
            f"{context}: "
            f"expected {expected}, received {actual}"
        )


# 9. Independently validate all KPI calculations
def test_all_country_year_kpis(con):

    # Retrieve the original fact measurements.
    generation_rows = con.execute("""
        SELECT
            iso3_code,
            year,
            energy_source,
            generation_twh,
            emissions_mtco2e
        FROM fact_generation
    """).fetchall()

    generation = {
        (code, year, source): (twh, emissions)
        for code, year, source, twh, emissions
        in generation_rows
    }

    population = {
        (code, year): value
        for code, year, value
        in con.execute("""
            SELECT iso3_code, year, population
            FROM fact_population
        """).fetchall()
    }

    kpi_rows = con.execute("""
        SELECT
            iso3_code,
            year,
            total_generation_twh,
            renewable_generation_twh,
            fossil_generation_twh,
            nuclear_generation_twh,
            total_emissions_mtco2e,
            population,
            renewable_share_pct,
            fossil_share_pct,
            generation_per_capita_kwh,
            emissions_intensity
        FROM agg_country_year_kpis
    """).fetchall()

    assert len(kpi_rows) == 1299

    for row in kpi_rows:

        code, year = row[:2]

        total, emissions = generation.get(
            (code, year, "Total generation"),
            (None, None),
        )

        renewable = generation.get(
            (code, year, "Renewables"),
            (None, None),
        )[0]

        fossil = generation.get(
            (code, year, "Fossil"),
            (None, None),
        )[0]

        nuclear = generation.get(
            (code, year, "Nuclear"),
            (None, None),
        )[0]

        people = population[(code, year)]

        assert people > 0

        assert row[7] == people

        expected_renewable_share = safe_divide(
            None if renewable is None else renewable * 100,
            total,
        )

        expected_fossil_share = safe_divide(
            None if fossil is None else fossil * 100,
            total,
        )

        expected_per_capita = safe_divide(
            None if total is None else total * 1_000_000_000,
            people,
        )

        expected_intensity = safe_divide(
            None if emissions is None else emissions * 1000,
            total,
        )

        expected_values = [
            total,
            renewable,
            fossil,
            nuclear,
            emissions,
            expected_renewable_share,
            expected_fossil_share,
            expected_per_capita,
            expected_intensity,
        ]

        actual_values = [
            *row[2:7],
            *row[8:12],
        ]

        names = [
            "total_generation",
            "renewable_generation",
            "fossil_generation",
            "nuclear_generation",
            "total_emissions",
            "renewable_share",
            "fossil_share",
            "generation_per_capita",
            "emissions_intensity",
        ]

        for name, actual, expected in zip(
            names,
            actual_values,
            expected_values,
        ):

            compare_values(
                actual,
                expected,
                f"{code} {year} {name}",
            )


# 10. Verify the preservation of missing measurements
def test_missing_category_preservation(con):

    result = con.execute("""
        SELECT
            COUNT(*) FILTER (
                WHERE renewable_generation_twh IS NULL
            ),
            COUNT(*) FILTER (
                WHERE nuclear_generation_twh IS NULL
            ),
            COUNT(*) FILTER (
                WHERE renewable_generation_twh IS NULL
                  AND renewable_share_pct IS NOT NULL
            )
        FROM agg_country_year_kpis
    """).fetchall()[0]

    assert result[0] == 5

    assert result[1] == 19

    assert result[2] == 0


# 11. Validate regional weighted renewable share
def test_regional_weighted_renewable_share(con):

    # Calculate independently from detailed fact records.
    rows = con.execute("""
        SELECT
            r.generation_twh,
            t.generation_twh
        FROM fact_generation r
        JOIN fact_generation t
            ON r.iso3_code = t.iso3_code
           AND r.year = t.year
        WHERE r.energy_source = 'Renewables'
          AND t.energy_source = 'Total generation'
          AND r.year = 2025
          AND t.generation_twh > 0
    """).fetchall()

    assert len(rows) > 0

    renewable_total = math.fsum(
        row[0] for row in rows
    )

    generation_total = math.fsum(
        row[1] for row in rows
    )

    expected = (
        renewable_total / generation_total * 100
    )

    # Compare against the derived analytical table.
    actual = con.execute("""
        SELECT
            SUM(renewable_generation_twh) * 100.0
            / NULLIF(SUM(total_generation_twh), 0)
        FROM agg_country_year_kpis
        WHERE year = 2025
          AND renewable_share_pct IS NOT NULL
    """).fetchall()[0][0]

    compare_values(
        actual,
        expected,
        "2025 regional renewable share",
    )


# 12. Negative database constraint tests
@pytest.mark.parametrize(
    "statement, expected_error",
    [
        (
            """
            INSERT INTO dim_year
            SELECT *
            FROM dim_year
            LIMIT 1
            """,
            "primary key",
        ),
        (
            """
            INSERT INTO fact_population
            VALUES ('INVALID_TEST_CODE', 2025, 1000)
            """,
            "foreign key",
        ),
        (
            """
            INSERT INTO dim_year
            VALUES (1900, 1900)
            """,
            "check",
        ),
        (
            """
            INSERT INTO dim_country (
                iso3_code,
                country_name
            )
            VALUES ('TEST_NULL_CODE', NULL)
            """,
            "not null",
        ),
    ],
    ids=[
        "duplicate_primary_key",
        "invalid_foreign_key",
        "invalid_year_check",
        "missing_required_attribute",
    ],
)
def test_constraint_rejection(
    tmp_path,
    statement,
    expected_error,
):

    # Test the actual database schema using a copy.
    # Never modify the original analytical warehouse.

    test_database = tmp_path / "test.duckdb"

    shutil.copy2(
        DATABASE,
        test_database,
    )

    connection = duckdb.connect(
        str(test_database)
    )

    try:

        with pytest.raises(
            duckdb.ConstraintException
        ) as error:

            connection.execute(statement).fetchall()

        assert expected_error in str(
            error.value
        ).lower()

    finally:

        connection.close()

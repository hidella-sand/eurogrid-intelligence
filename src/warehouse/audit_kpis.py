import json
from pathlib import Path

import duckdb


# 1. Project configuration
ROOT = Path(__file__).resolve().parents[2]

GOLD_DIR = ROOT / "data/gold"
REPORT_DIR = ROOT / "reports"

KPI_FILE = GOLD_DIR / "agg_country_year_kpis.parquet"
FACT_FILE = GOLD_DIR / "fact_generation.parquet"
QUALITY_REPORT = REPORT_DIR / "kpis_quality_report.json"

AUDIT_FILE = REPORT_DIR / "kpi_share_anomalies.csv"


# 2. Numerical tolerances
FLOAT_TOLERANCE = 1e-9

# Conditional rounding tolerance:
# If each of the three source measurements
# is independently rounded to 0.01 TWh:
# 0.005 + 0.005 + 0.005 = 0.015 TWh
ROUNDING_TOLERANCE = 0.015


def main():

    print("=" * 65)
    print("EUROGRID - GOLD KPI ANOMALY AUDIT")
    print("=" * 65)

    with QUALITY_REPORT.open(encoding="utf-8") as file:
        report = json.load(file)

    if report["pipeline_status"] != "PASSED":
        raise RuntimeError("KPI pipeline has not passed")

    con = duckdb.connect(":memory:")

    try:

        # 3. Load Gold data
        con.execute(
            """
            CREATE TEMP TABLE kpis AS
            SELECT * FROM read_parquet(?)
            """,
            [str(KPI_FILE)],
        ).fetchall()

        con.execute(
            """
            CREATE TEMP TABLE generation AS
            SELECT * FROM read_parquet(?)
            """,
            [str(FACT_FILE)],
        ).fetchall()

        # 4. Identify and classify share anomalies
        con.execute(
            """
            CREATE TEMP TABLE anomalies AS

            WITH measurements AS (

                SELECT
                    iso3_code,
                    year,
                    total_generation_twh,
                    renewable_generation_twh,
                    fossil_generation_twh,
                    nuclear_generation_twh,

                    renewable_share_pct
                    + fossil_share_pct
                        AS combined_share_pct,

                    renewable_share_pct
                    + fossil_share_pct
                    - 100
                        AS excess_percentage_points,

                    renewable_generation_twh
                    + fossil_generation_twh
                    - total_generation_twh
                        AS excess_twh,

                    ABS(
                        total_generation_twh * 100
                        - ROUND(total_generation_twh * 100)
                    ) < 0.0000001

                    AND ABS(
                        renewable_generation_twh * 100
                        - ROUND(renewable_generation_twh * 100)
                    ) < 0.0000001

                    AND ABS(
                        fossil_generation_twh * 100
                        - ROUND(fossil_generation_twh * 100)
                    ) < 0.0000001

                        AS consistent_with_2dp

                FROM kpis

                WHERE renewable_share_pct
                    + fossil_share_pct > 100
            )

            SELECT
                *,

                CASE

                    WHEN ABS(excess_twh) <= ?
                        THEN 'Floating-point level'

                    WHEN consistent_with_2dp
                     AND excess_twh <= ?
                        THEN 'Consistent with source rounding'

                    ELSE 'Requires further investigation'

                END AS anomaly_class

            FROM measurements
            """,
            [
                FLOAT_TOLERANCE,
                ROUNDING_TOLERANCE + FLOAT_TOLERANCE,
            ],
        ).fetchall()

        # 5. Display anomaly classification
        print("\n===== ANOMALY CLASSIFICATION =====")

        summary = con.execute("""
            SELECT
                anomaly_class,
                COUNT(*) AS records

            FROM anomalies

            GROUP BY anomaly_class

            ORDER BY records DESC
        """).df()

        print(summary.to_string(index=False))

        # 6. Measure the severity of anomalies
        print("\n===== ANOMALY SEVERITY =====")

        severity = con.execute("""
            SELECT
                COUNT(*) AS anomaly_count,

                COUNT(DISTINCT iso3_code)
                    AS affected_countries,

                ROUND(MAX(excess_twh), 9)
                    AS max_excess_twh,

                ROUND(MAX(excess_percentage_points), 9)
                    AS max_excess_pp,

                ROUND(AVG(excess_percentage_points), 9)
                    AS mean_excess_pp

            FROM anomalies
        """).df()

        print(severity.to_string(index=False))

        expected = report["source_anomalies"][
            "combined_share_above_100"
        ]

        actual = int(severity.iloc[0]["anomaly_count"])

        if actual != expected:
            raise RuntimeError(
                "Anomaly count differs from KPI quality report"
            )

        print("\nAnomaly count reconciliation: PASSED")

        # 7. Display the most severe observations
        print("\n===== TOP 15 ANOMALIES =====")

        worst = con.execute("""
            SELECT
                iso3_code,
                year,
                total_generation_twh,
                renewable_generation_twh,
                fossil_generation_twh,

                ROUND(combined_share_pct, 8)
                    AS combined_pct,

                ROUND(excess_twh, 9)
                    AS excess_twh,

                anomaly_class

            FROM anomalies

            ORDER BY excess_percentage_points DESC

            LIMIT 15
        """).df()

        print(worst.to_string(index=False))

        # 8. Compare against published source shares
        print("\n===== PUBLISHED SOURCE SHARE COMPARISON =====")

        published = con.execute("""
            SELECT
                a.iso3_code,
                a.year,

                ROUND(a.combined_share_pct, 6)
                    AS calculated_combined_pct,

                ROUND(
                    r.source_share_pct
                    + f.source_share_pct,
                    6
                ) AS published_combined_pct

            FROM anomalies a

            LEFT JOIN generation r
                ON a.iso3_code = r.iso3_code
               AND a.year = r.year
               AND r.energy_source = 'Renewables'

            LEFT JOIN generation f
                ON a.iso3_code = f.iso3_code
               AND a.year = f.year
               AND f.energy_source = 'Fossil'

            ORDER BY a.excess_percentage_points DESC

            LIMIT 15
        """).df()

        print(published.to_string(index=False))

        # 9. Inspect missing category observations
        print("\n===== MISSING GENERATION CATEGORIES =====")

        missing = con.execute("""
            SELECT
                iso3_code,
                year,
                renewable_generation_twh IS NULL
                    AS missing_renewable,
                nuclear_generation_twh IS NULL
                    AS missing_nuclear

            FROM kpis

            WHERE renewable_generation_twh IS NULL
               OR nuclear_generation_twh IS NULL

            ORDER BY iso3_code, year
        """).df()

        print(missing.to_string(index=False))

        # 10. Check complete generation mix reconciliation
        print("\n===== COMPLETE GENERATION MIX CHECK =====")

        mix = con.execute("""
            SELECT
                COUNT(*) AS complete_mix_records,

                ROUND(
                    MAX(
                        ABS(
                            renewable_generation_twh
                            + fossil_generation_twh
                            + nuclear_generation_twh
                            - total_generation_twh
                        )
                    ),
                    9
                ) AS max_absolute_difference_twh,

                COUNT(*) FILTER (
                    WHERE ABS(
                        renewable_generation_twh
                        + fossil_generation_twh
                        + nuclear_generation_twh
                        - total_generation_twh
                    ) > 0.020000001
                ) AS above_rounding_tolerance

            FROM kpis

            WHERE total_generation_twh IS NOT NULL
              AND renewable_generation_twh IS NOT NULL
              AND fossil_generation_twh IS NOT NULL
              AND nuclear_generation_twh IS NOT NULL
        """).df()

        print(mix.to_string(index=False))

        # 11. Export audit evidence
        anomalies = con.execute("""
            SELECT *

            FROM anomalies

            ORDER BY excess_percentage_points DESC
        """).df()

        anomalies.to_csv(
            AUDIT_FILE,
            index=False,
            encoding="utf-8",
        )

        print(f"\nAudit saved: {AUDIT_FILE.name}")

        print("Original Gold data was not modified.")

        print(
            "\nKPI ANOMALY INVESTIGATION "
            "COMPLETED SUCCESSFULLY"
        )

    finally:
        con.close()


if __name__ == "__main__":
    main()

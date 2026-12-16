
from math import isclose

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def main():
    spark = (
        SparkSession.builder
        .appName("EuroGrid-Spark-Verification")
        .config("spark.sql.shuffle.partitions", "4")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("ERROR")

    try:
        print("=" * 65)
        print("EUROGRID INTELLIGENCE - SPARK VERIFICATION")
        print("=" * 65)

        print("\n===== SPARK ENVIRONMENT =====")

        print(f"Spark version: {spark.version}")
        print(f"Execution mode: {spark.sparkContext.master}")
        print(
            "Default parallelism:",
            spark.sparkContext.defaultParallelism,
        )

        print("\n===== LOADING GOLD DATA =====")

        df = spark.read.parquet(
            "/data/fact_generation.parquet"
        )

        row_count = df.count()

        print(f"Generation records: {row_count:,}")
        print(f"Columns: {len(df.columns)}")
        print(f"Input partitions: {df.rdd.getNumPartitions()}")

        assert row_count == 24386, (
            "Unexpected generation record count"
        )

        print("\n===== PARQUET SCHEMA =====")

        df.printSchema()

        print("\n===== COUNTRY-YEAR COVERAGE =====")

        country_count = df.select("iso3_code").distinct().count()

        country_year_count = (
            df.select("iso3_code", "year")
            .distinct()
            .count()
        )

        print(f"Countries and economies: {country_count}")
        print(f"Country-year pairs: {country_year_count:,}")

        assert country_count == 37
        assert country_year_count == 1299

        print("\n===== ANALYTICAL QUERY =====")

        totals = df.filter(
            F.col("energy_source") == "Total generation"
        )

        result = (
            totals.filter(F.col("year") == 2025)
            .select(
                "iso3_code",
                "year",
                "generation_twh",
                "emissions_mtco2e",
                "emissions_intensity",
            )
            .orderBy(F.desc("generation_twh"))
        )

        result.show(10, truncate=False)

        print("\n===== CROSS-ENGINE VALIDATION =====")

        germany = (
            totals.filter(
                (F.col("iso3_code") == "DEU")
                & (F.col("year") == 2025)
            )
            .select("generation_twh")
            .collect()
        )

        assert len(germany) == 1

        germany_generation = germany[0]["generation_twh"]

        print(
            f"Germany 2025 generation: "
            f"{germany_generation:.2f} TWh"
        )

        assert isclose(
            germany_generation,
            497.04,
            rel_tol=0,
            abs_tol=0.005,
        )

        print("Record count validation: PASSED")
        print("Country coverage validation: PASSED")
        print("Country-year validation: PASSED")
        print("DuckDB reference comparison: PASSED")

        print("\n" + "=" * 65)
        print("SPARK VERIFICATION COMPLETED SUCCESSFULLY")
        print("=" * 65)

    finally:
        spark.stop()


if __name__ == "__main__":
    main()

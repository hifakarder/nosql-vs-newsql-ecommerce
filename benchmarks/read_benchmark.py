
import csv
import math
import statistics
import time
from pathlib import Path

from pymongo import MongoClient
import psycopg


# ============================================================
# 1. DATABASE CONFIGURATION
# ============================================================

MONGO_URI = "mongodb://localhost:27017/?replicaSet=rs0"
MONGO_DATABASE = "ecommerce_db"

COCKROACH_URI = (
    "postgresql://root@localhost:26257/"
    "ecommerce_db?sslmode=disable"
)


# ============================================================
# 2. EXPERIMENTAL CONFIGURATION
# ============================================================

WARMUP_ITERATIONS = 10
NUM_RUNS = 5
OPERATIONS_PER_RUN = 100

PROJECT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_DIR / "results"

RAW_RESULTS_FILE = RESULTS_DIR / "read_benchmark_raw.csv"
SUMMARY_FILE = RESULTS_DIR / "read_benchmark_summary.csv"


# ============================================================
# 3. CSV OUTPUT FUNCTIONS
# ============================================================

def save_raw_results(results):

    fieldnames = [
        "database",
        "test",
        "run",
        "iteration",
        "response_time_ms",
        "records_returned"
    ]

    with open(
        RAW_RESULTS_FILE,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(results)


def calculate_percentile(values, percentile):

    sorted_values = sorted(values)

    index = math.ceil(
        percentile * len(sorted_values)
    ) - 1

    return sorted_values[max(0, index)]


def save_summary(raw_results):

    grouped = {}

    for record in raw_results:

        key = (
            record["database"],
            record["test"]
        )

        grouped.setdefault(key, []).append(record)

    summary = []

    for (database, test), records in grouped.items():

        times = [
            record["response_time_ms"]
            for record in records
        ]

        average = statistics.mean(times)

        summary.append({

            "database": database,

            "test": test,

            "operations": len(times),

            "average_ms": round(average, 4),

            "median_ms": round(
                statistics.median(times), 4
            ),

            "p95_ms": round(
                calculate_percentile(times, 0.95), 4
            ),

            "minimum_ms": round(min(times), 4),

            "maximum_ms": round(max(times), 4),

            "sequential_ops_per_second": round(
                1000 / average, 2
            ),

            "records_per_query": records[0]["records_returned"]

        })

    with open(
        SUMMARY_FILE,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(summary[0].keys())
        )

        writer.writeheader()
        writer.writerows(summary)

    return summary


# ============================================================
# 4. BENCHMARK EXECUTION FUNCTION
# ============================================================

def run_benchmark(
    test_name,
    mongo_function,
    sql_function,
    expected_count,
    raw_results
):

    print()
    print("=" * 60)
    print(test_name)
    print("=" * 60)

    # --------------------------------------------------------
    # Warm-up
    # --------------------------------------------------------

    print("Performing warm-up executions...")

    for _ in range(WARMUP_ITERATIONS):

        mongo_function()
        sql_function()

    print("Warm-up completed.")

    # --------------------------------------------------------
    # Actual measurements
    # --------------------------------------------------------

    for run in range(1, NUM_RUNS + 1):

        print(
            f"Run {run}/{NUM_RUNS}..."
        )

        for iteration in range(
            1,
            OPERATIONS_PER_RUN + 1
        ):

            # Alternate execution order to reduce
            # systematic order-related bias.

            if (run + iteration) % 2 == 0:

                execution_order = [
                    ("MongoDB", mongo_function),
                    ("CockroachDB", sql_function)
                ]

            else:

                execution_order = [
                    ("CockroachDB", sql_function),
                    ("MongoDB", mongo_function)
                ]

            for database, function in execution_order:

                start_time = time.perf_counter_ns()

                result = function()

                end_time = time.perf_counter_ns()

                elapsed_ms = (
                    end_time - start_time
                ) / 1_000_000

                # Count returned records after timing.

                if test_name == "A1 - Product Lookup by ID":

                    records_returned = (
                        1 if result is not None else 0
                    )

                else:

                    records_returned = len(result)

                if records_returned != expected_count:

                    raise RuntimeError(
                        f"{database} returned "
                        f"{records_returned} records, "
                        f"expected {expected_count}."
                    )

                raw_results.append({

                    "database": database,

                    "test": test_name,

                    "run": run,

                    "iteration": iteration,

                    "response_time_ms": round(
                        elapsed_ms, 6
                    ),

                    "records_returned": records_returned

                })

    print("Benchmark completed successfully.")


# ============================================================
# 5. MAIN PROGRAM
# ============================================================

def main():

    mongo_client = None
    sql_connection = None
    sql_cursor = None

    raw_results = []

    try:

        print("=" * 60)
        print("MONGODB VS COCKROACHDB")
        print("READ PERFORMANCE BENCHMARK")
        print("=" * 60)

        # ----------------------------------------------------
        # Connect to MongoDB
        # ----------------------------------------------------

        mongo_client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=5000
        )

        mongo_client.admin.command("ping")

        mongo_db = mongo_client[MONGO_DATABASE]

        mongo_products = mongo_db.products

        print("MongoDB connection: SUCCESS")

        # ----------------------------------------------------
        # Connect to CockroachDB
        # ----------------------------------------------------

        sql_connection = psycopg.connect(
            COCKROACH_URI,
            connect_timeout=5
        )

        sql_cursor = sql_connection.cursor()

        print("CockroachDB connection: SUCCESS")

        # ----------------------------------------------------
        # Select the same product for both databases
        # ----------------------------------------------------

        first_product = next(
            iter(
                mongo_products.find(
                    {},
                    {
                        "_id": 0,
                        "product_id": 1,
                        "category": 1
                    }
                ).sort("product_id", 1).limit(1)
            ),
            None
        )

        if first_product is None:

            raise RuntimeError(
                "No products found in MongoDB."
            )

        product_id = first_product["product_id"]

        category = first_product["category"]

        sql_cursor.execute(
            """
            SELECT product_id, category
            FROM products
            WHERE product_id = %s
            """,
            (product_id,)
        )

        sql_product = sql_cursor.fetchone()

        if sql_product is None:

            raise RuntimeError(
                "Selected product does not exist "
                "in CockroachDB."
            )

        if (
            sql_product[0] != product_id
            or sql_product[1] != category
        ):

            raise RuntimeError(
                "Product selection differs between databases."
            )

        print()
        print("Selected product:", product_id)
        print("Selected category:", category)

        # ----------------------------------------------------
        # Verify category result counts
        # ----------------------------------------------------

        mongo_category_count = mongo_products.count_documents(
            {"category": category}
        )

        sql_cursor.execute(
            """
            SELECT COUNT(*)
            FROM products
            WHERE category = %s
            """,
            (category,)
        )

        sql_category_count = sql_cursor.fetchone()[0]

        if mongo_category_count != sql_category_count:

            raise RuntimeError(
                "Category record counts do not match."
            )

        print(
            "Products in selected category:",
            mongo_category_count
        )

        print("Input verification: PASSED")

        # ----------------------------------------------------
        # Define A1: Product lookup by ID
        # ----------------------------------------------------

        def mongo_lookup_by_id():

            return mongo_products.find_one(
                {"product_id": product_id},
                {
                    "_id": 0,
                    "product_id": 1,
                    "product_name": 1,
                    "category": 1,
                    "price": 1
                }
            )

        def sql_lookup_by_id():

            sql_cursor.execute(
                """
                SELECT
                    product_id,
                    product_name,
                    category,
                    price
                FROM products
                WHERE product_id = %s
                """,
                (product_id,)
            )

            return sql_cursor.fetchone()

        # ----------------------------------------------------
        # Define A2: Product retrieval by category
        # ----------------------------------------------------

        def mongo_lookup_by_category():

            return list(
                mongo_products.find(
                    {"category": category},
                    {
                        "_id": 0,
                        "product_id": 1,
                        "product_name": 1,
                        "category": 1,
                        "price": 1
                    }
                )
            )

        def sql_lookup_by_category():

            sql_cursor.execute(
                """
                SELECT
                    product_id,
                    product_name,
                    category,
                    price
                FROM products
                WHERE category = %s
                """,
                (category,)
            )

            return sql_cursor.fetchall()

        # ----------------------------------------------------
        # Run A1
        # ----------------------------------------------------

        run_benchmark(
            "A1 - Product Lookup by ID",
            mongo_lookup_by_id,
            sql_lookup_by_id,
            1,
            raw_results
        )

        # ----------------------------------------------------
        # Run A2
        # ----------------------------------------------------

        run_benchmark(
            "A2 - Product Retrieval by Category",
            mongo_lookup_by_category,
            sql_lookup_by_category,
            mongo_category_count,
            raw_results
        )

        # ----------------------------------------------------
        # Save experimental results
        # ----------------------------------------------------

        RESULTS_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        save_raw_results(raw_results)

        summary = save_summary(raw_results)

        # ----------------------------------------------------
        # Display summary
        # ----------------------------------------------------

        print()
        print("=" * 60)
        print("READ PERFORMANCE SUMMARY")
        print("=" * 60)

        for result in summary:

            print()
            print(result["database"])
            print("Test:", result["test"])
            print("Operations:", result["operations"])

            print(
                "Average response time:",
                result["average_ms"],
                "ms"
            )

            print(
                "Median response time:",
                result["median_ms"],
                "ms"
            )

            print(
                "P95 response time:",
                result["p95_ms"],
                "ms"
            )

            print(
                "Minimum response time:",
                result["minimum_ms"],
                "ms"
            )

            print(
                "Maximum response time:",
                result["maximum_ms"],
                "ms"
            )

            print(
                "Sequential operations/second:",
                result["sequential_ops_per_second"]
            )

        print()
        print("=" * 60)
        print("BENCHMARK COMPLETED SUCCESSFULLY")
        print("=" * 60)

        print()
        print("Raw results:", RAW_RESULTS_FILE)
        print("Summary results:", SUMMARY_FILE)

    except Exception as error:

        print()
        print("=" * 60)
        print("BENCHMARK ERROR")
        print("=" * 60)

        print(type(error).__name__ + ":", error)

    finally:

        if sql_cursor is not None:
            sql_cursor.close()

        if sql_connection is not None:
            sql_connection.close()

        if mongo_client is not None:
            mongo_client.close()


# ============================================================
# PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()

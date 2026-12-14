
import csv
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
import psycopg


# ============================================================
# CONFIGURATION
# ============================================================

MONGO_URI = "mongodb://localhost:27017/?replicaSet=rs0"
SQL_DSN = (
    "postgresql://root@localhost:26257/"
    "ecommerce_db?sslmode=disable"
)

DATABASE_NAME = "ecommerce_db"

RUNS = 5
OPERATIONS_PER_RUN = 100
WARMUP_OPERATIONS = 10

PRODUCT_ID = "PRD00001"
CUSTOMER_PREFIX = "WBENCH_"

RESULTS_DIR = Path("results")


# ============================================================
# DATABASE CONNECTIONS
# ============================================================

print("=" * 60)
print("MONGODB VS COCKROACHDB")
print("WRITE PERFORMANCE BENCHMARK")
print("=" * 60)

mongo_client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=5000
)

mongo_db = mongo_client[DATABASE_NAME]

sql_conn = psycopg.connect(SQL_DSN)
sql_cursor = sql_conn.cursor()

mongo_customers = mongo_db["customers"]
mongo_inventory = mongo_db["inventory"]

sql_customers = "customers"
sql_inventory = "inventory"


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def create_customer(customer_id, timestamp):
    return {
        "customer_id": customer_id,
        "customer_name": f"Benchmark Customer {customer_id}",
        "email": f"{customer_id.lower()}@example.test",
        "city": "Benchmark City",
        "created_at": timestamp
    }


def insert_mongo_customer(record):
    result = mongo_customers.insert_one(record)

    if not result.acknowledged:
        raise RuntimeError("MongoDB insert was not acknowledged.")


def insert_sql_customer(record):
    sql_cursor.execute(
        """
        INSERT INTO customers
        (customer_id, customer_name, email, city, created_at)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (
            record["customer_id"],
            record["customer_name"],
            record["email"],
            record["city"],
            record["created_at"]
        )
    )

    if sql_cursor.rowcount != 1:
        raise RuntimeError("CockroachDB insert did not affect one row.")

    sql_conn.commit()


def update_mongo_inventory(timestamp):
    result = mongo_inventory.update_one(
        {"product_id": PRODUCT_ID},
        {
            "$inc": {"stock_quantity": 1},
            "$set": {"updated_at": timestamp}
        }
    )

    if result.matched_count != 1 or result.modified_count != 1:
        raise RuntimeError("MongoDB inventory update failed.")


def update_sql_inventory(timestamp):
    sql_cursor.execute(
        """
        UPDATE inventory
        SET stock_quantity = stock_quantity + 1,
            updated_at = %s
        WHERE product_id = %s
        """,
        (timestamp, PRODUCT_ID)
    )

    if sql_cursor.rowcount != 1:
        raise RuntimeError("CockroachDB inventory update failed.")

    sql_conn.commit()


def measure_operation(database, test_name, run_number,
                      iteration, operation):

    start = time.perf_counter()

    operation()

    elapsed_ms = (time.perf_counter() - start) * 1000

    raw_results.append({
        "database": database,
        "test": test_name,
        "run": run_number,
        "iteration": iteration,
        "response_time_ms": round(elapsed_ms, 6),
        "affected_rows": 1
    })


def get_stock_quantities():
    mongo_record = mongo_inventory.find_one(
        {"product_id": PRODUCT_ID},
        {"_id": 0, "stock_quantity": 1}
    )

    sql_cursor.execute(
        """
        SELECT stock_quantity
        FROM inventory
        WHERE product_id = %s
        """,
        (PRODUCT_ID,)
    )

    sql_record = sql_cursor.fetchone()

    if mongo_record is None or sql_record is None:
        raise RuntimeError("Inventory record not found.")

    mongo_stock = mongo_record["stock_quantity"]
    sql_stock = sql_record[0]

    if mongo_stock != sql_stock:
        raise RuntimeError(
            f"Initial stock mismatch: MongoDB={mongo_stock}, "
            f"CockroachDB={sql_stock}"
        )

    return mongo_stock, sql_stock


def restore_inventory(original_stock):
    timestamp = now_utc()

    mongo_inventory.update_one(
        {"product_id": PRODUCT_ID},
        {
            "$set": {
                "stock_quantity": original_stock,
                "updated_at": timestamp
            }
        }
    )

    sql_cursor.execute(
        """
        UPDATE inventory
        SET stock_quantity = %s,
            updated_at = %s
        WHERE product_id = %s
        """,
        (original_stock, timestamp, PRODUCT_ID)
    )

    if sql_cursor.rowcount != 1:
        raise RuntimeError("Could not restore SQL inventory.")

    sql_conn.commit()


def cleanup_customers(customer_ids):
    if not customer_ids:
        return

    mongo_customers.delete_many(
        {"customer_id": {"$in": customer_ids}}
    )

    sql_cursor.execute(
        """
        DELETE FROM customers
        WHERE customer_id = ANY(%s)
        """,
        (customer_ids,)
    )

    sql_conn.commit()


def calculate_summary():
    grouped = {}

    for row in raw_results:
        key = (row["database"], row["test"])

        if key not in grouped:
            grouped[key] = []

        grouped[key].append(row["response_time_ms"])

    summaries = []

    for (database, test_name), values in grouped.items():

        sorted_values = sorted(values)

        average = statistics.mean(values)
        median = statistics.median(values)

        p95_position = math.ceil(0.95 * len(sorted_values)) - 1
        p95 = sorted_values[p95_position]

        summaries.append({
            "database": database,
            "test": test_name,
            "operations": len(values),
            "average_ms": round(average, 6),
            "median_ms": round(median, 6),
            "p95_ms": round(p95, 6),
            "min_ms": round(min(values), 6),
            "max_ms": round(max(values), 6),
            "sequential_ops_per_second": round(
                1000 / average, 2
            )
        })

    return summaries


# ============================================================
# BENCHMARK EXECUTION
# ============================================================

raw_results = []

customer_ids = [
    f"{CUSTOMER_PREFIX}{i:06d}"
    for i in range(1, RUNS * OPERATIONS_PER_RUN + 1)
]

original_stock = None

try:

    # --------------------------------------------------------
    # CONNECTION CHECKS
    # --------------------------------------------------------

    mongo_client.admin.command("ping")

    sql_cursor.execute("SELECT 1")
    sql_cursor.fetchone()

    print("\nMongoDB connection: SUCCESS")
    print("CockroachDB connection: SUCCESS")

    # --------------------------------------------------------
    # CHECK FOR EXISTING BENCHMARK CUSTOMERS
    # --------------------------------------------------------

    mongo_existing = mongo_customers.count_documents(
        {"customer_id": {"$in": customer_ids}}
    )

    sql_cursor.execute(
        """
        SELECT COUNT(*)
        FROM customers
        WHERE customer_id = ANY(%s)
        """,
        (customer_ids,)
    )

    sql_existing = sql_cursor.fetchone()[0]

    if mongo_existing > 0 or sql_existing > 0:
        raise RuntimeError(
            "Benchmark customer IDs already exist. "
            "Stop and inspect the database before proceeding."
        )

    print("\nBenchmark customer IDs: AVAILABLE")

    # --------------------------------------------------------
    # B1 - INSERT CUSTOMER
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("B1 - INSERT CUSTOMER")
    print("=" * 60)

    print("Performing warm-up executions...")

    warmup_ids = [
        f"{CUSTOMER_PREFIX}WARMUP_{i:03d}"
        for i in range(1, WARMUP_OPERATIONS + 1)
    ]

    for customer_id in warmup_ids:
        record = create_customer(customer_id, now_utc())

        insert_mongo_customer(record)
        insert_sql_customer(record)

    cleanup_customers(warmup_ids)

    print("Warm-up completed.")

    records = [
        create_customer(customer_id, now_utc())
        for customer_id in customer_ids
    ]

    for run_number in range(1, RUNS + 1):

        print(f"Run {run_number}/{RUNS}...")

        start_index = (run_number - 1) * OPERATIONS_PER_RUN

        for j in range(OPERATIONS_PER_RUN):

            index = start_index + j
            record = records[index]

            operations = [
                (
                    "MongoDB",
                    lambda r=record: insert_mongo_customer(r)
                ),
                (
                    "CockroachDB",
                    lambda r=record: insert_sql_customer(r)
                )
            ]

            if index % 2 == 1:
                operations.reverse()

            for database, operation in operations:
                measure_operation(
                    database,
                    "B1 - Insert Customer",
                    run_number,
                    j + 1,
                    operation
                )

    # Verify inserted customer counts before cleanup.
    mongo_inserted = mongo_customers.count_documents(
        {"customer_id": {"$in": customer_ids}}
    )

    sql_cursor.execute(
        """
        SELECT COUNT(*)
        FROM customers
        WHERE customer_id = ANY(%s)
        """,
        (customer_ids,)
    )

    sql_inserted = sql_cursor.fetchone()[0]

    if mongo_inserted != len(customer_ids):
        raise RuntimeError("MongoDB inserted customer count mismatch.")

    if sql_inserted != len(customer_ids):
        raise RuntimeError("CockroachDB inserted customer count mismatch.")

    print("B1 insertion verification: PASSED")

    # Remove temporary customer records.
    cleanup_customers(customer_ids)

    # --------------------------------------------------------
    # B2 - UPDATE INVENTORY
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("B2 - UPDATE INVENTORY")
    print("=" * 60)

    mongo_stock, sql_stock = get_stock_quantities()
    original_stock = mongo_stock

    print(f"Selected product: {PRODUCT_ID}")
    print(f"Initial stock quantity: {original_stock}")

    print("\nPerforming warm-up executions...")

    for _ in range(WARMUP_OPERATIONS):
        timestamp = now_utc()
        update_mongo_inventory(timestamp)
        update_sql_inventory(timestamp)

    # Reset warm-up changes before measured operations.
    restore_inventory(original_stock)

    print("Warm-up completed.")

    for run_number in range(1, RUNS + 1):

        print(f"Run {run_number}/{RUNS}...")

        for j in range(OPERATIONS_PER_RUN):

            timestamp = now_utc()

            operations = [
                (
                    "MongoDB",
                    lambda t=timestamp: update_mongo_inventory(t)
                ),
                (
                    "CockroachDB",
                    lambda t=timestamp: update_sql_inventory(t)
                )
            ]

            global_index = (
                (run_number - 1) * OPERATIONS_PER_RUN + j
            )

            if global_index % 2 == 1:
                operations.reverse()

            for database, operation in operations:
                measure_operation(
                    database,
                    "B2 - Update Inventory",
                    run_number,
                    j + 1,
                    operation
                )

    print("B2 benchmark completed.")

    # Restore the original stock quantity.
    restore_inventory(original_stock)
    original_stock = None

    # --------------------------------------------------------
    # SAVE RESULTS
    # --------------------------------------------------------

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    raw_path = RESULTS_DIR / "write_benchmark_raw.csv"
    summary_path = RESULTS_DIR / "write_benchmark_summary.csv"

    summaries = calculate_summary()

    with open(raw_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "database",
                "test",
                "run",
                "iteration",
                "response_time_ms",
                "affected_rows"
            ]
        )

        writer.writeheader()
        writer.writerows(raw_results)

    with open(
        summary_path, "w", newline="", encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "database",
                "test",
                "operations",
                "average_ms",
                "median_ms",
                "p95_ms",
                "min_ms",
                "max_ms",
                "sequential_ops_per_second"
            ]
        )

        writer.writeheader()
        writer.writerows(summaries)

    # --------------------------------------------------------
    # DISPLAY SUMMARY
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("WRITE PERFORMANCE SUMMARY")
    print("=" * 60)

    for result in summaries:

        print(f"\n{result['database']}")
        print(f"Test: {result['test']}")
        print(f"Operations: {result['operations']}")
        print(f"Average response time: {result['average_ms']} ms")
        print(f"Median response time: {result['median_ms']} ms")
        print(f"P95 response time: {result['p95_ms']} ms")
        print(f"Minimum response time: {result['min_ms']} ms")
        print(f"Maximum response time: {result['max_ms']} ms")
        print(
            "Sequential operations/second: "
            f"{result['sequential_ops_per_second']}"
        )

    print("\n" + "=" * 60)
    print("BENCHMARK COMPLETED SUCCESSFULLY")
    print("=" * 60)

    print(f"\nRaw results: {raw_path.resolve()}")
    print(f"Summary results: {summary_path.resolve()}")

finally:

    # Safety cleanup if the script stops unexpectedly.
    try:
        cleanup_customers(customer_ids)
    finally:
        if original_stock is not None:
            restore_inventory(original_stock)

        sql_cursor.close()
        sql_conn.close()
        mongo_client.close()

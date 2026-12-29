import csv
import math
import statistics
import time
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from bson.decimal128 import Decimal128
from pymongo import MongoClient
from pymongo.errors import PyMongoError
import psycopg
from psycopg_pool import ConnectionPool


# ============================================================
# 1. CONFIGURATION
# ============================================================

MONGO_URI = "mongodb://localhost:27017/?replicaSet=rs0"

SQL_DSN = (
    "postgresql://root@localhost:26257/"
    "ecommerce_db?sslmode=disable"
)

DATABASE_NAME = "ecommerce_db"

# Transaction benchmark settings
WARMUP_OPERATIONS = 5
MEASURED_OPERATIONS = 50

# Concurrent purchase settings
CONCURRENT_REQUESTS = 20
INITIAL_TEST_STOCK = 1000
CONCURRENT_INITIAL_STOCK = 10
PURCHASE_QUANTITY = 1
MAX_RETRIES = 10

# Temporary benchmark identifiers
TEST_PREFIX = "TXBENCH_"
TEST_PRODUCT_ID = "TXBENCH_PRODUCT"

RESULTS_DIR = Path("results")

PRODUCT_PRICE = Decimal("21.39")


# ============================================================
# 2. DATABASE CONNECTIONS
# ============================================================

print("=" * 65)
print("MONGODB VS COCKROACHDB")
print("TRANSACTION PERFORMANCE BENCHMARK")
print("=" * 65)

mongo_client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=5000,
    maxPoolSize=50
)

mongo_db = mongo_client[DATABASE_NAME]

sql_pool = ConnectionPool(
    conninfo=SQL_DSN,
    min_size=5,
    max_size=25,
    timeout=30,
    kwargs={"autocommit": False}
)

sql_pool.wait()


# ============================================================
# 3. SHARED HELPERS
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def create_order_id():
    return TEST_PREFIX + uuid.uuid4().hex[:16]


def create_customer_id():
    return TEST_PREFIX + uuid.uuid4().hex[:16]


def create_customer(customer_id):
    return {
        "customer_id": customer_id,
        "customer_name": "Transaction Benchmark Customer",
        "email": f"{customer_id.lower()}@example.test",
        "city": "Benchmark City",
        "created_at": now_utc()
    }


def decimal_price():
    return PRODUCT_PRICE


def print_section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)



# ============================================================
# 4. PREPARE TEMPORARY BENCHMARK DATA
# ============================================================

customer_ids = [
    f"{TEST_PREFIX}CUSTOMER_{i:03d}"
    for i in range(CONCURRENT_REQUESTS + 1)
]


def prepare_test_data():

    print_section("PREPARING TEMPORARY TEST DATA")

    # Check that previous benchmark data does not exist.
    mongo_existing = mongo_db.customers.count_documents({
        "customer_id": {"$in": customer_ids}
    })

    mongo_product_existing = mongo_db.products.count_documents({
        "product_id": TEST_PRODUCT_ID
    })

    mongo_inventory_existing = mongo_db.inventory.count_documents({
        "product_id": TEST_PRODUCT_ID
    })
    mongo_orders_existing = mongo_db.orders.count_documents({
    "order_id": {"$regex": "^TXBENCH_"}
    })

    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM customers
                WHERE customer_id = ANY(%s)
                """,
                (customer_ids,)
            )
            sql_existing = cursor.fetchone()[0]

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM products
                WHERE product_id = %s
                """,
                (TEST_PRODUCT_ID,)
            )
            sql_product_existing = cursor.fetchone()[0]

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM inventory
                WHERE product_id = %s
                """,
                (TEST_PRODUCT_ID,)
            )
            sql_inventory_existing = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM orders
                WHERE LEFT(order_id, %s) = %s
                """,
                (len(TEST_PREFIX), TEST_PREFIX)
            )
            sql_orders_existing = cursor.fetchone()[0]
            
    global cleanup_allowed
    if any([
        mongo_existing,
        mongo_product_existing,
        mongo_inventory_existing,
        mongo_orders_existing,
        sql_existing,
        sql_product_existing,
        sql_inventory_existing,
        sql_orders_existing
    ]):
        raise RuntimeError(
            "Temporary transaction benchmark data already exists. "
            "Stop and inspect both databases before proceeding."
        )

    cleanup_allowed = True

    # Create temporary customers in MongoDB.
    mongo_db.customers.insert_many([
        create_customer(customer_id)
        for customer_id in customer_ids
    ])

    # Create temporary product in MongoDB.
    mongo_db.products.insert_one({
        "product_id": TEST_PRODUCT_ID,
        "product_name": "Transaction Benchmark Product",
        "category": "Benchmark",
        "price": Decimal128(PRODUCT_PRICE),
        "created_at": now_utc()
    })

    # Create temporary inventory in MongoDB.
    mongo_db.inventory.insert_one({
        "product_id": TEST_PRODUCT_ID,
        "stock_quantity": INITIAL_TEST_STOCK,
        "updated_at": now_utc()
    })

    # Create matching records in CockroachDB.
    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:

            cursor.executemany(
                """
                INSERT INTO customers (
                    customer_id,
                    customer_name,
                    email,
                    city,
                    created_at
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    (
                        customer_id,
                        "Transaction Benchmark Customer",
                        f"{customer_id.lower()}@example.test",
                        "Benchmark City",
                        now_utc()
                    )
                    for customer_id in customer_ids
                ]
            )

            cursor.execute(
                """
                INSERT INTO products (
                    product_id,
                    product_name,
                    category,
                    price,
                    created_at
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    TEST_PRODUCT_ID,
                    "Transaction Benchmark Product",
                    "Benchmark",
                    PRODUCT_PRICE,
                    now_utc()
                )
            )

            cursor.execute(
                """
                INSERT INTO inventory (
                    product_id,
                    stock_quantity,
                    updated_at
                )
                VALUES (%s, %s, %s)
                """,
                (
                    TEST_PRODUCT_ID,
                    INITIAL_TEST_STOCK,
                    now_utc()
                )
            )

    print("Temporary customers created:", len(customer_ids))
    print("Temporary product created:", TEST_PRODUCT_ID)
    print("Initial test stock:", INITIAL_TEST_STOCK)
    print("Temporary data preparation: SUCCESS")



# ============================================================
# 5. TRANSACTION FUNCTIONS
# ============================================================

def build_order(order_id, customer_id):
    return {
        "order_id": order_id,
        "customer_id": customer_id,
        "total_amount": Decimal128(PRODUCT_PRICE),
        "status": "completed",
        "created_at": now_utc(),
        "items": [
            {
                "order_id": order_id,
                "product_id": TEST_PRODUCT_ID,
                "quantity": PURCHASE_QUANTITY,
                "unit_price": Decimal128(PRODUCT_PRICE)
            }
        ]
    }


def purchase_mongodb(order_id, customer_id, force_failure=False):

    def transaction_callback(session):

        # 1. Deduct inventory only if sufficient stock exists.
        result = mongo_db.inventory.update_one(
            {
                "product_id": TEST_PRODUCT_ID,
                "stock_quantity": {
                    "$gte": PURCHASE_QUANTITY
                }
            },
            {
                "$inc": {
                    "stock_quantity": -PURCHASE_QUANTITY
                },
                "$set": {
                    "updated_at": now_utc()
                }
            },
            session=session
        )

        if result.modified_count != 1:
            return False

        # 2. Insert the order document.
        order = build_order(order_id, customer_id)

        mongo_db.orders.insert_one(
            order,
            session=session
        )

        # 3. Deliberately fail to test rollback.
        if force_failure:
            raise RuntimeError("Intentional rollback test")

        return True

    with mongo_client.start_session() as session:

        try:
            return session.with_transaction(
                transaction_callback
            )

        except RuntimeError as error:
            if force_failure and str(error) == "Intentional rollback test":
                return "ROLLED_BACK"
            raise


def purchase_cockroachdb(order_id, customer_id, force_failure=False):

    for attempt in range(MAX_RETRIES):

        try:
            with sql_pool.connection() as conn:

                with conn.cursor() as cursor:

                    # 1. Deduct inventory only if sufficient stock exists.
                    cursor.execute(
                        """
                        UPDATE inventory
                        SET stock_quantity = stock_quantity - %s,
                            updated_at = %s
                        WHERE product_id = %s
                          AND stock_quantity >= %s
                        """,
                        (
                            PURCHASE_QUANTITY,
                            now_utc(),
                            TEST_PRODUCT_ID,
                            PURCHASE_QUANTITY
                        )
                    )

                    if cursor.rowcount != 1:
                        return False

                    # 2. Insert the order.
                    cursor.execute(
                        """
                        INSERT INTO orders (
                            order_id,
                            customer_id,
                            total_amount,
                            status,
                            created_at
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            customer_id,
                            PRODUCT_PRICE,
                            "completed",
                            now_utc()
                        )
                    )

                    # 3. Insert the order item.
                    cursor.execute(
                        """
                        INSERT INTO order_items (
                            order_id,
                            product_id,
                            quantity,
                            unit_price
                        )
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            TEST_PRODUCT_ID,
                            PURCHASE_QUANTITY,
                            PRODUCT_PRICE
                        )
                    )

                    # 4. Deliberately fail to test rollback.
                    if force_failure:
                        raise RuntimeError(
                            "Intentional rollback test"
                        )

                # Leaving the connection context commits the transaction.
                return True

        except RuntimeError as error:
            if force_failure and str(error) == "Intentional rollback test":
                return "ROLLED_BACK"
            raise

        except psycopg.Error as error:
            # CockroachDB serialization failure.
            if error.sqlstate == "40001" and attempt < MAX_RETRIES - 1:
                time.sleep(0.01 * (attempt + 1))
                continue

            raise

    raise RuntimeError("CockroachDB transaction retry limit exceeded.")


def measure_transaction(database, test_name, operation):

    start = time.perf_counter()

    result = operation()

    elapsed_ms = (time.perf_counter() - start) * 1000

    return {
        "database": database,
        "test": test_name,
        "response_time_ms": round(elapsed_ms, 6),
        "result": result
    }



# ============================================================
# 6. TRANSACTION VERIFICATION
# ============================================================

def get_mongodb_stock():
    record = mongo_db.inventory.find_one(
        {"product_id": TEST_PRODUCT_ID},
        {"_id": 0, "stock_quantity": 1}
    )

    if record is None:
        raise RuntimeError("MongoDB test inventory not found.")

    return record["stock_quantity"]


def get_cockroach_stock():
    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT stock_quantity
                FROM inventory
                WHERE product_id = %s
                """,
                (TEST_PRODUCT_ID,)
            )

            record = cursor.fetchone()

    if record is None:
        raise RuntimeError("CockroachDB test inventory not found.")

    return record[0]


def verify_purchase_mongodb(order_id):

    order = mongo_db.orders.find_one({
        "order_id": order_id
    })

    if order is None:
        return False

    return (
        order["customer_id"] in customer_ids
        and len(order["items"]) == 1
        and order["items"][0]["product_id"] == TEST_PRODUCT_ID
        and order["items"][0]["quantity"] == PURCHASE_QUANTITY
    )


def verify_purchase_cockroachdb(order_id):

    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                """
                SELECT o.order_id,
                       o.customer_id,
                       oi.product_id,
                       oi.quantity
                FROM orders o
                JOIN order_items oi
                  ON o.order_id = oi.order_id
                WHERE o.order_id = %s
                """,
                (order_id,)
            )

            record = cursor.fetchone()

    if record is None:
        return False

    return (
        record[1] in customer_ids
        and record[2] == TEST_PRODUCT_ID
        and record[3] == PURCHASE_QUANTITY
    )


def verify_no_purchase_mongodb(order_id):

    order_count = mongo_db.orders.count_documents({
        "order_id": order_id
    })

    return order_count == 0


def verify_no_purchase_cockroachdb(order_id):

    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM orders
                WHERE order_id = %s
                """,
                (order_id,)
            )

            count = cursor.fetchone()[0]

    return count == 0


def verify_matching_stock():

    mongo_stock = get_mongodb_stock()
    sql_stock = get_cockroach_stock()

    print("MongoDB stock:", mongo_stock)
    print("CockroachDB stock:", sql_stock)

    if mongo_stock != sql_stock:
        raise RuntimeError(
            "Inventory mismatch between databases."
        )

    return mongo_stock



# ============================================================
# 7. C1 - SUCCESSFUL PURCHASE TRANSACTIONS
# ============================================================

raw_results = []
cleanup_allowed = False

def run_successful_purchase_test():

    print_section("C1 - SUCCESSFUL PURCHASE TRANSACTIONS")

    initial_stock = verify_matching_stock()

    print("Initial stock:", initial_stock)

    # Warm-up transactions.
    print("\nPerforming warm-up transactions...")

    for i in range(WARMUP_OPERATIONS):

        order_id = f"{TEST_PREFIX}WARMUP_{i:03d}"
        customer_id = customer_ids[i]

        mongo_result = purchase_mongodb(
            order_id, customer_id
        )

        sql_result = purchase_cockroachdb(
            order_id, customer_id
        )

        if mongo_result is not True or sql_result is not True:
            raise RuntimeError("Warm-up purchase failed.")

        if not verify_purchase_mongodb(order_id):
            raise RuntimeError("MongoDB warm-up verification failed.")

        if not verify_purchase_cockroachdb(order_id):
            raise RuntimeError("CockroachDB warm-up verification failed.")


    # Remove warm-up orders and restore stock.
    for i in range(WARMUP_OPERATIONS):

        order_id = f"{TEST_PREFIX}WARMUP_{i:03d}"

        mongo_db.orders.delete_one({"order_id": order_id})

        with psycopg.connect(SQL_DSN) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM order_items WHERE order_id = %s",
                    (order_id,)
                )

                cursor.execute(
                    "DELETE FROM orders WHERE order_id = %s",
                    (order_id,)
                )

    mongo_db.inventory.update_one(
        {"product_id": TEST_PRODUCT_ID},
        {"$set": {"stock_quantity": initial_stock}}
    )

    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE inventory
                SET stock_quantity = %s
                WHERE product_id = %s
                """,
                (initial_stock, TEST_PRODUCT_ID)
            )

    print("Warm-up completed.")

    # Measured transactions.
    print("\nPerforming measured transactions...")

    for i in range(MEASURED_OPERATIONS):

        order_id = f"{TEST_PREFIX}C1_{i:04d}"
        customer_id = customer_ids[i % len(customer_ids)]

        operations = [
            (
                "MongoDB",
                lambda oid=order_id, cid=customer_id:
                    purchase_mongodb(oid, cid)
            ),
            (
                "CockroachDB",
                lambda oid=order_id, cid=customer_id:
                    purchase_cockroachdb(oid, cid)
            )
        ]

        # Alternate execution order to reduce order bias.
        if i % 2 == 1:
            operations.reverse()

        for database, operation in operations:

            result = measure_transaction(
                database,
                "C1 - Successful Purchase",
                operation
            )

            if result["result"] is not True:
                raise RuntimeError(
                    f"{database} purchase did not succeed."
                )

            raw_results.append(result)

    # Verify all measured orders.
    for i in range(MEASURED_OPERATIONS):

        order_id = f"{TEST_PREFIX}C1_{i:04d}"

        if not verify_purchase_mongodb(order_id):
            raise RuntimeError("MongoDB C1 verification failed.")

        if not verify_purchase_cockroachdb(order_id):
            raise RuntimeError("CockroachDB C1 verification failed.")

    expected_stock = initial_stock - MEASURED_OPERATIONS
    mongo_stock = get_mongodb_stock()
    sql_stock = get_cockroach_stock()

    if mongo_stock != expected_stock or sql_stock != expected_stock:
        raise RuntimeError("C1 inventory verification failed.")

    print("MongoDB C1 verification: PASSED")
    print("CockroachDB C1 verification: PASSED")
    print("Final stock after C1:", expected_stock)


# ============================================================
# 8. C2 - FAILED PURCHASE AND ROLLBACK
# ============================================================

def run_rollback_test():

    print_section("C2 - FAILED TRANSACTION AND ROLLBACK")

    stock_before = verify_matching_stock()

    order_id = f"{TEST_PREFIX}C2_ROLLBACK"
    customer_id = customer_ids[0]

    print("\nTesting MongoDB rollback...")

    mongo_result = purchase_mongodb(
        order_id,
        customer_id,
        force_failure=True
    )

    mongo_stock_after = get_mongodb_stock()

    mongo_rollback_passed = (
        mongo_result == "ROLLED_BACK"
        and verify_no_purchase_mongodb(order_id)
        and mongo_stock_after == stock_before
    )

    print(
        "MongoDB rollback:",
        "PASSED" if mongo_rollback_passed else "FAILED"
    )

    print("\nTesting CockroachDB rollback...")

    sql_result = purchase_cockroachdb(
        order_id,
        customer_id,
        force_failure=True
    )

    sql_stock_after = get_cockroach_stock()

    sql_rollback_passed = (
        sql_result == "ROLLED_BACK"
        and verify_no_purchase_cockroachdb(order_id)
        and sql_stock_after == stock_before
    )

    print(
        "CockroachDB rollback:",
        "PASSED" if sql_rollback_passed else "FAILED"
    )

    if not mongo_rollback_passed or not sql_rollback_passed:
        raise RuntimeError("Rollback verification failed.")

    if mongo_stock_after != sql_stock_after:
        raise RuntimeError("Inventory mismatch after rollback.")

    print("\nC2 rollback verification: PASSED")
    print("Inventory unchanged:", stock_before)



# ============================================================
# 9. C3 - CONCURRENT PURCHASE TEST
# ============================================================

def concurrent_mongo_purchase(index, barrier):

    order_id = f"{TEST_PREFIX}C3_{index:03d}"
    customer_id = customer_ids[index]

    barrier.wait()

    start = time.perf_counter()

    result = purchase_mongodb(order_id, customer_id)

    elapsed = (time.perf_counter() - start) * 1000

    return {
        "database": "MongoDB",
        "order_id": order_id,
        "success": result is True,
        "response_time_ms": round(elapsed, 6)
    }


def concurrent_sql_purchase(index, barrier):

    order_id = f"{TEST_PREFIX}C3_{index:03d}"
    customer_id = customer_ids[index]

    barrier.wait()

    start = time.perf_counter()

    result = purchase_cockroachdb(order_id, customer_id)

    elapsed = (time.perf_counter() - start) * 1000

    return {
        "database": "CockroachDB",
        "order_id": order_id,
        "success": result is True,
        "response_time_ms": round(elapsed, 6)
    }


def run_concurrency_test():

    print_section("C3 - CONCURRENT PURCHASE TEST")

    # Start both databases with exactly 10 available units.
    mongo_db.inventory.update_one(
        {"product_id": TEST_PRODUCT_ID},
        {"$set": {"stock_quantity": CONCURRENT_INITIAL_STOCK}}
    )

    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE inventory
                SET stock_quantity = %s,
                    updated_at = %s
                WHERE product_id = %s
                """,
                (
                    CONCURRENT_INITIAL_STOCK,
                    now_utc(),
                    TEST_PRODUCT_ID
                )
            )

            if cursor.rowcount != 1:
                raise RuntimeError("Could not reset SQL test stock.")

    print("Initial stock:", CONCURRENT_INITIAL_STOCK)
    print("Concurrent purchase attempts:", CONCURRENT_REQUESTS)

    # Synchronize all 40 workers so both databases
    # begin receiving concurrent requests together.
    barrier = threading.Barrier(CONCURRENT_REQUESTS * 2)

    mongo_results = []
    sql_results = []

    print("\nLaunching concurrent requests...")

    with ThreadPoolExecutor(
        max_workers=CONCURRENT_REQUESTS * 2
    ) as executor:

        futures = []

        for i in range(CONCURRENT_REQUESTS):
            futures.append(
                executor.submit(
                    concurrent_mongo_purchase,
                    i,
                    barrier
                )
            )

        for i in range(CONCURRENT_REQUESTS):
            futures.append(
                executor.submit(
                    concurrent_sql_purchase,
                    i,
                    barrier
                )
            )

        for future in as_completed(futures):
            result = future.result()

            raw_results.append({
                "database": result["database"],
                "test": "C3 - Concurrent Purchase",
                "response_time_ms": result["response_time_ms"],
                "result": result["success"]
            })

            if result["database"] == "MongoDB":
                mongo_results.append(result)
            else:
                sql_results.append(result)

    # Count successful and rejected purchases.
    mongo_success = sum(r["success"] for r in mongo_results)
    sql_success = sum(r["success"] for r in sql_results)

    mongo_rejected = CONCURRENT_REQUESTS - mongo_success
    sql_rejected = CONCURRENT_REQUESTS - sql_success

    # Verify final stock.
    mongo_stock = get_mongodb_stock()
    sql_stock = get_cockroach_stock()

    print("\nMongoDB:")
    print("Successful purchases:", mongo_success)
    print("Rejected purchases:", mongo_rejected)
    print("Final stock:", mongo_stock)

    print("\nCockroachDB:")
    print("Successful purchases:", sql_success)
    print("Rejected purchases:", sql_rejected)
    print("Final stock:", sql_stock)

    # Verify the expected outcome.
    if mongo_success != CONCURRENT_INITIAL_STOCK:
        raise RuntimeError("MongoDB successful purchase count incorrect.")

    if sql_success != CONCURRENT_INITIAL_STOCK:
        raise RuntimeError("CockroachDB successful purchase count incorrect.")

    if mongo_stock != 0 or sql_stock != 0:
        raise RuntimeError("Concurrent inventory verification failed.")

    if mongo_rejected != CONCURRENT_REQUESTS - CONCURRENT_INITIAL_STOCK:
        raise RuntimeError("MongoDB rejection count incorrect.")

    if sql_rejected != CONCURRENT_REQUESTS - CONCURRENT_INITIAL_STOCK:
        raise RuntimeError("CockroachDB rejection count incorrect.")

    # Verify all successful orders exist.
    for result in mongo_results:
        if result["success"]:
            if not verify_purchase_mongodb(result["order_id"]):
                raise RuntimeError("MongoDB concurrent order missing.")

    for result in sql_results:
        if result["success"]:
            if not verify_purchase_cockroachdb(result["order_id"]):
                raise RuntimeError("CockroachDB concurrent order missing.")

    print("\nC3 concurrency verification: PASSED")



# ============================================================
# 10. CLEANUP TEMPORARY DATA
# ============================================================

def cleanup_test_data():

    print_section("CLEANING UP TEMPORARY DATA")

    order_prefix = f"{TEST_PREFIX}"

    # MongoDB: order items are embedded.
    mongo_db.orders.delete_many({
        "order_id": {"$regex": f"^{order_prefix}"}
    })

    mongo_db.inventory.delete_one({
        "product_id": TEST_PRODUCT_ID
    })

    mongo_db.products.delete_one({
        "product_id": TEST_PRODUCT_ID
    })

    mongo_db.customers.delete_many({
        "customer_id": {"$in": customer_ids}
    })

    # CockroachDB: delete child records before parent records.
    with psycopg.connect(SQL_DSN) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM order_items
                WHERE LEFT(order_id, %s) = %s
                """,
                (len(order_prefix), order_prefix)
            )

            cursor.execute(
                """
                DELETE FROM orders
                WHERE LEFT(order_id, %s) = %s
                """,
                (len(order_prefix), order_prefix)
            )

            cursor.execute(
                "DELETE FROM inventory WHERE product_id = %s",
                (TEST_PRODUCT_ID,)
            )

            cursor.execute(
                "DELETE FROM products WHERE product_id = %s",
                (TEST_PRODUCT_ID,)
            )

            cursor.execute(
                """
                DELETE FROM customers
                WHERE customer_id = ANY(%s)
                """,
                (customer_ids,)
            )

    print("Temporary orders and order items removed.")
    print("Temporary inventory and product removed.")
    print("Temporary customers removed.")


# ============================================================
# 11. CALCULATE TRANSACTION SUMMARY
# ============================================================

def calculate_summary():

    grouped = {}

    for result in raw_results:

        key = (
            result["database"],
            result["test"]
        )

        grouped.setdefault(key, []).append(result)

    summaries = []

    for (database, test_name), records in grouped.items():

        successful = [
            r["response_time_ms"]
            for r in records
            if r["result"] is True
        ]

        rejected = len(records) - len(successful)

        values = sorted(
            r["response_time_ms"]
            for r in records
        )

        p95_position = math.ceil(0.95 * len(values)) - 1

        summaries.append({
            "database": database,
            "test": test_name,
            "operations": len(records),
            "successful": len(successful),
            "rejected": rejected,
            "average_ms": round(statistics.mean(values), 6),
            "median_ms": round(statistics.median(values), 6),
            "p95_ms": round(values[p95_position], 6),
            "min_ms": round(min(values), 6),
            "max_ms": round(max(values), 6)
        })

    return summaries


# ============================================================
# 12. SAVE RESULTS
# ============================================================

def save_results():

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    raw_path = RESULTS_DIR / "transaction_benchmark_raw.csv"
    summary_path = RESULTS_DIR / "transaction_benchmark_summary.csv"

    summaries = calculate_summary()

    with open(raw_path, "w", newline="", encoding="utf-8") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "database",
                "test",
                "response_time_ms",
                "result"
            ]
        )

        writer.writeheader()
        writer.writerows(raw_results)

    with open(summary_path, "w", newline="", encoding="utf-8") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "database",
                "test",
                "operations",
                "successful",
                "rejected",
                "average_ms",
                "median_ms",
                "p95_ms",
                "min_ms",
                "max_ms"
            ]
        )

        writer.writeheader()
        writer.writerows(summaries)

    print_section("TRANSACTION PERFORMANCE SUMMARY")

    for result in summaries:

        print(f"\n{result['database']}")
        print(f"Test: {result['test']}")
        print(f"Operations: {result['operations']}")
        print(f"Successful: {result['successful']}")
        print(f"Rejected: {result['rejected']}")
        print(f"Average latency: {result['average_ms']} ms")
        print(f"Median latency: {result['median_ms']} ms")
        print(f"P95 latency: {result['p95_ms']} ms")

    print("\nRaw results:", raw_path.resolve())
    print("Summary results:", summary_path.resolve())


# ============================================================
# 13. MAIN EXECUTION
# ============================================================


def main():

    try:

        mongo_client.admin.command("ping")

        with psycopg.connect(SQL_DSN) as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()

        print("\nMongoDB connection: SUCCESS")
        print("CockroachDB connection: SUCCESS")

        prepare_test_data()

        run_successful_purchase_test()

        run_rollback_test()

        run_concurrency_test()

        save_results()

        print_section("ALL TRANSACTION TESTS COMPLETED")

    finally:

        try:
            if cleanup_allowed:
                cleanup_test_data()
        finally:
            mongo_client.close()
            sql_pool.close()


if __name__ == "__main__":
    main()
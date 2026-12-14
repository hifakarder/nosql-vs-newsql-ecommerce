
from pymongo import MongoClient
from decimal import Decimal
from bson.decimal128 import Decimal128
from datetime import datetime, timezone
import psycopg


# ============================================================
# DATABASE CONNECTION SETTINGS
# ============================================================

MONGO_URI = "mongodb://localhost:27017"
MONGO_DATABASE = "ecommerce_db"

COCKROACH_URI = (
    "postgresql://root@localhost:26257/"
    "ecommerce_db?sslmode=disable"
)


# ============================================================
# NORMALIZATION FUNCTIONS
# ============================================================

def normalize_value(value):

    # Convert MongoDB Decimal128 into Python Decimal.
    if isinstance(value, Decimal128):
        return value.to_decimal()

    # Normalize datetime values to UTC and millisecond precision.
    if isinstance(value, datetime):

        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)

        value = value.astimezone(timezone.utc)

        # MongoDB BSON Date stores timestamps to millisecond precision.
        value = value.replace(
            microsecond=(value.microsecond // 1000) * 1000
        )

        return value

    return value


def normalize_decimal(value):

    if isinstance(value, Decimal128):
        return value.to_decimal()

    if isinstance(value, Decimal):
        return value

    return Decimal(str(value))


# ============================================================
# DATA COMPARISON FUNCTION
# ============================================================

def compare_records(name, mongo_records, sql_records):

    print()
    print(name)
    print("---------------------------------------------")

    mongo_dict = {
        record[0]: record[1:]
        for record in mongo_records
    }

    sql_dict = {
        record[0]: record[1:]
        for record in sql_records
    }

    mongo_keys = set(mongo_dict.keys())
    sql_keys = set(sql_dict.keys())

    missing_in_sql = mongo_keys - sql_keys
    missing_in_mongo = sql_keys - mongo_keys

    common_keys = mongo_keys & sql_keys

    different_records = []

    for key in common_keys:

        mongo_values = tuple(
            normalize_value(value)
            for value in mongo_dict[key]
        )

        sql_values = tuple(
            normalize_value(value)
            for value in sql_dict[key]
        )

        if mongo_values != sql_values:
            different_records.append(key)

    print(f"MongoDB records:       {len(mongo_records):,}")
    print(f"CockroachDB records:   {len(sql_records):,}")
    print(f"Missing in CockroachDB: {len(missing_in_sql):,}")
    print(f"Missing in MongoDB:     {len(missing_in_mongo):,}")
    print(f"Different records:      {len(different_records):,}")

    if missing_in_sql:
        print("Examples missing in CockroachDB:", list(missing_in_sql)[:5])

    if missing_in_mongo:
        print("Examples missing in MongoDB:", list(missing_in_mongo)[:5])

    if different_records:
        print("Example different records:", different_records[:5])

    if (
        len(missing_in_sql) == 0
        and len(missing_in_mongo) == 0
        and len(different_records) == 0
    ):
        print("RESULT: MATCH")
        return True

    else:
        print("RESULT: MISMATCH")
        return False


# ============================================================
# MAIN VERIFICATION
# ============================================================

def main():

    print("=" * 55)
    print("E-COMMERCE DATA CORRECTNESS VERIFICATION")
    print("=" * 55)

    all_results = []

    # --------------------------------------------------------
    # CONNECT TO BOTH DATABASES
    # --------------------------------------------------------

    mongo_client = None
    sql_connection = None

    try:

        mongo_client = MongoClient(
            MONGO_URI,
            tz_aware=True,
            serverSelectionTimeoutMS=5000
        )

        mongo_client.admin.command("ping")

        mongo_db = mongo_client[MONGO_DATABASE]

        sql_connection = psycopg.connect(
            COCKROACH_URI,
            connect_timeout=5
        )

        print()
        print("Both database connections successful.")

        # ----------------------------------------------------
        # CUSTOMERS
        # ----------------------------------------------------

        mongo_customers = []

        for customer in mongo_db.customers.find(
            {},
            {
                "_id": 0,
                "customer_id": 1,
                "customer_name": 1,
                "email": 1,
                "city": 1,
                "created_at": 1
            }
        ):

            mongo_customers.append(
                (
                    customer["customer_id"],
                    customer["customer_name"],
                    customer["email"],
                    customer["city"],
                    normalize_value(customer["created_at"])
                )
            )

        with sql_connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    customer_id,
                    customer_name,
                    email,
                    city,
                    created_at
                FROM customers
            """)

            sql_customers = cursor.fetchall()

        all_results.append(
            compare_records(
                "CUSTOMERS",
                mongo_customers,
                sql_customers
            )
        )

        # ----------------------------------------------------
        # PRODUCTS
        # ----------------------------------------------------

        mongo_products = []

        for product in mongo_db.products.find(
            {},
            {
                "_id": 0,
                "product_id": 1,
                "product_name": 1,
                "category": 1,
                "price": 1,
                "created_at": 1
            }
        ):

            mongo_products.append(
                (
                    product["product_id"],
                    product["product_name"],
                    product["category"],
                    normalize_decimal(product["price"]),
                    normalize_value(product["created_at"])
                )
            )

        with sql_connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    product_id,
                    product_name,
                    category,
                    price,
                    created_at
                FROM products
            """)

            sql_products = cursor.fetchall()

        all_results.append(
            compare_records(
                "PRODUCTS",
                mongo_products,
                sql_products
            )
        )

        # ----------------------------------------------------
        # INVENTORY
        # ----------------------------------------------------

        mongo_inventory = []

        for item in mongo_db.inventory.find(
            {},
            {
                "_id": 0,
                "product_id": 1,
                "stock_quantity": 1,
                "updated_at": 1
            }
        ):

            mongo_inventory.append(
                (
                    item["product_id"],
                    item["stock_quantity"],
                    normalize_value(item["updated_at"])
                )
            )

        with sql_connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    product_id,
                    stock_quantity,
                    updated_at
                FROM inventory
            """)

            sql_inventory = cursor.fetchall()

        all_results.append(
            compare_records(
                "INVENTORY",
                mongo_inventory,
                sql_inventory
            )
        )

        # ----------------------------------------------------
        # ORDERS
        # ----------------------------------------------------

        mongo_orders = []

        for order in mongo_db.orders.find(
            {},
            {
                "_id": 0,
                "order_id": 1,
                "customer_id": 1,
                "total_amount": 1,
                "status": 1,
                "created_at": 1
            }
        ):

            mongo_orders.append(
                (
                    order["order_id"],
                    order["customer_id"],
                    normalize_decimal(order["total_amount"]),
                    order["status"],
                    normalize_value(order["created_at"])
                )
            )

        with sql_connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    order_id,
                    customer_id,
                    total_amount,
                    status,
                    created_at
                FROM orders
            """)

            sql_orders = cursor.fetchall()

        all_results.append(
            compare_records(
                "ORDERS",
                mongo_orders,
                sql_orders
            )
        )

        # ----------------------------------------------------
        # ORDER ITEMS
        # ----------------------------------------------------
        # IMPORTANT:
        # Each order contains multiple items.
        # Therefore, order_id alone is NOT a unique key.
        #
        # We use the composite key:
        # (order_id, product_id)
        #
        # MongoDB stores items inside order documents.
        # CockroachDB stores them in a separate table.
        # ----------------------------------------------------

        mongo_order_items = []

        for order in mongo_db.orders.find(
            {},
            {
                "_id": 0,
                "order_id": 1,
                "items": 1
            }
        ):

            for item in order["items"]:

                mongo_order_items.append(
                    (
                        (
                            order["order_id"],
                            item["product_id"]
                        ),
                        item["quantity"],
                        normalize_decimal(item["unit_price"])
                    )
                )

        with sql_connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    order_id,
                    product_id,
                    quantity,
                    unit_price
                FROM order_items
            """)

            sql_rows = cursor.fetchall()

        sql_order_items = [

            (
                (item[0], item[1]),
                item[2],
                normalize_decimal(item[3])
            )

            for item in sql_rows
        ]

        all_results.append(
            compare_records(
                "ORDER ITEMS",
                mongo_order_items,
                sql_order_items
            )
        )

        # ----------------------------------------------------
        # FINAL RESULT
        # ----------------------------------------------------

        print()
        print("=" * 55)

        if all(all_results):

            print("FINAL RESULT: ALL DATA MATCHES")
            print("All five dataset comparisons passed.")

        else:

            print("FINAL RESULT: DATA MISMATCH DETECTED")
            print("Please inspect the failed checks.")

        print("=" * 55)

    except Exception as error:

        print()
        print("VERIFICATION ERROR")
        print("---------------------------------------------")
        print(type(error).__name__ + ":", error)

    finally:

        if sql_connection is not None:
            sql_connection.close()

        if mongo_client is not None:
            mongo_client.close()


# ============================================================
# PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()

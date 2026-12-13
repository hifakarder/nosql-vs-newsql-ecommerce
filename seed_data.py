
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from faker import Faker
from bson.decimal128 import Decimal128
from pymongo import MongoClient
import psycopg


# ============================================================
# 1. CONFIGURATION
# ============================================================

MONGO_URI = "mongodb://localhost:27017"
MONGO_DATABASE = "ecommerce_db"

COCKROACH_URI = (
    "postgresql://root@localhost:26257/"
    "ecommerce_db?sslmode=disable"
)

NUM_CUSTOMERS = 1000
NUM_PRODUCTS = 500
NUM_ORDERS = 2000
ITEMS_PER_ORDER = 3

RANDOM_SEED = 42

fake = Faker()
Faker.seed(RANDOM_SEED)
random.seed(RANDOM_SEED)

BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)

CATEGORIES = [
    "Electronics",
    "Clothing",
    "Books",
    "Home & Kitchen",
    "Sports",
    "Beauty",
    "Toys",
    "Accessories"
]


# ============================================================
# 2. GENERATE CUSTOMERS
# ============================================================

def generate_customers():

    customers = []

    for i in range(1, NUM_CUSTOMERS + 1):

        customer = {
            "customer_id": f"CUS{i:05d}",
            "customer_name": fake.name(),
            "email": f"customer{i:05d}@example.com",
            "city": fake.city(),
            "created_at": BASE_TIME + timedelta(days=i)
        }

        customers.append(customer)

    return customers


# ============================================================
# 3. GENERATE PRODUCTS
# ============================================================

def generate_products():

    products = []

    for i in range(1, NUM_PRODUCTS + 1):

        product = {
            "product_id": f"PRD{i:05d}",
            "product_name": fake.catch_phrase(),
            "category": random.choice(CATEGORIES),
            "price": Decimal(
                str(random.randint(500, 50000) / 100)
            ).quantize(Decimal("0.01")),
            "created_at": BASE_TIME + timedelta(days=i)
        }

        products.append(product)

    return products


# ============================================================
# 4. GENERATE INVENTORY
# ============================================================

def generate_inventory():

    inventory = []

    for i in range(1, NUM_PRODUCTS + 1):

        record = {
            "product_id": f"PRD{i:05d}",
            "stock_quantity": random.randint(500, 1000),
            "updated_at": BASE_TIME
        }

        inventory.append(record)

    return inventory


# ============================================================
# 5. GENERATE ORDERS AND ORDER ITEMS
# ============================================================

def generate_orders(products, customers):

    orders = []
    all_order_items = []

    for i in range(1, NUM_ORDERS + 1):

        order_id = f"ORD{i:06d}"

        customer = random.choice(customers)

        # Select three different products for each order.
        selected_products = random.sample(
            products,
            ITEMS_PER_ORDER
        )

        items = []
        order_total = Decimal("0.00")

        for product in selected_products:

            quantity = random.randint(1, 3)
            unit_price = product["price"]

            subtotal = unit_price * quantity

            item = {
                "order_id": order_id,
                "product_id": product["product_id"],
                "quantity": quantity,
                "unit_price": unit_price
            }

            items.append(item)
            all_order_items.append(item)

            order_total += subtotal

        order = {
            "order_id": order_id,
            "customer_id": customer["customer_id"],
            "total_amount": order_total.quantize(
                Decimal("0.01")
            ),
            "status": "completed",
            "created_at": BASE_TIME + timedelta(
                minutes=i
            ),
            "items": items
        }

        orders.append(order)

    return orders, all_order_items


# ============================================================
# 6. CHECK DATABASES ARE EMPTY
# ============================================================

def check_databases_empty(mongo_db, sql_connection):

    print("\nChecking existing database records...")

    mongo_collections = [
        "customers",
        "products",
        "inventory",
        "orders"
    ]

    sql_tables = [
        "customers",
        "products",
        "inventory",
        "orders",
        "order_items"
    ]

    # Check MongoDB
    for collection_name in mongo_collections:

        count = mongo_db[collection_name].count_documents({})

        if count > 0:
            raise RuntimeError(
                f"MongoDB collection '{collection_name}' "
                f"already contains {count} records. "
                "No data was inserted."
            )

    # Check CockroachDB
    with sql_connection.cursor() as cursor:

        for table_name in sql_tables:

            cursor.execute(
                f"SELECT COUNT(*) FROM {table_name}"
            )

            count = cursor.fetchone()[0]

            if count > 0:
                raise RuntimeError(
                    f"CockroachDB table '{table_name}' "
                    f"already contains {count} records. "
                    "No data was inserted."
                )

    print("Both databases are empty. Safe to proceed.")


# ============================================================
# 7. INSERT DATA INTO MONGODB
# ============================================================

def insert_mongodb(
    mongo_db,
    customers,
    products,
    inventory,
    orders
):

    print("\nInserting data into MongoDB...")

    # Convert Decimal values into BSON Decimal128.
    mongo_products = []

    for product in products:

        document = product.copy()

        document["price"] = Decimal128(
            document["price"]
        )

        mongo_products.append(document)

    mongo_inventory = inventory

    mongo_orders = []

    for order in orders:

        document = order.copy()

        document["total_amount"] = Decimal128(
            document["total_amount"]
        )

        document["items"] = []

        for item in order["items"]:

            mongo_item = item.copy()

            mongo_item["unit_price"] = Decimal128(
                mongo_item["unit_price"]
            )

            document["items"].append(mongo_item)

        mongo_orders.append(document)

    # Insert the four collections.
    mongo_db.customers.insert_many(customers)

    mongo_db.products.insert_many(mongo_products)

    mongo_db.inventory.insert_many(mongo_inventory)

    mongo_db.orders.insert_many(mongo_orders)

    # Create indexes for important lookup operations.
    mongo_db.customers.create_index(
        "customer_id",
        unique=True
    )

    mongo_db.customers.create_index(
        "email",
        unique=True
    )

    mongo_db.products.create_index(
        "product_id",
        unique=True
    )

    mongo_db.products.create_index(
        "category"
    )

    mongo_db.inventory.create_index(
        "product_id",
        unique=True
    )

    mongo_db.orders.create_index(
        "order_id",
        unique=True
    )

    mongo_db.orders.create_index([
        ("customer_id", 1),
        ("created_at", -1)
    ])

    print("MongoDB insertion completed.")


# ============================================================
# 8. INSERT DATA INTO COCKROACHDB
# ============================================================

def insert_cockroachdb(
    connection,
    customers,
    products,
    inventory,
    orders,
    order_items
):

    print("\nInserting data into CockroachDB...")

    with connection.cursor() as cursor:

        # Customers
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
                    c["customer_id"],
                    c["customer_name"],
                    c["email"],
                    c["city"],
                    c["created_at"]
                )
                for c in customers
            ]
        )

        # Products
        cursor.executemany(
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
            [
                (
                    p["product_id"],
                    p["product_name"],
                    p["category"],
                    p["price"],
                    p["created_at"]
                )
                for p in products
            ]
        )

        # Inventory
        cursor.executemany(
            """
            INSERT INTO inventory (
                product_id,
                stock_quantity,
                updated_at
            )
            VALUES (%s, %s, %s)
            """,
            [
                (
                    inv["product_id"],
                    inv["stock_quantity"],
                    inv["updated_at"]
                )
                for inv in inventory
            ]
        )

        # Orders
        cursor.executemany(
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
            [
                (
                    o["order_id"],
                    o["customer_id"],
                    o["total_amount"],
                    o["status"],
                    o["created_at"]
                )
                for o in orders
            ]
        )

        # Order items
        cursor.executemany(
            """
            INSERT INTO order_items (
                order_id,
                product_id,
                quantity,
                unit_price
            )
            VALUES (%s, %s, %s, %s)
            """,
            [
                (
                    item["order_id"],
                    item["product_id"],
                    item["quantity"],
                    item["unit_price"]
                )
                for item in order_items
            ]
        )

        # Additional lookup indexes.
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_products_category
            ON products(category)
            """
        )

        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_orders_customer_created
            ON orders(customer_id, created_at)
            """
        )

        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_order_items_product
            ON order_items(product_id)
            """
        )

    connection.commit()

    print("CockroachDB insertion completed.")


# ============================================================
# 9. VERIFY RECORD COUNTS
# ============================================================

def verify_results(mongo_db, sql_connection):

    print("\n" + "=" * 55)
    print("DATABASE RECORD COUNT VERIFICATION")
    print("=" * 55)

    collections = [
        "customers",
        "products",
        "inventory",
        "orders"
    ]

    tables = [
        "customers",
        "products",
        "inventory",
        "orders",
        "order_items"
    ]

    print("\nMONGODB:")

    mongo_counts = {}

    for name in collections:

        count = mongo_db[name].count_documents({})

        mongo_counts[name] = count

        print(f"{name:15} : {count:,}")

    print("\nCOCKROACHDB:")

    sql_counts = {}

    with sql_connection.cursor() as cursor:

        for name in tables:

            cursor.execute(
                f"SELECT COUNT(*) FROM {name}"
            )

            count = cursor.fetchone()[0]

            sql_counts[name] = count

            print(f"{name:15} : {count:,}")

    # Check that the shared entities have matching counts.
    print("\nCOUNT COMPARISON:")

    matching = True

    for name in collections:

        sql_count = sql_counts[name]

        mongo_count = mongo_counts[name]

        status = (
            "MATCH"
            if sql_count == mongo_count
            else "MISMATCH"
        )

        if sql_count != mongo_count:
            matching = False

        print(
            f"{name:15} : MongoDB={mongo_count:,}, "
            f"CockroachDB={sql_count:,} [{status}]"
        )

    if matching:
        print("\nSUCCESS: All shared entity counts match.")
    else:
        print("\nWARNING: Some record counts do not match.")

    print("=" * 55)


# ============================================================
# 10. MAIN PROGRAM
# ============================================================

def main():

    print("=" * 55)
    print("E-COMMERCE DATABASE DATA GENERATOR")
    print("=" * 55)

    mongo_client = None
    sql_connection = None

    try:

        # Connect to both databases.
        print("\nConnecting to databases...")

        mongo_client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=5000
        )

        mongo_client.admin.command("ping")

        mongo_db = mongo_client[MONGO_DATABASE]

        sql_connection = psycopg.connect(
            COCKROACH_URI,
            connect_timeout=5
        )

        print("MongoDB: SUCCESS")
        print("CockroachDB: SUCCESS")

        # Ensure existing data will not be overwritten.
        check_databases_empty(
            mongo_db,
            sql_connection
        )

        # Generate the shared dataset once.
        print("\nGenerating e-commerce data...")

        customers = generate_customers()

        products = generate_products()

        inventory = generate_inventory()

        orders, order_items = generate_orders(
            products,
            customers
        )

        print(f"Customers generated: {len(customers):,}")
        print(f"Products generated: {len(products):,}")
        print(f"Inventory generated: {len(inventory):,}")
        print(f"Orders generated: {len(orders):,}")
        print(f"Order items generated: {len(order_items):,}")

        # Insert into both databases.
        insert_mongodb(
            mongo_db,
            customers,
            products,
            inventory,
            orders
        )

        insert_cockroachdb(
            sql_connection,
            customers,
            products,
            inventory,
            orders,
            order_items
        )

        # Verify both databases.
        verify_results(
            mongo_db,
            sql_connection
        )

        print("\nDATA GENERATION COMPLETED SUCCESSFULLY.")

    except Exception as error:

        print("\nERROR OCCURRED:")
        print(error)

        print(
            "\nCheck both database servers and their "
            "connections before trying again."
        )

        raise

    finally:

        if mongo_client is not None:
            mongo_client.close()

        if sql_connection is not None:
            sql_connection.close()


if __name__ == "__main__":
    main()

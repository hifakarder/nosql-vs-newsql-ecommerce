
from pymongo import MongoClient
import psycopg

# Test MongoDB connection
print("Testing MongoDB...")

try:
    mongo_client = MongoClient(
        "mongodb://localhost:27017/?replicaSet=rs0",
        serverSelectionTimeoutMS=5000
    )

    mongo_client.admin.command("ping")
    print("MongoDB connection: SUCCESS")

    mongo_client.close()

except Exception as error:
    print("MongoDB connection: FAILED")
    print(error)


# Test CockroachDB connection
print("\nTesting CockroachDB...")

try:
    with psycopg.connect(
        "postgresql://root@localhost:26257/defaultdb?sslmode=disable",
        connect_timeout=5
    ) as connection:

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()

        print("CockroachDB connection: SUCCESS")
        print("Test query result:", result)

except Exception as error:
    print("CockroachDB connection: FAILED")
    print(error)

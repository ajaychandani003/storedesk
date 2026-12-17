
import sqlite3
import json
import random

from pathlib import Path
from datetime import datetime, timedelta, timezone


# --------------------------------------------------
# Configuration
# --------------------------------------------------

DB_PATH = Path(__file__).resolve().parent / "store.db"

random.seed(42)

ORDER_STATUSES = [
    "placed",
    "shipped",
    "delivered",
    "returned"
]


# --------------------------------------------------
# Sample Products (20)
# --------------------------------------------------

PRODUCTS = [
    ("Wireless Mouse", "Electronics", 25.99, False),
    ("Mechanical Keyboard", "Electronics", 89.99, False),
    ("USB-C Hub", "Electronics", 39.99, False),
    ("Laptop Stand", "Accessories", 45.00, False),
    ("Bluetooth Headphones", "Electronics", 79.99, False),
    ("Smart Watch", "Electronics", 149.99, False),
    ("Webcam HD", "Electronics", 59.99, False),
    ("Gaming Mouse Pad", "Accessories", 19.99, True),
    ("Office Chair", "Furniture", 199.99, False),
    ("Standing Desk", "Furniture", 349.99, False),
    ("Desk Lamp", "Furniture", 29.99, False),
    ("Water Bottle", "Lifestyle", 15.99, True),
    ("Travel Backpack", "Lifestyle", 49.99, False),
    ("Running Shoes", "Fashion", 89.99, False),
    ("Cotton T-Shirt", "Fashion", 19.99, True),
    ("Denim Jeans", "Fashion", 59.99, False),
    ("Coffee Maker", "Home Appliances", 99.99, False),
    ("Air Fryer", "Home Appliances", 129.99, False),
    ("Yoga Mat", "Fitness", 24.99, True),
    ("Resistance Bands", "Fitness", 14.99, False),
]


# --------------------------------------------------
# Sample Customers (50)
# --------------------------------------------------

FIRST_NAMES = [
    "John", "Emma", "Michael", "Sophia", "David",
    "Olivia", "James", "Ava", "Robert", "Isabella",
    "William", "Mia", "Daniel", "Charlotte", "Joseph",
    "Amelia", "Thomas", "Harper", "Charles", "Evelyn",
    "Ajay", "Rahul", "Priya", "Neha", "Arjun",
    "Rohan", "Ananya", "Vikram", "Sneha", "Karan"
]

LAST_NAMES = [
    "Smith", "Johnson", "Brown", "Taylor", "Wilson",
    "Anderson", "Thomas", "Martin", "Lee", "Clark",
    "Sharma", "Patel", "Verma", "Gupta", "Mehta",
    "Singh", "Kumar", "Joshi", "Malhotra", "Reddy"
]


# --------------------------------------------------
# Database Connection
# --------------------------------------------------

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# --------------------------------------------------
# Create Tables
# --------------------------------------------------

def create_tables(conn):

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL CHECK(price >= 0),
            final_sale INTEGER NOT NULL DEFAULT 0
                CHECK(final_sale IN (0, 1))
        );

        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN ('placed', 'shipped', 'delivered', 'returned')
            ),
            created_at TEXT NOT NULL,
            delivered_at TEXT,
            items_json TEXT NOT NULL,
            FOREIGN KEY (customer_id)
                REFERENCES customers(id)
        );

        CREATE INDEX IF NOT EXISTS idx_orders_customer_id
        ON orders(customer_id);

        CREATE INDEX IF NOT EXISTS idx_orders_status
        ON orders(status);
    """)

    conn.commit()


# --------------------------------------------------
# Insert Products
# --------------------------------------------------

def seed_products(conn):

    for product_id, product in enumerate(PRODUCTS, start=1):

        name, category, price, final_sale = product

        conn.execute("""
            INSERT OR IGNORE INTO products
            (id, name, category, price, final_sale)
            VALUES (?, ?, ?, ?, ?)
        """, (
            product_id,
            name,
            category,
            price,
            int(final_sale)
        ))

    conn.commit()


# --------------------------------------------------
# Insert Customers
# --------------------------------------------------

def seed_customers(conn):

    for customer_id in range(1, 51):

        first_name = FIRST_NAMES[(customer_id - 1) % len(FIRST_NAMES)]

        last_name = LAST_NAMES[
            ((customer_id - 1) // len(FIRST_NAMES)) % len(LAST_NAMES)
        ]

        name = f"{first_name} {last_name}"
        email = f"customer{customer_id}@example.com"

        conn.execute("""
            INSERT OR IGNORE INTO customers
            (id, name, email)
            VALUES (?, ?, ?)
        """, (
            customer_id,
            name,
            email
        ))

    conn.commit()


# --------------------------------------------------
# Generate Order Items
# --------------------------------------------------

def generate_order_items(products):

    number_of_items = random.randint(1, 4)

    selected_products = random.sample(
        products,
        number_of_items
    )

    items = []

    for product in selected_products:

        items.append({
            "product_id": product["id"],
            "name": product["name"],
            "quantity": random.randint(1, 3),
            "unit_price": product["price"]
        })

    return items


# --------------------------------------------------
# Insert Orders (100)
# --------------------------------------------------


def seed_orders(conn):

    products = conn.execute("""
        SELECT id, name, price
        FROM products
        ORDER BY id
    """).fetchall()

    statuses = (
        ["placed"] * 25 +
        ["shipped"] * 25 +
        ["delivered"] * 25 +
        ["returned"] * 25
    )

    random.shuffle(statuses)

    now = datetime.now(timezone.utc)

    for order_id in range(1, 101):

        customer_id = random.randint(1, 50)

        status = statuses[order_id - 1]

        created_datetime = (
            now - timedelta(days=random.randint(0, 90))
        )

        created_at = created_datetime.isoformat()

        # Generate delivery date only for delivered orders.
        delivered_at = None

        if status == "delivered":
            delivery_datetime = (
                created_datetime + timedelta(days=random.randint(2, 7))
            )

            # Avoid a delivery date in the future.
            if delivery_datetime <= now:
                delivered_at = delivery_datetime.isoformat()

        items = generate_order_items(products)

        items_json = json.dumps(items)

        conn.execute("""
            INSERT OR IGNORE INTO orders
            (id, customer_id, status, created_at, delivered_at, items_json)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            order_id,
            customer_id,
            status,
            created_at,
            delivered_at,
            items_json
        ))

    conn.commit()


# --------------------------------------------------
# Database Summary
# --------------------------------------------------

def show_summary(conn):

    print("\n========== StoreDesk Database ==========")

    for table in ["products", "customers", "orders"]:

        count = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        print(f"{table}: {count} records")

    print("\nOrder Status Distribution:")

    results = conn.execute("""
        SELECT status, COUNT(*) AS total
        FROM orders
        GROUP BY status
        ORDER BY status
    """).fetchall()

    for row in results:
        print(f"{row['status']}: {row['total']}")

    print("\nDatabase location:", DB_PATH)
    print("========================================")


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    print("Starting StoreDesk database seeding...")

    conn = get_connection()

    try:

        create_tables(conn)

        seed_products(conn)
        seed_customers(conn)
        seed_orders(conn)

        show_summary(conn)

        print("\nDatabase seeding completed successfully!")

    except Exception as error:

        conn.rollback()
        print(f"\nDatabase seeding failed: {error}")
        raise

    finally:

        conn.close()


if __name__ == "__main__":
    main()

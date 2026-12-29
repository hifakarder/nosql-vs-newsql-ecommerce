# NoSQL vs NewSQL: E-Commerce Database Comparison

## 1. Project Overview

This project evaluates two database management systems using a simulated e-commerce workload:

- **MongoDB 9.0.9** – a NoSQL document-oriented database.
- **CockroachDB 26.4.2** – a NewSQL distributed SQL database.

The study compares their performance, transaction behaviour, and data integrity using equivalent synthetic e-commerce datasets.

The evaluation focuses on:

- Read query performance.
- Write operation performance.
- Purchase transaction performance.
- Transaction rollback.
- Concurrent purchase handling.
- Data correctness and inventory integrity.

## 2. Research Objectives

1. Design and implement equivalent e-commerce datasets in MongoDB and CockroachDB.
2. Measure and compare read and write operation latency.
3. Evaluate transaction processing and rollback behaviour.
4. Examine inventory integrity under concurrent purchase requests.
5. Identify the strengths and limitations of both systems under the tested workload.

## 3. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.14 |
| NoSQL Database | MongoDB 9.0.9 |
| NewSQL Database | CockroachDB 26.4.2 |
| MongoDB Driver | PyMongo |
| SQL Driver | Psycopg |
| Data Generation | Faker |
| Data Analysis | Pandas |
| Visualization | Matplotlib |
| Notebook Environment | Jupyter Notebook |
| Version Control | Git and GitHub |

## 4. Dataset

A synthetic e-commerce dataset was generated using Python and Faker.

| Entity | Number of Records |
|---|---:|
| Customers | 1,000 |
| Products | 500 |
| Inventory | 500 |
| Orders | 2,000 |
| Order Items | 6,000 |
| **Total Logical Records** | **10,000** |

MongoDB stores order items as embedded documents within order documents, whereas CockroachDB stores order items in a separate relational table.

Both databases contain equivalent logical datasets, although their storage structures differ.

## 5. Database Architecture

### MongoDB

- Database: `ecommerce_db`
- Collections: `customers`, `products`, `inventory`, `orders`
- Order items are embedded within order documents.
- Configured as a single-node replica set (`rs0`) to support multi-document transactions.

### CockroachDB

- Database: `ecommerce_db`
- Tables: `customers`, `products`, `inventory`, `orders`, `order_items`
- Order items are stored separately and linked through relational keys.
- Configured as a local single-node instance.

Both databases were tested locally. CockroachDB's insecure mode was used only for isolated local experimentation and should not be exposed to external networks.

## 6. Project Structure

```text
nosql-vs-newsql-ecommerce/
│
├── README.md
├── .gitignore
├── requirements.txt
├── seed_data.py
├── test_connections.py
├── verify_data.py
│
├── notebooks/
│   ├── 01_Database_Setup_and_Data_Verification.ipynb
│   ├── 02_Read_Performance_Benchmark.ipynb
│   ├── 03_Write_Performance_Benchmark.ipynb
│   └── 04_Transaction_Performance_Benchmark.ipynb
│
├── benchmarks/
│   ├── read_benchmark.py
│   ├── write_benchmark.py
│   ├── transaction_benchmark.py
│   └── transaction_benchmark_pooled.py
│
├── results/
│   ├── read_benchmark_raw.csv
│   ├── read_benchmark_summary.csv
│   ├── write_benchmark_raw.csv
│   ├── write_benchmark_summary.csv
│   ├── transaction_benchmark_raw.csv
│   ├── transaction_benchmark_summary.csv
│   ├── transaction_benchmark_pooled_raw.csv
│   ├── transaction_benchmark_pooled_summary.csv
│   │
│   └── graphs/
│       ├── read_latency_comparison.png
│       ├── write_latency_comparison.png
│       └── transaction_latency_comparison.png
│
└── screenshots/
    ├── cockroachdb_structure.png
    ├── database_connections.png
    ├── data_verification.png
    ├── final_database_verification.png
    ├── mongodb_structure.png
    ├── transaction_benchmark_results.png
    └── transaction_benchmark_tests.png
```

## 7. Prerequisites

Install the following software:

- Python 3.14
- MongoDB Community Server
- CockroachDB
- Git

Both database servers must be running locally before executing the database scripts or notebooks.

## 8. Installation

Clone the repository:

```bash
git clone https://github.com/hifakarder/nosql-vs-newsql-ecommerce.git
cd nosql-vs-newsql-ecommerce
```

Create and activate a Python virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install the required dependencies:

```powershell
pip install -r requirements.txt
```

If Jupyter Notebook is not included in the installed dependencies, install it separately:

```powershell
pip install notebook ipykernel
```

## 9. Database Configuration

### MongoDB

Connection URI:

```text
mongodb://localhost:27017/?replicaSet=rs0
```

The MongoDB service must be running, and the single-node replica set must be initialized.

### CockroachDB

Connection URI:

```text
postgresql://root@localhost:26257/ecommerce_db?sslmode=disable
```

Start the local CockroachDB instance using the appropriate configuration for your installation.

The connection configuration is intended for local testing only.

## 10. Execution Instructions

### Step 1: Test Database Connections

```powershell
python test_connections.py
```

Checks whether Python can connect to MongoDB and CockroachDB.

### Step 2: Generate the Dataset

```powershell
python seed_data.py
```

Generates and inserts the synthetic e-commerce dataset into both databases.

**Important:** The seeding script checks whether the databases already contain records and may refuse to insert duplicate datasets. Do not rerun it on populated databases unless you intentionally reset them.

### Step 3: Verify Dataset Correctness

```powershell
python verify_data.py
```

Compares the datasets across both databases, including customers, products, inventory, orders, and order items.

Timestamp values are normalized to millisecond precision to account for differences in date-time storage precision.

### Step 4: Execute Read Benchmarks

```powershell
python benchmarks/read_benchmark.py
```

Evaluates:
- Product lookup by ID.
- Product retrieval by category.

### Step 5: Execute Write Benchmarks

```powershell
python benchmarks/write_benchmark.py
```

Evaluates:
- Customer insertion.
- Inventory quantity updates.

### Step 6: Execute Transaction Benchmarks

The transaction experiments are implemented in two scripts:

```powershell
python benchmarks/transaction_benchmark.py
```

and:

```powershell
python benchmarks/transaction_benchmark_pooled.py
```

The transaction experiments evaluate:

- C1: Successful purchase transactions.
- C2: Transaction rollback after an intentional failure.
- C3: Concurrent purchase requests with limited inventory.

The pooled benchmark results used in Notebook 04 are stored in:

- `results/transaction_benchmark_pooled_raw.csv`
- `results/transaction_benchmark_pooled_summary.csv`

The benchmark scripts use temporary test records and perform cleanup after execution.

### Step 7: Run the Jupyter Notebooks

Start Jupyter Notebook from the project root:

```powershell
jupyter notebook
```

Open the `notebooks/` directory and execute the notebooks in the following order:

1. `01_Database_Setup_and_Data_Verification.ipynb` – tests database connections and verifies dataset records.
2. `02_Read_Performance_Benchmark.ipynb` – analyses read benchmark measurements.
3. `03_Write_Performance_Benchmark.ipynb` – analyses write benchmark measurements.
4. `04_Transaction_Performance_Benchmark.ipynb` – analyses transaction benchmark measurements and outcomes.

The performance analysis notebooks load the existing CSV benchmark results. They do not automatically rerun the database experiments.

## 11. Experimental Results

The following results were obtained from the completed local benchmark experiments. Latency values are in milliseconds (ms).

### 11.1 Read Performance

| Operation | MongoDB Average | CockroachDB Average |
|---|---:|---:|
| Product lookup by ID | 0.466 | 0.369 |
| Products by category | 0.779 | 1.047 |

CockroachDB recorded lower average latency for product lookup by ID, while MongoDB recorded lower average latency for category-based retrieval.

### 11.2 Write Performance

| Operation | MongoDB Average | CockroachDB Average |
|---|---:|---:|
| Insert customer | 1.935 | 1.419 |
| Update inventory | 2.228 | 1.591 |

CockroachDB recorded lower average latency for both tested write operations.

### 11.3 Transaction Performance

| Test | MongoDB Average | CockroachDB Average |
|---|---:|---:|
| C1: Successful purchase | 3.263 | 4.221 |
| C3: Concurrent purchase | 47.663 | 65.786 |

Both databases completed all 50 measured C1 purchase transactions successfully.

For C3, each database received 20 concurrent purchase requests with only 10 units of inventory available.

| Result | MongoDB | CockroachDB |
|---|---:|---:|
| Successful purchases | 10 | 10 |
| Rejected purchases | 10 | 10 |
| Final inventory | 0 | 0 |

Both systems also passed the C2 rollback test, maintaining the expected inventory quantity after an intentional transaction failure.

C2 is evaluated through transaction correctness rather than the latency summary shown above.

### 11.4 Comparison Graphs

Generated comparison graphs are available in `results/graphs/`:

- `read_latency_comparison.png`
- `write_latency_comparison.png`
- `transaction_latency_comparison.png`

Raw benchmark measurements and summary CSV files are available in the `results/` directory.

## 12. Data Verification and Integrity

The final data verification confirmed matching logical record counts across all five dataset groups.

| Dataset | MongoDB | CockroachDB | Result |
|---|---:|---:|---|
| Customers | 1,000 | 1,000 | Match |
| Products | 500 | 500 | Match |
| Inventory | 500 | 500 | Match |
| Orders | 2,000 | 2,000 | Match |
| Order Items | 6,000 | 6,000 | Match |

No missing or differing records were detected after timestamp normalization.

The transaction tests also demonstrated successful rollback and correct inventory handling under the tested concurrent purchase workload.

## 13. Experimental Limitations

- Experiments were conducted on local single-node database configurations.
- The results do not establish multi-node horizontal scalability or high-availability performance.
- The dataset is synthetic and may not represent every real-world e-commerce workload.
- Latency measurements reflect the local environment, database drivers, and benchmark implementation.
- The transaction benchmark uses different connection-management approaches for the two database systems, which should be considered when interpreting latency comparisons.
- Results are specific to the tested operations and configurations and should not be interpreted as universal database performance rankings.

## 14. Repository

GitHub Repository:

https://github.com/hifakarder/nosql-vs-newsql-ecommerce
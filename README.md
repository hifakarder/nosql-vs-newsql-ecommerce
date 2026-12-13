# NoSQL vs NewSQL: E-Commerce Database Comparison

## 1. Project Overview

This project evaluates the performance and characteristics of two database management systems:

- **MongoDB** – a NoSQL document-oriented database.
- **CockroachDB** – a NewSQL distributed SQL database.

Both systems are implemented using a simulated e-commerce workload. The study aims to compare query response time, transaction throughput, data consistency, and workload scalability.

## 2. Research Objectives

1. Design and implement equivalent e-commerce datasets in MongoDB and CockroachDB.
2. Measure and compare query performance and transaction throughput.
3. Evaluate data consistency and performance under increasing workloads.
4. Identify the strengths and limitations of both database systems.

## 3. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.14 |
| NoSQL Database | MongoDB 9.0.9 |
| NewSQL Database | CockroachDB 26.4.2 |
| Database Driver | PyMongo, Psycopg |
| Data Analysis | Pandas |
| Visualization | Matplotlib |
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
| **Total** | **10,000** |

MongoDB stores order items as embedded documents within orders, while CockroachDB stores them in a separate relational table.

## 5. Project Structure

```text
nosql-vs-newsql-ecommerce/
│
├── README.md
├── .gitignore
├── seed_data.py
├── test_connections.py
├── verify_data.py
│
├── benchmarks/
├── results/
│   └── graphs/
├── screenshots/
└── report/
```

## 6. Prerequisites

Install the following software:

- Python 3.14
- MongoDB Community Server
- CockroachDB
- Git

Both database servers should be running locally before executing the Python scripts.

## 7. Installation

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

Install the required Python packages:

```powershell
pip install pymongo psycopg[binary] pandas matplotlib faker
```

## 8. Database Configuration

The current local development configuration uses:

**MongoDB**

```text
mongodb://localhost:27017
```

**CockroachDB**

```text
postgresql://root@localhost:26257/ecommerce_db?sslmode=disable
```

CockroachDB is currently configured as a local single-node instance using insecure mode for isolated experimentation. Do not expose this configuration to an external network.

## 9. Execution Instructions

### Step 1: Test Database Connections

```bash
python test_connections.py
```

This checks whether Python can connect to both database systems.

### Step 2: Generate the Dataset

```bash
python seed_data.py
```

This generates and inserts the synthetic e-commerce dataset into both databases.

**Important:** The seeding script checks whether the databases already contain data and will refuse to insert duplicate datasets. Do not run it again on populated databases unless you intentionally reset them.

### Step 3: Verify Dataset Correctness

```bash
python verify_data.py
```

This compares records across both databases, including customers, products, inventory, orders, and order items.

The initial verification completed successfully, with all five dataset comparisons matching.

## 10. Experimental Results and Evidence

Execution screenshots, benchmark outputs, raw measurements, and comparison graphs will be added as the experiments are implemented and completed.

The benchmark results will be generated from actual executions of the Python scripts and database systems.

## 11. Project Status

- [x] Database connections established.
- [x] E-commerce dataset generated.
- [x] MongoDB and CockroachDB structures created.
- [x] Dataset correctness verified.
- [ ] Read performance benchmarking.
- [ ] Write performance benchmarking.
- [ ] Transaction performance benchmarking.
- [ ] Concurrency testing.
- [ ] Workload scalability evaluation.
- [ ] Final performance comparison and visualization.

## 12. Repository

GitHub: https://github.com/hifakarder/nosql-vs-newsql-ecommerce

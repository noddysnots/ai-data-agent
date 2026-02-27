# Data Agent

A production-ready Python AI data agent that ingests large datasets (~3GB+), processes them efficiently with Dask, stores results in DuckDB, and answers natural language questions via a LangChain SQL agent. It also runs an automated insight engine (statistics, correlation, outliers, k-means) and can generate summary reports.

## Architecture

- **Ingestion (pipeline)**: Dask loads CSV/Excel/Parquet in chunks to avoid memory issues → optional cleaning and preprocessing → data written to DuckDB in partitions.
- **Storage**: DuckDB holds one or more tables with schema inferred from the data; optimized for analytical queries.
- **Agent**: LangChain SQL Agent with OpenAI: natural language → SQL → DuckDB → formatted results and explanations. Detects trends, anomalies, and statistics; can provide actionable recommendations.
- **Insight engine**: Standalone module that runs descriptive statistics, correlation analysis, outlier detection (Z-score or IQR), and k-means clustering, then produces a markdown summary report.
- **UI**: Optional Streamlit app with a chat interface for NL queries and a tab for insight reports and schema browsing.

## Project structure

```
data_agent/
  data/           # Raw data and processed outputs (DuckDB, logs)
  pipeline/       # Dask loaders, cleaner, pipeline processor
  database/       # DuckDB manager (schema, insert, query)
  agent/          # LangChain SQL agent (NL → SQL → DuckDB)
  insights/       # Insight engine and report generation
  utils/          # Logging and configuration
  main.py         # CLI entry point
  app.py          # Streamlit UI
  requirements.txt
  README.md
```

## Setup

### 1. Install dependencies

From the `data_agent` directory:

```bash
cd data_agent
pip install -r requirements.txt
```

All commands below assume you are in the `data_agent` directory. From the project root you can run the CLI as: `python -m data_agent.main <command> ...`.

### 2. Environment (optional)

Create a `.env` in `data_agent` (or set environment variables):

- `OPENAI_API_KEY` or `DATA_AGENT_OPENAI_API_KEY` — required for natural language queries.
- `DATA_AGENT_DB_PATH` — path to DuckDB file (default: `data/processed/data.duckdb`).

### 3. Ingest a dataset

Place large CSV, Excel, or Parquet files in `data/raw/` (or pass any path). Then run:

```bash
python main.py ingest data/raw/your_file.csv
```

**Ingest from a local folder** (all CSV, Excel, and Parquet files in that folder):

```bash
# One table with all files concatenated (default)
python main.py ingest data/raw --table main

# One table per file (table names = file stems)
python main.py ingest data/raw --combine per_file

# Include subfolders
python main.py ingest data/raw --recursive --table main
```

Options:

- `--table NAME` — table name (default: `main`); for folder with `--combine single`, this is the single table name.
- `--combine single|per_file` — for folder only: `single` = one table (all files concatenated); `per_file` = one table per file.
- `--recursive` — for folder only: include files in subfolders.
- `--no-clean` — skip the cleaning step.

Ingestion uses Dask for chunked reading and writes to DuckDB in partitions, so large files (~3GB) can be processed without loading everything into memory.

### 4. Run natural language queries

Requires a valid OpenAI API key:

```bash
python main.py query "What is the average sales by region?"
python main.py query "Show top 10 products by revenue"
```

Use `--verbose` to see agent steps.

### 5. Generate insights report

```bash
python main.py insights
python main.py insights --table main --clusters 5 --output report.md
```

### 6. View schema

```bash
python main.py schema
python main.py schema --db data/processed/data.duckdb
```

### 7. Optional: Streamlit UI

```bash
streamlit run app.py
```

- **Query** tab: chat input for natural language questions; results and explanations are shown in the chat.
- **Insights** tab: run the insight engine and view the generated report.
- **Schema** tab: browse DuckDB table definitions.

## Example usage

```bash
# Ingest a large CSV
python main.py ingest data/raw/sales_3gb.csv --table sales

# Ask questions
python main.py query "What are the top 5 categories by total amount?"
python main.py query "Count rows per year and show trend"

# Automated insights and report
python main.py insights --table sales --clusters 5 --output sales_insights.md

# Inspect schema
python main.py schema
```

## Code quality

- **Modular**: Pipeline, database, agent, and insights are in separate packages; single responsibility and testable.
- **Logging**: Central logger in `utils/logger.py` (console + file under `data/logs/`).
- **Error handling**: Try/except and clear messages in CLI and UI; agent uses `handle_parsing_errors=True`.
- **Comments**: Docstrings and inline comments where useful.

## Configuration

See `utils/config.py`. Key settings (override via env with `DATA_AGENT_` prefix):

- `chunk_size` — rows per partition for CSV/Excel (default 100_000).
- `db_path` — DuckDB file path.
- `openai_model` — model for the agent (default `gpt-4o-mini`).
- `outlier_z_threshold` — Z-score threshold for outlier detection (default 3.0).
- `kmeans_default_n` — default number of clusters (default 5).

## License

Use and modify as needed for your project.

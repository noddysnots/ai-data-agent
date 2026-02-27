"""
DuckDB connection, schema creation from Dask/pandas, and insert helpers.
"""

from pathlib import Path
from typing import Optional, Union

import duckdb
import pandas as pd

from utils.logger import get_logger

logger = get_logger(__name__)


def _pandas_dtype_to_duckdb(dtype) -> str:
    """Map pandas/dask meta dtype to DuckDB type string."""
    name = getattr(dtype, "name", str(dtype))
    if name in ("object", "string", "str"):
        return "VARCHAR"
    if name in ("int8", "int16", "int32", "Int8", "Int16", "Int32"):
        return "INTEGER"
    if name in ("int64", "Int64"):
        return "BIGINT"
    if name in ("float32", "Float32"):
        return "REAL"
    if name in ("float64", "Float64"):
        return "DOUBLE"
    if name in ("bool", "boolean"):
        return "BOOLEAN"
    if "datetime" in name or name == "date":
        return "TIMESTAMP"
    return "VARCHAR"


class DuckDBManager:
    """
    Manage a DuckDB database: create schema from DataFrame meta, insert data.
    """

    def __init__(self, db_path: Union[str, Path], memory_limit: Optional[str] = None):
        """
        Args:
            db_path: Path to .duckdb file (or ":memory:").
            memory_limit: Optional DuckDB memory_limit setting.
        """
        self.db_path = str(db_path)
        self.conn: Optional[duckdb.DuckDBPyConnection] = None
        self._memory_limit = memory_limit
        self._connect()

    def _connect(self) -> None:
        self.conn = duckdb.connect(self.db_path)
        if self._memory_limit:
            self.conn.execute(f"SET memory_limit = '{self._memory_limit}'")
        logger.info("Connected to DuckDB: %s", self.db_path)

    def create_schema_from_dask(self, ddf, table_name: str = "main") -> None:
        """
        Create a table from Dask DataFrame meta (column names and dtypes).
        Drops existing table if present.
        """
        meta = ddf._meta
        col_specs = []
        for col in meta.columns:
            dtype = meta[col].dtype
            duck_type = _pandas_dtype_to_duckdb(dtype)
            # Sanitize column name for SQL
            safe_name = f'"{col}"' if not col.replace("_", "").isalnum() else col
            col_specs.append(f"{safe_name} {duck_type}")
        self.conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        self.conn.execute(f'CREATE TABLE "{table_name}" ({", ".join(col_specs)})')
        logger.info("Created table %s with columns: %s", table_name, list(meta.columns))

    def create_schema_from_pandas(self, df: pd.DataFrame, table_name: str = "main") -> None:
        """Create table from pandas DataFrame dtypes."""
        col_specs = []
        for col in df.columns:
            duck_type = _pandas_dtype_to_duckdb(df[col].dtype)
            safe_name = f'"{col}"' if not col.replace("_", "").isalnum() else col
            col_specs.append(f"{safe_name} {duck_type}")
        self.conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        self.conn.execute(f'CREATE TABLE "{table_name}" ({", ".join(col_specs)})')
        logger.info("Created table %s", table_name)

    def insert_dataframe(
        self,
        df: pd.DataFrame,
        table_name: str,
        replace: bool = False,
    ) -> None:
        """
        Insert a pandas DataFrame into the table.
        If replace=True, truncate first (used for first partition).
        """
        if df.empty:
            return
        if replace:
            self.conn.execute(f'DELETE FROM "{table_name}"')
        # Normalize column names for INSERT: quote if needed
        cols = [c if c.replace("_", "").isalnum() else f'"{c}"' for c in df.columns]
        self.conn.register("_insert_df", df)
        placeholders = ", ".join(cols)
        self.conn.execute(f'INSERT INTO "{table_name}" ({placeholders}) SELECT * FROM _insert_df')
        self.conn.unregister("_insert_df")

    def query(self, sql: str) -> pd.DataFrame:
        """Run a query and return a pandas DataFrame."""
        return self.conn.execute(sql).fetchdf()

    def table_names(self) -> list:
        """Return list of table names."""
        df = self.conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchdf()
        return df["table_name"].tolist()

    def table_schema(self, table_name: str) -> str:
        """Return CREATE TABLE style schema for the table."""
        return self.conn.execute(f"DESCRIBE \"{table_name}\"").fetchdf().to_string()

    def ingest_csv_native(self, csv_path: str, table_name: str = "main") -> int:
        """
        Use DuckDB's native CSV reader — orders of magnitude faster than
        Dask → pandas → insert for large files. DuckDB handles chunking,
        type inference, and parallel reads internally.

        Returns row count.
        """
        csv_path_sql = csv_path.replace("\\", "/")
        self.conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        logger.info("Ingesting CSV natively into table %s ...", table_name)
        self.conn.execute(
            f"""CREATE TABLE "{table_name}" AS
                SELECT * FROM read_csv_auto('{csv_path_sql}',
                    header=true,
                    ignore_errors=true,
                    sample_size=10000
                )"""
        )
        count = self.conn.execute(f'SELECT count(*) FROM "{table_name}"').fetchone()[0]
        logger.info("Native CSV ingest complete: %d rows into %s", count, table_name)
        return count

    def ingest_parquet_native(self, parquet_path: str, table_name: str = "main") -> int:
        """Use DuckDB's native Parquet reader."""
        pq_path_sql = parquet_path.replace("\\", "/")
        self.conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        logger.info("Ingesting Parquet natively into table %s ...", table_name)
        self.conn.execute(
            f"""CREATE TABLE "{table_name}" AS
                SELECT * FROM read_parquet('{pq_path_sql}')"""
        )
        count = self.conn.execute(f'SELECT count(*) FROM "{table_name}"').fetchone()[0]
        logger.info("Native Parquet ingest complete: %d rows into %s", count, table_name)
        return count

    def close(self) -> None:
        if self.conn:
            self.conn.close()
            self.conn = None
            logger.debug("DuckDB connection closed")

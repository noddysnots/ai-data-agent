"""
Orchestrates load → clean → write to DuckDB in chunks.
Supports single-file or folder ingestion.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import dask.dataframe as dd
from dask.dataframe import DataFrame as DaskDataFrame

from database.duckdb_manager import DuckDBManager
from pipeline.cleaner import DataCleaner
from pipeline.loader import DataLoader
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# How to store folder data in DuckDB
COMBINE_SINGLE = "single"   # One table with all data concatenated
COMBINE_PER_FILE = "per_file"  # One table per file (table name = file stem)


class PipelineProcessor:
    """
    Full pipeline: load large file with Dask, clean, and write to DuckDB in chunks.
    """

    def __init__(
        self,
        loader: Optional[DataLoader] = None,
        cleaner: Optional[DataCleaner] = None,
        db_path: Optional[Path] = None,
    ):
        self.loader = loader or DataLoader(
            chunk_size=settings.chunk_size,
            blocksize=settings.blocksize,
        )
        self.cleaner = cleaner or DataCleaner()
        self.db_path = db_path or settings.db_file

    def run(
        self,
        input_path: Union[str, Path],
        table_name: str = "main",
        clean: bool = True,
        fast: bool = True,
        loader_kwargs: Optional[Dict[str, Any]] = None,
        numeric_columns: Optional[List[str]] = None,
        date_columns: Optional[List[str]] = None,
    ) -> str:
        """
        Load file and write to DuckDB.

        For CSV and Parquet, uses DuckDB's native reader by default (fast=True),
        which is 10-50x faster than the Dask pipeline for large files.
        Falls back to Dask for Excel or when fast=False.

        Args:
            input_path: Path to CSV, Excel, or Parquet.
            table_name: DuckDB table name.
            clean: Whether to run the cleaning pipeline (only used in slow path).
            fast: Use DuckDB native reader for CSV/Parquet (default True).
            loader_kwargs: Passed to loader.load().
            numeric_columns: Columns to convert to numeric.
            date_columns: Columns to convert to datetime.

        Returns:
            Path to the DuckDB file.
        """
        import time
        input_path = Path(input_path)
        suffix = input_path.suffix.lower()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Fast path: DuckDB reads the file directly (no Dask, no pandas)
        if fast and suffix in (".csv", ".parquet"):
            start = time.time()
            db = DuckDBManager(str(self.db_path))
            if suffix == ".csv":
                count = db.ingest_csv_native(str(input_path), table_name)
            else:
                count = db.ingest_parquet_native(str(input_path), table_name)
            elapsed = time.time() - start
            db.close()
            logger.info(
                "Fast ingest complete: %d rows in %.1f seconds. Database: %s",
                count, elapsed, self.db_path,
            )
            return str(self.db_path)

        # Slow path: Dask → clean → partition-by-partition insert (for Excel or explicit)
        loader_kwargs = loader_kwargs or {}
        ddf = self.loader.load(input_path, **loader_kwargs)

        if clean:
            ddf = self.cleaner.clean(ddf)
            if numeric_columns or date_columns:
                ddf = self.cleaner.infer_and_convert_types(
                    ddf,
                    numeric_columns=numeric_columns,
                    date_columns=date_columns,
                )

        db = DuckDBManager(str(self.db_path))
        db.create_schema_from_dask(ddf, table_name)

        npartitions = ddf.npartitions
        logger.info("Writing %d partitions to DuckDB table %s", npartitions, table_name)
        for i in range(npartitions):
            partition = ddf.get_partition(i).compute()
            if i == 0:
                db.insert_dataframe(partition, table_name, replace=True)
            else:
                db.insert_dataframe(partition, table_name, replace=False)
            logger.debug("Written partition %d/%d", i + 1, npartitions)

        db.close()
        logger.info("Pipeline complete. Database: %s", self.db_path)
        return str(self.db_path)

    def run_from_folder(
        self,
        folder_path: Union[str, Path],
        table_name: str = "main",
        combine: str = COMBINE_SINGLE,
        clean: bool = True,
        recursive: bool = False,
        loader_kwargs: Optional[Dict[str, Any]] = None,
        numeric_columns: Optional[List[str]] = None,
        date_columns: Optional[List[str]] = None,
    ) -> str:
        """
        Ingest all supported data files from a local folder into DuckDB.

        Args:
            folder_path: Path to the folder containing CSV, Excel, or Parquet files.
            table_name: DuckDB table name when combine="single"; ignored when combine="per_file".
            combine: "single" = one table (all files concatenated); "per_file" = one table per file.
            clean: Whether to run the cleaning pipeline.
            recursive: If True, discover files in subfolders too.
            loader_kwargs: Passed to loader for each file.
            numeric_columns: Columns to convert to numeric.
            date_columns: Columns to convert to datetime.

        Returns:
            Path to the DuckDB file.
        """
        folder_path = Path(folder_path)
        if not folder_path.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder_path}")

        loader_kwargs = loader_kwargs or {}
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = DuckDBManager(str(self.db_path))

        if combine == COMBINE_SINGLE:
            ddf = self.loader.load_folder(
                folder_path,
                recursive=recursive,
                combine=True,
                **loader_kwargs,
            )
            if clean:
                ddf = self.cleaner.clean(ddf)
                if numeric_columns or date_columns:
                    ddf = self.cleaner.infer_and_convert_types(
                        ddf,
                        numeric_columns=numeric_columns,
                        date_columns=date_columns,
                    )
            db.create_schema_from_dask(ddf, table_name)
            npartitions = ddf.npartitions
            logger.info("Writing %d partitions to DuckDB table %s (from folder)", npartitions, table_name)
            for i in range(npartitions):
                partition = ddf.get_partition(i).compute()
                if i == 0:
                    db.insert_dataframe(partition, table_name, replace=True)
                else:
                    db.insert_dataframe(partition, table_name, replace=False)
                logger.debug("Written partition %d/%d", i + 1, npartitions)
        else:
            # per_file: one table per file
            per_file = self.loader.load_folder(
                folder_path,
                recursive=recursive,
                combine=False,
                **loader_kwargs,
            )
            for name, ddf in per_file:
                if clean:
                    ddf = self.cleaner.clean(ddf)
                    if numeric_columns or date_columns:
                        ddf = self.cleaner.infer_and_convert_types(
                            ddf,
                            numeric_columns=numeric_columns,
                            date_columns=date_columns,
                        )
                db.create_schema_from_dask(ddf, name)
                npartitions = ddf.npartitions
                logger.info("Writing %d partitions to table %s", npartitions, name)
                for i in range(npartitions):
                    partition = ddf.get_partition(i).compute()
                    if i == 0:
                        db.insert_dataframe(partition, name, replace=True)
                    else:
                        db.insert_dataframe(partition, name, replace=False)

        db.close()
        logger.info("Folder ingestion complete. Database: %s", self.db_path)
        return str(self.db_path)

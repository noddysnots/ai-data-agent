"""
Load large CSV, Excel, and Parquet files using Dask to avoid memory issues.
Supports single files or a local folder of data files.
"""

from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

import dask.dataframe as dd
from dask.dataframe import DataFrame as DaskDataFrame

from utils.logger import get_logger

logger = get_logger(__name__)

# Extensions supported for ingestion
SUPPORTED_EXTENSIONS = (".csv", ".xlsx", ".xls", ".parquet")


class DataLoader:
    """
    Load large datasets in chunks using Dask.
    Supports CSV, Excel (per-sheet), and Parquet.
    """

    def __init__(
        self,
        chunk_size: int = 100_000,
        blocksize: Optional[str] = None,
    ):
        """
        Args:
            chunk_size: Rows per partition for CSV/Excel (approximate).
            blocksize: Block size for Parquet read (e.g. '64MB').
        """
        self.chunk_size = chunk_size
        self.blocksize = blocksize

    def load(
        self,
        path: Union[str, Path],
        **kwargs: Any,
    ) -> DaskDataFrame:
        """
        Load a file as a Dask DataFrame. Format inferred from extension.

        Args:
            path: Path to CSV, .xlsx/.xls, or .parquet file.
            **kwargs: Passed to the underlying Dask read function.

        Returns:
            Dask DataFrame.

        Raises:
            ValueError: If file format is not supported.
        """
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        suffix = path.suffix.lower()
        if suffix == ".csv":
            return self.load_csv(path, **kwargs)
        if suffix in (".xlsx", ".xls"):
            return self.load_excel(path, **kwargs)
        if suffix == ".parquet":
            return self.load_parquet(path, **kwargs)
        raise ValueError(f"Unsupported format: {suffix}. Use .csv, .xlsx, .xls, or .parquet")

    def load_csv(
        self,
        path: Union[str, Path],
        blocksize: Optional[str] = None,
        **kwargs: Any,
    ) -> DaskDataFrame:
        """Load CSV with Dask (chunked by blocksize or default)."""
        blocksize = blocksize or self.blocksize or "32MB"
        logger.info("Loading CSV with Dask: %s (blocksize=%s)", path, blocksize)
        return dd.read_csv(path, blocksize=blocksize, **kwargs)

    def load_excel(
        self,
        path: Union[str, Path],
        sheet_name: Union[str, int] = 0,
        **kwargs: Any,
    ) -> DaskDataFrame:
        """
        Load Excel by reading with pandas first (Excel is not natively chunked by Dask),
        then convert to Dask. For very large Excel, consider exporting to CSV/Parquet.
        """
        import pandas as pd

        logger.info("Loading Excel with pandas then Dask: %s sheet=%s", path, sheet_name)
        pdf = pd.read_excel(path, sheet_name=sheet_name, **kwargs)
        return dd.from_pandas(pdf, npartitions=max(1, len(pdf) // self.chunk_size))

    def load_parquet(
        self,
        path: Union[str, Path],
        **kwargs: Any,
    ) -> DaskDataFrame:
        """Load Parquet (Dask reads it in chunks by default)."""
        logger.info("Loading Parquet with Dask: %s", path)
        return dd.read_parquet(path, **kwargs)

    def discover_files(
        self,
        folder_path: Union[str, Path],
        extensions: Optional[Tuple[str, ...]] = None,
        recursive: bool = False,
    ) -> List[Path]:
        """
        Discover data files in a local folder.

        Args:
            folder_path: Path to the folder.
            extensions: File extensions to include (default: .csv, .xlsx, .xls, .parquet).
            recursive: If True, search subfolders as well.

        Returns:
            Sorted list of file paths.
        """
        folder_path = Path(folder_path)
        if not folder_path.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder_path}")
        exts = extensions or SUPPORTED_EXTENSIONS
        exts = tuple(e.lower() if e.startswith(".") else f".{e}".lower() for e in exts)
        paths: List[Path] = []
        if recursive:
            for p in folder_path.rglob("*"):
                if p.is_file() and p.suffix.lower() in exts:
                    paths.append(p)
        else:
            for p in folder_path.iterdir():
                if p.is_file() and p.suffix.lower() in exts:
                    paths.append(p)
        paths.sort(key=lambda p: (p.suffix.lower(), p.name))
        logger.info("Discovered %d file(s) in %s", len(paths), folder_path)
        return paths

    def load_folder(
        self,
        folder_path: Union[str, Path],
        extensions: Optional[Tuple[str, ...]] = None,
        recursive: bool = False,
        combine: bool = True,
        **load_kwargs: Any,
    ) -> Union[DaskDataFrame, List[Tuple[str, DaskDataFrame]]]:
        """
        Load all supported data files from a local folder.

        Args:
            folder_path: Path to the folder.
            extensions: File extensions to include (default: CSV, Excel, Parquet).
            recursive: If True, search subfolders.
            combine: If True, concatenate all into one Dask DataFrame (columns aligned);
                     if False, return a list of (table_name, ddf) per file.
            **load_kwargs: Passed to load() for each file.

        Returns:
            If combine=True: single Dask DataFrame.
            If combine=False: list of (table_name, DaskDataFrame), table_name = file stem (sanitized).
        """
        files = self.discover_files(folder_path, extensions=extensions, recursive=recursive)
        if not files:
            raise FileNotFoundError(f"No supported data files found in {folder_path}")

        if combine:
            dfs: List[DaskDataFrame] = []
            for fp in files:
                ddf = self.load(fp, **load_kwargs)
                dfs.append(ddf)
            # Align columns: union of all columns, fill missing with NaN
            all_columns = set()
            for ddf in dfs:
                all_columns.update(ddf.columns)
            all_columns = sorted(all_columns)
            aligned = []
            for ddf in dfs:
                missing = [c for c in all_columns if c not in ddf.columns]
                for c in missing:
                    ddf = ddf.assign(**{c: float("nan")})
                ddf = ddf[all_columns]
                aligned.append(ddf)
            result = dd.concat(aligned, axis=0, ignore_unknown_divisions=True)
            logger.info("Combined %d files into one DataFrame with %d columns", len(files), len(all_columns))
            return result

        result: List[Tuple[str, DaskDataFrame]] = []
        for fp in files:
            table_name = _sanitize_table_name(fp.stem)
            ddf = self.load(fp, **load_kwargs)
            result.append((table_name, ddf))
        return result


def _sanitize_table_name(stem: str) -> str:
    """Sanitize file stem for use as DuckDB table name."""
    safe = "".join(c if c.isalnum() or c == "_" else "_" for c in stem)
    return safe.strip("_") or "table"

"""
Data pipeline: load large files with Dask, clean, preprocess, and write to DuckDB.
"""

from .loader import DataLoader
from .cleaner import DataCleaner
from .processor import PipelineProcessor

__all__ = ["DataLoader", "DataCleaner", "PipelineProcessor"]

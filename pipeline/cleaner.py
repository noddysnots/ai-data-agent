"""
Data cleaning and preprocessing for the pipeline.
"""

from typing import Any, Dict, List, Optional, Union

import dask.dataframe as dd
import pandas.api.types as ptypes
from dask.dataframe import DataFrame as DaskDataFrame

from utils.logger import get_logger

logger = get_logger(__name__)


class DataCleaner:
    """
    Clean and preprocess Dask DataFrames: nulls, types, duplicates, strings.
    All operations are lazy where possible.
    """

    def __init__(
        self,
        drop_duplicates: bool = True,
        fill_numeric_with: Optional[float] = 0.0,
        fill_string_with: str = "",
        drop_all_null_columns: bool = True,
        strip_strings: bool = True,
    ):
        self.drop_duplicates = drop_duplicates
        self.fill_numeric_with = fill_numeric_with
        self.fill_string_with = fill_string_with
        self.drop_all_null_columns = drop_all_null_columns
        self.strip_strings = strip_strings

    def clean(self, ddf: DaskDataFrame) -> DaskDataFrame:
        """
        Apply cleaning steps to the Dask DataFrame (lazy).

        Args:
            ddf: Input Dask DataFrame.

        Returns:
            Cleaned Dask DataFrame.
        """
        logger.info("Applying cleaning pipeline")
        out = ddf

        if self.strip_strings:
            out = self._strip_string_columns(out)
        if self.drop_all_null_columns:
            out = self._drop_all_null_columns(out)
        out = self._fill_nulls(out)
        if self.drop_duplicates:
            out = out.drop_duplicates()

        return out

    def _strip_string_columns(self, ddf: DaskDataFrame) -> DaskDataFrame:
        """Strip whitespace from string columns."""
        for col in ddf.columns:
            if ptypes.is_string_dtype(ddf[col].dtype) or ptypes.is_object_dtype(ddf[col].dtype):
                ddf = ddf.assign(**{col: ddf[col].str.strip()})
        return ddf

    def _drop_all_null_columns(self, ddf: DaskDataFrame) -> DaskDataFrame:
        """Drop columns that are entirely null. Requires a compute to detect them."""
        null_counts = ddf.isnull().sum().compute()
        total = len(ddf)
        to_drop = null_counts[null_counts == total].index.tolist()
        if to_drop:
            logger.info("Dropping all-null columns: %s", to_drop)
            ddf = ddf.drop(columns=to_drop)
        return ddf

    def _fill_nulls(self, ddf: DaskDataFrame) -> DaskDataFrame:
        """Fill nulls: numeric with fill_numeric_with, object with fill_string_with."""
        meta = ddf._meta
        mapping: Dict[str, Any] = {}
        for col in ddf.columns:
            dtype = meta[col].dtype
            if dtype.kind in "fc":
                if self.fill_numeric_with is not None:
                    mapping[col] = self.fill_numeric_with
            elif dtype.kind in "OUS" or str(dtype) == "string":
                mapping[col] = self.fill_string_with
        if mapping:
            ddf = ddf.fillna(mapping)
        return ddf

    def infer_and_convert_types(
        self,
        ddf: DaskDataFrame,
        numeric_columns: Optional[List[str]] = None,
        date_columns: Optional[List[str]] = None,
    ) -> DaskDataFrame:
        """
        Optionally convert columns to numeric or datetime.
        If lists are None, only safe conversions are attempted.
        """
        if numeric_columns:
            for col in numeric_columns:
                if col in ddf.columns:
                    ddf = ddf.assign(**{col: dd.to_numeric(ddf[col], errors="coerce")})
        if date_columns:
            for col in date_columns:
                if col in ddf.columns:
                    ddf = ddf.assign(**{col: dd.to_datetime(ddf[col], errors="coerce")})
        return ddf

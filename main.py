"""
Entry point for the Data Agent: pipeline, query, and insights.
Run from this directory: python main.py <command> [options]
"""

import argparse
import sys
from pathlib import Path

# Ensure project root is on path when running as script
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from database.duckdb_manager import DuckDBManager
from insights.engine import InsightEngine
from insights.report import generate_summary_report
from pipeline.processor import PipelineProcessor, COMBINE_PER_FILE, COMBINE_SINGLE
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


def cmd_ingest(args: argparse.Namespace) -> None:
    """Run the ingestion pipeline: load file(s) or folder → clean → DuckDB."""
    processor = PipelineProcessor()
    input_path = Path(args.input)
    if input_path.is_dir():
        processor.run_from_folder(
            folder_path=input_path,
            table_name=args.table,
            combine=args.combine,
            clean=not args.no_clean,
            recursive=args.recursive,
        )
    else:
        processor.run(
            input_path=input_path,
            table_name=args.table,
            clean=not args.no_clean,
            fast=not args.slow,
        )
    print(f"Ingestion complete. Database: {settings.db_file}")


def cmd_query(args: argparse.Namespace) -> None:
    """Run a natural language query via the SQL agent."""
    from agent.sql_agent import run_query

    try:
        answer = run_query(
            args.question,
            db_path=args.db,
            model=getattr(args, "model", None),
            verbose=args.verbose,
        )
        print(answer)
    except Exception as e:
        logger.exception("Query failed")
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_insights(args: argparse.Namespace) -> None:
    """Run the insight engine and optionally save the report."""
    engine = InsightEngine(db_path=args.db)
    try:
        results = engine.run_all(table_name=args.table, n_clusters=args.clusters)
        report = generate_summary_report(results, table_name=args.table)
        print(report)
        if args.output:
            Path(args.output).write_text(report, encoding="utf-8")
            print(f"\nReport saved to {args.output}")
    finally:
        engine.close()


def cmd_schema(args: argparse.Namespace) -> None:
    """Print table schema(s) from DuckDB."""
    db_path = args.db or settings.db_file
    if not Path(db_path).exists():
        print(f"Database not found: {db_path}", file=sys.stderr)
        sys.exit(1)
    db = DuckDBManager(str(db_path))
    for name in db.table_names():
        print(f"--- Table: {name} ---")
        print(db.table_schema(name))
        print()
    db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Data Agent: ingest, query, and insights")
    parser.add_argument("--db", type=str, default=None, help="Path to DuckDB file")
    sub = parser.add_subparsers(dest="command", required=True)

    # ingest
    p_ingest = sub.add_parser("ingest", help="Load a file or folder of data and write to DuckDB")
    p_ingest.add_argument(
        "input",
        type=str,
        help="Path to a CSV/Excel/Parquet file, or to a folder containing such files",
    )
    p_ingest.add_argument("--table", type=str, default="main", help="Table name (single table or default when combine=single)")
    p_ingest.add_argument(
        "--combine",
        type=str,
        choices=[COMBINE_SINGLE, COMBINE_PER_FILE],
        default=COMBINE_SINGLE,
        help="For folder: single = one table (all files concatenated); per_file = one table per file",
    )
    p_ingest.add_argument("--recursive", action="store_true", help="For folder: include files in subfolders")
    p_ingest.add_argument("--no-clean", action="store_true", help="Skip cleaning step (slow path only)")
    p_ingest.add_argument("--slow", action="store_true", help="Use Dask pipeline instead of DuckDB native reader")
    p_ingest.set_defaults(func=cmd_ingest)

    # query
    p_query = sub.add_parser("query", help="Natural language query (requires Gemini or OpenAI API key)")
    p_query.add_argument("question", type=str, nargs="+", help="Question (words joined)")
    p_query.add_argument("--model", type=str, default=None, help="Model name (e.g. gemini-2.0-flash-lite)")
    p_query.add_argument("--verbose", action="store_true", help="Verbose agent output")
    p_query.set_defaults(func=cmd_query)

    # insights
    p_insights = sub.add_parser("insights", help="Run automated insight engine and report")
    p_insights.add_argument("--table", type=str, default="main", help="Table name")
    p_insights.add_argument("--clusters", type=int, default=5, help="K-means clusters")
    p_insights.add_argument("--output", type=str, default=None, help="Save report to file")
    p_insights.set_defaults(func=cmd_insights)

    # schema
    p_schema = sub.add_parser("schema", help="Show DuckDB table schema(s)")
    p_schema.set_defaults(func=cmd_schema)

    args = parser.parse_args()
    if args.command == "query":
        args.question = " ".join(args.question)
    args.func(args)


if __name__ == "__main__":
    main()

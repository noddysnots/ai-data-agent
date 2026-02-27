"""
AI agent: LangChain SQL agent over DuckDB for natural language queries and insights.
"""

from .sql_agent import create_sql_agent_for_duckdb, run_query

create_sql_agent = create_sql_agent_for_duckdb

__all__ = ["create_sql_agent", "create_sql_agent_for_duckdb", "run_query"]

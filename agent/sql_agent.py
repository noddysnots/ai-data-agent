"""
LangChain SQL Agent: natural language -> SQL -> DuckDB -> insights and explanations.
Supports Google Gemini (with automatic fallback) and OpenAI.
"""

from pathlib import Path
from typing import Any, List, Optional, Union

from langchain_community.agent_toolkits.sql.base import create_sql_agent
from langchain_community.utilities.sql_database import SQLDatabase

from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


def _get_duckdb_uri(db_path: Union[str, Path]) -> str:
    """Return SQLAlchemy-style URI for DuckDB."""
    path = Path(db_path).resolve()
    return f"duckdb:///{path.as_posix()}"


def _get_gemini_model_chain() -> List[str]:
    """
    Build the ordered list of Gemini models to try.
    Primary model first, then fallbacks from config.
    """
    primary = settings.gemini_model
    fallbacks = [
        m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()
    ]
    chain = [primary]
    for m in fallbacks:
        if m not in chain:
            chain.append(m)
    return chain


def _build_gemini_llm(model: str, api_key: str, temperature: float = 0.0):
    """Build a single Gemini LLM instance."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=model,
        temperature=temperature,
        google_api_key=api_key,
    )


def _build_llm(
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.0,
):
    """
    Build an LLM instance. For Gemini, returns the requested model
    (or primary from config). Fallback logic is in run_query().
    """
    provider = (provider or settings.llm_provider).lower()

    if provider == "gemini":
        key = api_key or settings.google_api_key
        if not key:
            raise ValueError(
                "Google API key required. Set GOOGLE_API_KEY or DATA_AGENT_GOOGLE_API_KEY in your .env file."
            )
        chosen = model or settings.gemini_model
        llm = _build_gemini_llm(chosen, key, temperature)
        logger.info("Using Gemini model: %s", chosen)
        return llm

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        key = api_key or settings.openai_api_key
        if not key:
            raise ValueError(
                "OpenAI API key required. Set OPENAI_API_KEY or DATA_AGENT_OPENAI_API_KEY in your .env file."
            )
        llm = ChatOpenAI(
            model=model or settings.openai_model,
            temperature=temperature,
            api_key=key,
        )
        logger.info("Using OpenAI model: %s", model or settings.openai_model)
        return llm

    raise ValueError(f"Unknown LLM provider: {provider}. Use 'gemini' or 'openai'.")


def _is_retriable_api_error(exc: Exception) -> bool:
    """Check if an exception is a rate limit, quota, or transient API error worth retrying on another model."""
    msg = str(exc).lower()
    return any(keyword in msg for keyword in [
        "429", "resource_exhausted", "quota", "rate_limit", "rate limit",
        "500", "internal", "503", "service_unavailable", "overloaded",
    ])


def create_sql_agent_for_duckdb(
    db_path: Optional[Union[str, Path]] = None,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.0,
    max_iterations: int = 15,
    verbose: bool = False,
):
    """
    Create a LangChain SQL agent backed by DuckDB.
    """
    db_path = db_path or settings.db_file
    if not Path(db_path).exists():
        raise FileNotFoundError(f"DuckDB file not found: {db_path}. Run the pipeline first.")

    uri = _get_duckdb_uri(db_path)
    db = SQLDatabase.from_uri(uri)
    llm = _build_llm(
        provider=provider,
        api_key=api_key,
        model=model,
        temperature=temperature,
    )
    agent = create_sql_agent(
        llm=llm,
        db=db,
        agent_type="tool-calling",
        max_iterations=max_iterations,
        verbose=verbose,
        handle_parsing_errors=True,
    )
    return agent


def _normalize_output(result: dict) -> str:
    """
    Ensure the agent output is always a plain string.
    Gemini sometimes returns a list of content blocks like:
    [{'type': 'text', 'text': '...'}, ...] instead of a string.
    """
    output = result.get("output", "")
    logger.debug("Raw agent result keys: %s", list(result.keys()))
    logger.debug("Raw output type: %s, value preview: %s",
                 type(output).__name__, repr(str(output)[:200]))
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        parts = []
        for item in output:
            if isinstance(item, dict) and "text" in item:
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
            else:
                parts.append(str(item))
        joined = "\n".join(parts)
        logger.info("Normalized list output to string (len=%d)", len(joined))
        return joined
    return str(output)


def run_query(
    question: str,
    db_path: Optional[Union[str, Path]] = None,
    **agent_kwargs: Any,
) -> str:
    """
    Run a natural language question against the DuckDB-backed SQL agent.

    For Gemini: automatically falls back through available models if
    the current model's quota is exhausted (429 RESOURCE_EXHAUSTED).
    Order: gemini-2.5-flash -> gemini-2.0-flash -> gemini-2.5-flash-lite
           -> gemini-3-flash-preview -> gemini-2.0-flash-lite
    """
    provider = (agent_kwargs.get("provider") or settings.llm_provider).lower()
    explicit_model = agent_kwargs.get("model")

    # If user specified a model or using OpenAI, no fallback — just run it
    if explicit_model or provider != "gemini":
        agent = create_sql_agent_for_duckdb(db_path=db_path, **agent_kwargs)
        result = agent.invoke({"input": question})
        return _normalize_output(result)

    # Gemini with automatic fallback
    model_chain = _get_gemini_model_chain()
    last_error = None

    for model_name in model_chain:
        try:
            kwargs = {**agent_kwargs, "model": model_name}
            agent = create_sql_agent_for_duckdb(db_path=db_path, **kwargs)
            result = agent.invoke({"input": question})
            return _normalize_output(result)
        except Exception as e:
            if _is_retriable_api_error(e):
                logger.warning(
                    "Model %s failed (%s), trying next model...",
                    model_name,
                    type(e).__name__,
                )
                last_error = e
                continue
            raise

    raise RuntimeError(
        f"All Gemini models are unavailable (quota exhausted or API errors). "
        f"Models tried: {model_chain}.\n\n"
        f"Last error: {last_error}\n\n"
        "The free tier has per-minute and per-day limits. "
        "Wait 1-2 minutes and try again, or generate a new API key at "
        "https://aistudio.google.com/apikey"
    )

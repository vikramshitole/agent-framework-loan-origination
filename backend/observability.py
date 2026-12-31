"""
Observability and telemetry module for LoanFlow AI.

Provides:
- Structured logging (console + JSON)
- Azure Monitor Application Insights integration
- Microsoft Agent Framework native OTel integration
  (configure_otel_providers + get_tracer from agent_framework.observability)
- Correlation ID tracking for distributed tracing
- Performance metrics collection

OTel setup follows the pattern from:
  microsoft/agent-framework samples/02-agents/observability/agent_observability.py
"""

import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Optional

from opentelemetry.trace import SpanKind
from opentelemetry.trace.span import format_trace_id

# Environment configuration
ENVIRONMENT = os.environ.get("ENVIRONMENT", "development")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
LOG_FORMAT = os.environ.get("LOG_FORMAT", "text")  # "text" or "json"
AZURE_INSTRUMENTATION_KEY = os.environ.get("AZURE_INSTRUMENTATION_KEY", "")
ENABLE_SENSITIVE_DATA = os.environ.get("OTEL_ENABLE_SENSITIVE_DATA", "false").lower() == "true"

# Global context for correlation IDs
_context: Dict[str, Any] = {"correlation_id": None, "application_id": None}


def get_correlation_id() -> str:
    """Get or create correlation ID for current context."""
    if _context["correlation_id"] is None:
        _context["correlation_id"] = str(uuid.uuid4())[:8]
    return _context["correlation_id"]


def set_correlation_id(correlation_id: str) -> None:
    """Set correlation ID for current context."""
    _context["correlation_id"] = correlation_id


def set_application_id(application_id: str) -> None:
    """Set application ID for current context."""
    _context["application_id"] = application_id


class JSONFormatter(logging.Formatter):
    """Format logs as JSON for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": get_correlation_id(),
        }

        if _context["application_id"]:
            log_obj["application_id"] = _context["application_id"]

        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)

        # Add custom fields if present in record
        if hasattr(record, "_fields"):
            log_obj.update(record._fields)

        return json.dumps(log_obj)


class ColoredFormatter(logging.Formatter):
    """Format logs with colors for console output."""

    COLORS = {
        "DEBUG": "\033[36m",  # Cyan
        "INFO": "\033[32m",   # Green
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[41m",  # Red background
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        correlation_id = get_correlation_id()

        base_msg = (
            f"{color}[{record.levelname:8}]{self.RESET} "
            f"[{correlation_id}] "
            f"{record.getMessage()}"
        )

        if record.exc_info:
            base_msg += f"\n{self.formatException(record.exc_info)}"

        if hasattr(record, "_fields"):
            fields = record._fields
            for key, value in fields.items():
                base_msg += f"\n  {key}: {value}"

        return base_msg


def _setup_logging() -> logging.Logger:
    """Initialize Python logging for console output."""
    logger = logging.getLogger("loanflow")
    logger.setLevel(getattr(logging, LOG_LEVEL.upper(), logging.INFO))

    # Remove existing handlers
    logger.handlers.clear()

    # Console handler
    console_handler = logging.StreamHandler()
    if LOG_FORMAT == "json":
        formatter = JSONFormatter()
    else:
        formatter = ColoredFormatter()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


def _setup_azure_monitor() -> Optional[Any]:
    """Initialize Azure Monitor Application Insights client.

    Returns None if no instrumentation key is configured.
    """
    connection_string = _app_insights_connection_string()
    if not connection_string:
        return None

    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(connection_string=connection_string)
        from opentelemetry.trace import get_tracer as otel_get_tracer

        tracer = otel_get_tracer(__name__)
        return tracer
    except ImportError:
        logging.warning("Azure Monitor SDK not installed. Skipping Application Insights setup.")
        return None
    except ValueError as exc:
        # Bad telemetry config must not take the app (or an eval run) down.
        logging.warning("Invalid Application Insights connection string, telemetry disabled: %s", exc)
        return None


def _app_insights_connection_string() -> str:
    """Build the connection string from whichever form is configured.

    Accepts APPLICATIONINSIGHTS_CONNECTION_STRING (the standard variable), or
    AZURE_INSTRUMENTATION_KEY holding either a full connection string
    ("InstrumentationKey=...;IngestionEndpoint=...") or just the bare key GUID.
    """
    value = (os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
             or AZURE_INSTRUMENTATION_KEY).strip().strip('"').strip("'")
    if not value:
        return ""
    if "=" in value:  # already a connection string
        return value
    return f"InstrumentationKey={value}"


def _setup_agent_framework_otel() -> Any:
    """Initialize Microsoft Agent Framework native OTel providers.

    Pattern from: agent_framework.observability.configure_otel_providers
    This enables tracing, logging, and metrics for all Agent.run() calls
    automatically — LLM calls, tool invocations, and orchestration spans
    are captured without manual instrumentation.

    Environment variables (set in .env or agent.yaml):
      OTEL_EXPORTER_OTLP_ENDPOINT   — OTLP collector URL (e.g. http://localhost:4317)
      OTEL_SERVICE_NAME              — service name in traces (default: loanflow-ai)
      OTEL_ENABLE_SENSITIVE_DATA     — true to include prompts/completions in spans
    """
    try:
        from agent_framework.observability import (
            configure_otel_providers,
            get_tracer as af_get_tracer,
        )

        # Enable console exporters in development for instant visibility
        enable_console = ENVIRONMENT == "development"

        configure_otel_providers(
            enable_sensitive_data=ENABLE_SENSITIVE_DATA,
            enable_console_exporters=enable_console,
        )

        tracer = af_get_tracer("loanflow-ai")
        logging.getLogger("loanflow").info(
            "Agent Framework OTel providers configured "
            f"(console={enable_console}, sensitive_data={ENABLE_SENSITIVE_DATA})"
        )
        return tracer
    except ImportError:
        logging.getLogger("loanflow").warning(
            "agent_framework.observability not available. "
            "Install agent-framework-core>=1.0.0 for native OTel."
        )
        return None
    except Exception as e:
        logging.getLogger("loanflow").warning(f"Agent Framework OTel setup failed: {e}")
        return None


# Initialize logging
logger = _setup_logging()

# Initialize Azure Monitor (if configured)
azure_tracer = _setup_azure_monitor()

# Initialize Agent Framework native OTel (captures LLM calls, tool calls, orchestration)
af_tracer = _setup_agent_framework_otel()

# Prefer agent framework tracer for spans; fall back to Azure tracer
active_tracer = af_tracer or azure_tracer


def log_event(
    event_type: str,
    agent_name: str = "",
    model: str = "",
    duration_ms: Optional[float] = None,
    status: str = "success",
    details: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> None:
    """Log a structured event.

    Args:
        event_type: Type of event (llm_call, tool_call, stage_transition, error)
        agent_name: Name of the agent/component
        model: Model name (for LLM calls)
        duration_ms: Duration in milliseconds (if applicable)
        status: Status (success, error, pending)
        details: Additional details as dict
        kwargs: Additional keyword arguments
    """
    record = logging.LogRecord(
        name="loanflow",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg=f"{event_type}: {agent_name}",
        args=(),
        exc_info=None,
    )

    log_data = {
        "event_type": event_type,
        "agent_name": agent_name,
        "model": model,
        "status": status,
    }

    if duration_ms is not None:
        log_data["duration_ms"] = round(duration_ms, 2)

    if _context["application_id"]:
        log_data["application_id"] = _context["application_id"]

    if details:
        log_data["details"] = details

    log_data.update(kwargs)
    record._fields = log_data

    logger.handle(record)

    # Also send to OTel tracer if configured
    if active_tracer:
        _send_to_otel(event_type, log_data)


def log_llm_call(
    agent_name: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    duration_ms: float,
    status: str = "success",
    error: Optional[str] = None,
) -> None:
    """Log an LLM API call."""
    log_event(
        event_type="llm_call",
        agent_name=agent_name,
        model=model,
        duration_ms=duration_ms,
        status=status,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        error=error,
    )


def log_tool_call(
    tool_name: str,
    params: Dict[str, Any],
    duration_ms: float,
    status: str = "success",
    result: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    """Log a tool/service call."""
    log_event(
        event_type="tool_call",
        agent_name=tool_name,
        duration_ms=duration_ms,
        status=status,
        params=params,
        result=result,
        error=error,
    )


def log_stage_transition(
    stage: str,
    status: str,
    application_id: str,
    duration_ms: Optional[float] = None,
    details: Optional[str] = None,
) -> None:
    """Log a pipeline stage transition."""
    set_application_id(application_id)
    log_event(
        event_type="stage_transition",
        agent_name=stage,
        duration_ms=duration_ms,
        status=status,
        detail=details,
    )


def log_error(
    error_type: str,
    message: str,
    exception: Optional[Exception] = None,
    context: Optional[Dict[str, Any]] = None,
) -> None:
    """Log an error event."""
    error_msg = f"{error_type}: {message}"
    if exception:
        error_msg += f" ({str(exception)})"

    log_event(
        event_type="error",
        agent_name=error_type,
        status="error",
        message=message,
        exception_type=type(exception).__name__ if exception else "",
        exception_msg=str(exception) if exception else "",
        context=context or {},
    )


@contextmanager
def log_timing(event_type: str, agent_name: str, **kwargs: Any):
    """Context manager for timing operations and logging.

    Usage:
        with log_timing("tool_call", "kyc_verification", params=params):
            # do work
            pass
    """
    start = time.time()
    try:
        yield
        duration_ms = (time.time() - start) * 1000
        log_event(event_type, agent_name, duration_ms=duration_ms, status="success", **kwargs)
    except Exception as e:
        duration_ms = (time.time() - start) * 1000
        log_error(
            error_type=agent_name,
            message=str(e),
            exception=e,
            context={"event_type": event_type, "duration_ms": duration_ms},
        )
        raise


def _send_to_otel(event_type: str, log_data: Dict[str, Any]) -> None:
    """Send event as an OTel span (Agent Framework or Azure Monitor tracer)."""
    if not active_tracer:
        return

    try:
        with active_tracer.start_as_current_span(
            event_type, kind=SpanKind.INTERNAL
        ) as span:
            for key, value in log_data.items():
                if isinstance(value, (str, int, float, bool)):
                    span.set_attribute(f"loanflow.{key}", value)
            # Add correlation ID as span attribute
            span.set_attribute("loanflow.correlation_id", get_correlation_id())
    except Exception as e:
        logger.warning(f"Failed to send event to OTel: {e}")


@contextmanager
def trace_span(name: str, kind: SpanKind = SpanKind.INTERNAL, **attributes: Any):
    """Create an OTel span for manual tracing in orchestrator code.

    Usage:
        with trace_span("concurrent_verification", agent_count=3):
            results = await workflow.run(...)

    Prints trace ID to console for easy lookup in your OTel backend.
    """
    if active_tracer:
        with active_tracer.start_as_current_span(name, kind=kind) as span:
            trace_id = format_trace_id(span.get_span_context().trace_id)
            logger.info(f"Trace {name} started — Trace ID: {trace_id}")
            for k, v in attributes.items():
                if isinstance(v, (str, int, float, bool)):
                    span.set_attribute(f"loanflow.{k}", v)
            yield span
            logger.info(f"Trace {name} completed — Trace ID: {trace_id}")
    else:
        yield None

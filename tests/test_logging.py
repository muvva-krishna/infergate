from __future__ import annotations

import json
import logging

from ai_gateway.observability.logging import JsonFormatter, configure_logging


def test_json_formatter_outputs_valid_json() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="ai_gateway.http",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="http_request",
        args=(),
        exc_info=None,
    )
    record.method = "GET"
    record.status_code = 200
    parsed = json.loads(formatter.format(record))
    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "ai_gateway.http"
    assert parsed["message"] == "http_request"
    assert parsed["method"] == "GET"
    assert parsed["status_code"] == 200
    assert "timestamp" in parsed


def test_configure_logging_switches_formats() -> None:
    configure_logging(level="DEBUG", log_format="json")
    root = logging.getLogger()
    assert root.level == logging.DEBUG
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonFormatter)

    configure_logging(level="WARNING", log_format="text")
    assert root.level == logging.WARNING
    assert not isinstance(root.handlers[0].formatter, JsonFormatter)

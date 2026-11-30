from __future__ import annotations

import json
import logging
import sys

import httpx
import pytest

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


def test_configure_logging_switches_formats_and_uses_stderr() -> None:
    configure_logging(level="DEBUG", log_format="json")
    root = logging.getLogger()
    assert root.level == logging.DEBUG
    assert len(root.handlers) == 1
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    assert handler.stream is sys.stderr
    assert isinstance(handler.formatter, JsonFormatter)

    configure_logging(level="WARNING", log_format="text")
    assert root.level == logging.WARNING
    assert isinstance(root.handlers[0], logging.StreamHandler)
    assert root.handlers[0].stream is sys.stderr
    assert not isinstance(root.handlers[0].formatter, JsonFormatter)


async def test_http_request_logging_middleware(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="ai_gateway.http"):
        r = await client.post(
            "/v1/chat/completions",
            json={"model": "chat-default", "messages": [{"role": "user", "content": "hi"}]},
        )
        health = await client.get("/health")
    assert r.status_code == 200
    assert health.status_code == 200

    http_records = [rec for rec in caplog.records if rec.name == "ai_gateway.http"]
    chat_rec = next(
        rec for rec in http_records if getattr(rec, "path", None) == "/v1/chat/completions"
    )
    assert chat_rec.levelno == logging.INFO
    assert getattr(chat_rec, "method", None) == "POST"
    assert getattr(chat_rec, "status_code", None) == 200
    assert getattr(chat_rec, "request_id", None) == r.headers["x-request-id"]
    assert isinstance(getattr(chat_rec, "latency_ms", None), float)

    health_rec = next(rec for rec in http_records if getattr(rec, "path", None) == "/health")
    assert health_rec.levelno == logging.DEBUG

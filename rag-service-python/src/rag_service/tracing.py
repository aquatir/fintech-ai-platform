from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from rag_service.config import Settings


def is_tracing_enabled(settings: Settings) -> bool:
    return bool(settings.langfuse_enabled and settings.langfuse_secret_key)


def langfuse_headers(settings: Settings) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.langfuse_secret_key}",
        "langfuse-project-id": settings.langfuse_project_id,
        "x-langfuse-ingestion-version": "4",
    }


def build_tracer_provider(settings: Settings) -> TracerProvider:
    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    endpoint = (
        f"{settings.langfuse_base_url.rstrip('/')}/api/public/otel/v1/traces"
    )
    exporter = OTLPSpanExporter(
        endpoint=endpoint,
        headers=langfuse_headers(settings),
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def configure_tracing(app: FastAPI, settings: Settings) -> TracerProvider | None:
    if not is_tracing_enabled(settings):
        return None

    provider = build_tracer_provider(settings)
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
    return provider


def json_attr(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)

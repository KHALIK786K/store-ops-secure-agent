from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from store_ops_agent.config import settings

_configured = False


def configure_telemetry() -> None:
    global _configured
    if _configured:
        return
    resource = Resource.create({"service.name": "northwind-store-ops-agent", "service.namespace": "northwind"})
    provider = TracerProvider(resource=resource)
    if settings.otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_endpoint)))
    elif settings.app_insights_connection_string:
        try:
            from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
            provider.add_span_processor(BatchSpanProcessor(AzureMonitorTraceExporter(connection_string=settings.app_insights_connection_string)))
        except ImportError:
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _configured = True


def get_tracer(name: str):
    configure_telemetry()
    return trace.get_tracer(name)

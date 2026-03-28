"""OpenTelemetry integration for distributed tracing and observability."""

import os
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Fallback fake tracer mechanism in case OTEL is completely broken in environment
class FakeSpan:
    def __enter__(self): return self
    def __exit__(self, exc_type, exc_val, exc_tb): pass
    def set_attribute(self, *args, **kwargs): pass
    def record_exception(self, *args, **kwargs): pass

class FakeTracer:
    def start_as_current_span(self, name: str, *args, **kwargs):
        return FakeSpan()

def _init_telemetry():
    """Initialize OpenTelemetry providers and exporters."""
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME

        resource = Resource(attributes={
            SERVICE_NAME: "chemconsensus-engine"
        })

        provider = TracerProvider(resource=resource)

        otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        if otlp_endpoint:
            processor = BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint))
        else:
            # Fallback to local console debugging
            processor = BatchSpanProcessor(ConsoleSpanExporter())

        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        logger.info(f"OpenTelemetry Tracer initialized. OTLP Endpoint: {otlp_endpoint or 'Console'}")
        return True
    except ImportError:
        logger.warning("opentelemetry packages not fully installed. Falling back to FakeTracer.")
        return False

_initialized = _init_telemetry()

def get_tracer(module_name: str):
    """Obtain a tracer for the given module."""
    if _initialized:
        from opentelemetry import trace
        return trace.get_tracer(module_name)
    return FakeTracer()

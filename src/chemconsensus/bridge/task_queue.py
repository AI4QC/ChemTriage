"""Celery Task Queue for ChemConsensus asynchronous processing."""

import os
import asyncio
from celery import Celery

REDIS_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "chemconsensus_tasks",
    broker=REDIS_URL,
    backend=REDIS_URL
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
)

@celery_app.task(bind=True, name="run_simulation_task", max_retries=3)
def run_simulation_task(self, steps_data: list[dict], m_total_g: float, iterations: int = 100, engine: str | None = None, span_context: dict | None = None):
    """Run simulation in a background Celery worker instead of the main asyncio loop."""
    from chemconsensus.tools.simulator import run_simulation
    from chemconsensus.telemetry import get_tracer
    tracer = get_tracer("chemconsensus.tasks")
    
    # Trace propagation (simple manual pass)
    with tracer.start_as_current_span("run_simulation_task", context=span_context) as span:
        span.set_attribute("iterations", iterations)
        try:
            # Celery workers run in a synchronous context; use asyncio.run() safely.
            # If a running loop exists (e.g. nested call), fall back to a new thread.
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            coro = run_simulation(steps_data=steps_data, m_total_g=m_total_g, iterations=iterations, engine=engine)
            if loop is not None and loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(asyncio.run, coro)
                    return future.result()
            else:
                return asyncio.run(coro)
        except Exception as exc:
            span.record_exception(exc)
            self.retry(exc=exc, countdown=5)
            raise

@celery_app.task(bind=True, name="prefetch_reagents_task", max_retries=1)
def prefetch_reagents_task(self, reagent_names: list[str]):
    """Background prefetch of reagent physical data."""
    from chemconsensus.tools.reagent_cache import get_reagent_cache
    cache = get_reagent_cache()
    try:
        cache.prefetch(reagent_names)
    except Exception as e:
        self.retry(exc=e, countdown=2)

@celery_app.task(bind=True, name="run_calibration_task", max_retries=2)
def run_calibration_task(self, plan_data: dict, model: str | None = None):
    """Run calibration agent evaluation in the background."""
    from chemconsensus.agents.calibration import CalibrationAgent
    from chemconsensus.config import Config
    from chemconsensus.models.schemas import SynthesisPlan
    
    # Reconstruct from JSON-serializable dict
    plan = SynthesisPlan(**plan_data)
    agent = CalibrationAgent(Config())
    try:
        return asyncio.run(agent.arun(plan, model=model))
    except Exception as exc:
        self.retry(exc=exc, countdown=5)
        raise

"""Compatibility import for the queue worker's workflow router."""
from .workflows.orchestrator import run_job

__all__ = ["run_job"]

"""The operator: stores telemetry, runs the detector on what was stored, raises alerts."""

from .station import OperatorStation, make_run_info

__all__ = ["OperatorStation", "make_run_info"]

"""Prefect serve entrypoint for UI-triggerable ETL deployments.

This module registers and serves the `appflow_etl_flow` so it can be started
from the Prefect UI without requiring manual CLI execution each time.
"""

from __future__ import annotations

from app.etl.runner.appflow_prefect_flow import appflow_etl_flow


if __name__ == "__main__":
    appflow_etl_flow.serve(
        name="appflow-etl-manual",
        tags=["etl", "manual"],
    )

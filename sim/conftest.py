"""Tests never write to a real ClickHouse service, whatever the local .env says."""

import os

os.environ["SIM_FORCE_MEMORY_STORE"] = "1"

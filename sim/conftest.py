"""Tests never write to a real ClickHouse service, whatever the local .env says, and never call
the Mistral API (an empty key makes ``agent = "auto"`` pick the local stub)."""

import os

os.environ["SIM_FORCE_MEMORY_STORE"] = "1"
os.environ["MISTRAL_API_KEY"] = ""

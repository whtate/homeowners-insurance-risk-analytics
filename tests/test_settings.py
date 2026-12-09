"""Databricks profile name resolution: environment variable > git-ignored .env > DEFAULT (no hard-coded name)."""
from __future__ import annotations

from src import settings


def test_profile_resolution_order(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setattr(settings, "ENV_FILE", env_file)
    monkeypatch.delenv("DATABRICKS_CONFIG_PROFILE", raising=False)
    assert settings.databricks_profile() == "DEFAULT"                 # nothing configured

    env_file.write_text("# comment\nOTHER=x\nDATABRICKS_CONFIG_PROFILE = my-local-profile\n", encoding="utf-8")
    assert settings.databricks_profile() == "my-local-profile"        # git-ignored .env

    monkeypatch.setenv("DATABRICKS_CONFIG_PROFILE", "from-env")
    assert settings.databricks_profile() == "from-env"                # environment variable wins

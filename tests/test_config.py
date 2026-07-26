"""Tests for core/config.py — configuration loading, validation, and precedence."""

import os
from pathlib import Path

import pytest

from core.config import (
    Configuration,
    ConfigurationError,
    ENV_API_KEY,
    ENV_MODEL,
    ENV_PROVIDER,
    load_config,
)


@pytest.fixture
def config_yaml(tmp_path: Path) -> Path:
    """Create a minimal valid config YAML file."""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "provider: anthropic\n"
        "model: claude-3-5-sonnet\n"
        "api_key: file-key-123\n"
        "scenario_file: scenarios/airdrop_alpha.yaml\n"
    )
    return cfg


@pytest.fixture
def _clean_env(monkeypatch: pytest.MonkeyPatch):
    """Ensure simulation env vars are unset before each test."""
    monkeypatch.delenv(ENV_PROVIDER, raising=False)
    monkeypatch.delenv(ENV_MODEL, raising=False)
    monkeypatch.delenv(ENV_API_KEY, raising=False)


class TestLoadConfigFromYAML:
    """Tests for loading config from a YAML file."""

    @pytest.mark.usefixtures("_clean_env")
    def test_loads_all_fields_from_yaml(self, config_yaml: Path):
        cfg = load_config(config_path=config_yaml)
        assert cfg.provider == "anthropic"
        assert cfg.model == "claude-3-5-sonnet"
        assert cfg.api_key == "file-key-123"
        assert cfg.scenario_file == Path("scenarios/airdrop_alpha.yaml")

    @pytest.mark.usefixtures("_clean_env")
    def test_extra_fields_preserved(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text(
            "provider: openai\n"
            "model: gpt-4\n"
            "api_key: key-456\n"
            "custom_setting: 42\n"
        )
        cfg = load_config(config_path=cfg_file)
        assert cfg.extra == {"custom_setting": 42}

    @pytest.mark.usefixtures("_clean_env")
    def test_missing_file_raises(self, tmp_path: Path):
        missing = tmp_path / "nonexistent.yaml"
        with pytest.raises(ConfigurationError, match="not found"):
            load_config(config_path=missing)

    @pytest.mark.usefixtures("_clean_env")
    def test_invalid_yaml_raises(self, tmp_path: Path):
        bad = tmp_path / "bad.yaml"
        bad.write_text(":\n  - [\n")
        with pytest.raises(ConfigurationError, match="Failed to parse"):
            load_config(config_path=bad)

    @pytest.mark.usefixtures("_clean_env")
    def test_non_mapping_yaml_raises(self, tmp_path: Path):
        bad = tmp_path / "list.yaml"
        bad.write_text("- one\n- two\n")
        with pytest.raises(ConfigurationError, match="YAML mapping"):
            load_config(config_path=bad)


class TestEnvVarPrecedence:
    """Tests that environment variables override config file values."""

    def test_env_overrides_provider(self, config_yaml: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv(ENV_PROVIDER, "openai")
        monkeypatch.delenv(ENV_MODEL, raising=False)
        monkeypatch.delenv(ENV_API_KEY, raising=False)

        cfg = load_config(config_path=config_yaml)
        assert cfg.provider == "openai"
        # Other fields come from file
        assert cfg.model == "claude-3-5-sonnet"
        assert cfg.api_key == "file-key-123"

    def test_env_overrides_model(self, config_yaml: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv(ENV_PROVIDER, raising=False)
        monkeypatch.setenv(ENV_MODEL, "gpt-4o")
        monkeypatch.delenv(ENV_API_KEY, raising=False)

        cfg = load_config(config_path=config_yaml)
        assert cfg.model == "gpt-4o"

    def test_env_overrides_api_key(self, config_yaml: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv(ENV_PROVIDER, raising=False)
        monkeypatch.delenv(ENV_MODEL, raising=False)
        monkeypatch.setenv(ENV_API_KEY, "env-secret-key")

        cfg = load_config(config_path=config_yaml)
        assert cfg.api_key == "env-secret-key"

    def test_all_env_vars_override_file(self, config_yaml: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv(ENV_PROVIDER, "env-provider")
        monkeypatch.setenv(ENV_MODEL, "env-model")
        monkeypatch.setenv(ENV_API_KEY, "env-key")

        cfg = load_config(config_path=config_yaml)
        assert cfg.provider == "env-provider"
        assert cfg.model == "env-model"
        assert cfg.api_key == "env-key"


class TestValidation:
    """Tests for required field validation."""

    @pytest.mark.usefixtures("_clean_env")
    def test_missing_provider_raises(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("model: gpt-4\napi_key: key\n")
        with pytest.raises(ConfigurationError, match="provider"):
            load_config(config_path=cfg_file)

    @pytest.mark.usefixtures("_clean_env")
    def test_missing_model_raises(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("provider: openai\napi_key: key\n")
        with pytest.raises(ConfigurationError, match="model"):
            load_config(config_path=cfg_file)

    @pytest.mark.usefixtures("_clean_env")
    def test_missing_api_key_raises(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("provider: openai\nmodel: gpt-4\n")
        with pytest.raises(ConfigurationError, match="api_key"):
            load_config(config_path=cfg_file)

    @pytest.mark.usefixtures("_clean_env")
    def test_all_missing_lists_all_fields(self, tmp_path: Path):
        cfg_file = tmp_path / "empty.yaml"
        cfg_file.write_text("{}\n")
        with pytest.raises(ConfigurationError) as exc_info:
            load_config(config_path=cfg_file)
        msg = str(exc_info.value)
        assert "provider" in msg
        assert "model" in msg
        assert "api_key" in msg

    @pytest.mark.usefixtures("_clean_env")
    def test_whitespace_only_values_are_invalid(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("provider: '  '\nmodel: gpt-4\napi_key: key\n")
        with pytest.raises(ConfigurationError, match="provider"):
            load_config(config_path=cfg_file)

    @pytest.mark.usefixtures("_clean_env")
    def test_no_config_file_no_env_raises(self):
        with pytest.raises(ConfigurationError):
            load_config(config_path=None)


class TestCLIScenario:
    """Tests for scenario file path from CLI arguments."""

    @pytest.mark.usefixtures("_clean_env")
    def test_cli_scenario_overrides_config(self, config_yaml: Path):
        cfg = load_config(
            config_path=config_yaml,
            cli_args=["--scenario", "scenarios/custom.yaml"],
        )
        assert cfg.scenario_file == Path("scenarios/custom.yaml")

    @pytest.mark.usefixtures("_clean_env")
    def test_config_scenario_used_when_no_cli(self, config_yaml: Path):
        cfg = load_config(config_path=config_yaml, cli_args=[])
        assert cfg.scenario_file == Path("scenarios/airdrop_alpha.yaml")

    @pytest.mark.usefixtures("_clean_env")
    def test_no_scenario_is_none(self, tmp_path: Path):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("provider: x\nmodel: y\napi_key: z\n")
        cfg = load_config(config_path=cfg_file, cli_args=[])
        assert cfg.scenario_file is None


class TestEnvOnlyConfig:
    """Tests for loading config purely from environment variables."""

    def test_env_vars_only_no_file(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv(ENV_PROVIDER, "anthropic")
        monkeypatch.setenv(ENV_MODEL, "claude-3")
        monkeypatch.setenv(ENV_API_KEY, "sk-abc")

        cfg = load_config(config_path=None)
        assert cfg.provider == "anthropic"
        assert cfg.model == "claude-3"
        assert cfg.api_key == "sk-abc"
        assert cfg.scenario_file is None

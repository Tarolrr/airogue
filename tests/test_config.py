"""Layered configuration."""
import pytest
import yaml

from config import EXAMPLE_CONFIG, AppConfig, ConfigError, load_config, parse_assignment


def write(path, data):
    path.write_text(yaml.safe_dump(data))
    return path


def test_defaults_without_any_file(tmp_path):
    cfg = load_config(env={}, cwd=tmp_path, load_dotenv=False)
    assert cfg.llm.provider == "offline"
    assert cfg.server.host == "127.0.0.1"
    assert cfg == AppConfig()


def test_precedence_file_then_env_then_override(tmp_path):
    project = write(tmp_path / "airogue.yaml", {"llm": {"provider": "openai", "temperature": 0.5}, "server": {"port": 9000}})
    explicit = write(tmp_path / "x.yaml", {"server": {"port": 9100}})
    env = {"XDG_CONFIG_HOME": str(tmp_path / "xdg"), "AIROGUE_SERVER__PORT": "9200", "AIROGUE_LLM__TEMPERATURE": "0.9"}
    cfg = load_config(str(explicit), ["server.port=9300"], env=env, cwd=tmp_path, load_dotenv=False)
    assert project.exists()
    assert cfg.llm.provider == "openai"  # project file
    assert cfg.llm.temperature == 0.9  # env beats file
    assert cfg.server.port == 9300  # explicit override beats everything


def test_user_file_is_lowest_file_layer(tmp_path):
    user = tmp_path / "xdg" / "airogue" / "config.yaml"
    user.parent.mkdir(parents=True)
    write(user, {"game": {"map_width": 40}, "server": {"port": 1111}})
    write(tmp_path / "airogue.yaml", {"server": {"port": 2222}})
    cfg = load_config(env={"XDG_CONFIG_HOME": str(tmp_path / "xdg")}, cwd=tmp_path, load_dotenv=False)
    assert (cfg.game.map_width, cfg.server.port) == (40, 2222)


def test_env_var_expansion_with_default(tmp_path):
    write(tmp_path / "airogue.yaml", {"server": {"host": "${BIND_IP:-10.0.0.1}", "auth_token": "${TOK}"}})
    cfg = load_config(env={"TOK": "secret"}, cwd=tmp_path, load_dotenv=False)
    assert cfg.server.host == "10.0.0.1"
    assert cfg.server.auth_token.get_secret_value() == "secret"


def test_unknown_key_is_rejected(tmp_path):
    write(tmp_path / "airogue.yaml", {"server": {"prot": 1}})
    with pytest.raises(ConfigError, match="prot"):
        load_config(env={}, cwd=tmp_path, load_dotenv=False)


def test_invalid_value_is_rejected():
    with pytest.raises(ConfigError, match="provider"):
        load_config(overrides=["llm.provider=gpt"], env={}, load_dotenv=False)


def test_missing_explicit_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(str(tmp_path / "nope.yaml"), env={}, cwd=tmp_path, load_dotenv=False)


def test_malformed_yaml_is_an_error(tmp_path):
    (tmp_path / "airogue.yaml").write_text("llm: [unclosed")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(env={}, cwd=tmp_path, load_dotenv=False)


def test_parse_assignment_types():
    assert parse_assignment("llm.acp.command=[a, b]") == {"llm": {"acp": {"command": ["a", "b"]}}}
    assert parse_assignment("game.seed=7") == {"game": {"seed": 7}}
    with pytest.raises(ConfigError):
        parse_assignment("novalue")


def test_secrets_are_redacted():
    cfg = load_config(overrides=["server.auth_token=hunter2", "llm.api_key=sk-abc"], env={}, load_dotenv=False)
    dumped = str(cfg.redacted())
    assert "hunter2" not in dumped and "sk-abc" not in dumped
    assert cfg.redacted()["server"]["auth_token"] == "***"
    assert "hunter2" not in repr(cfg)


def test_example_config_is_valid_and_matches_defaults(tmp_path):
    (tmp_path / "airogue.yaml").write_text(EXAMPLE_CONFIG)
    assert load_config(env={}, cwd=tmp_path, load_dotenv=False) == AppConfig()


def test_dotenv_does_not_override_existing_variables(tmp_path, monkeypatch):
    from config.loader import load_env_files

    (tmp_path / ".env").write_text("export FOO_A=from_file\nFOO_B='quoted'\n# c\n")
    monkeypatch.setenv("FOO_A", "already")
    monkeypatch.delenv("FOO_B", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    load_env_files(cwd=tmp_path)
    import os

    assert os.environ["FOO_A"] == "already" and os.environ["FOO_B"] == "quoted"
    monkeypatch.delenv("FOO_B")

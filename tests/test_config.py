"""用临时配置和模拟 HTTP 响应测试命令行，完全隔离本地凭据。"""

import os
import sys

import httpx
import pytest

from chronoforge import __main__ as cli
from chronoforge import config


@pytest.fixture
def env_file(monkeypatch, tmp_path):
    for name in ("OPENAI_API_KEY", "OPENAI_MODEL_ID", "OPENAI_MODEL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    monkeypatch.setattr(config, "ENV_FILE", path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: pytest.fail("禁止发起网络请求"))
    return path


def test_check_env_reads_project_file_without_printing_secrets(env_file, monkeypatch, capsys):
    env_file.write_text("OPENAI_API_KEY=private-test-value\nOPENAI_MODEL_ID=demo\n")
    subdir = env_file.parent / "other"
    subdir.mkdir()
    monkeypatch.chdir(subdir)
    monkeypatch.setattr(sys, "argv", ["chronoforge", "check-env"])
    cli.main()
    output = capsys.readouterr()
    assert "未发送网络请求" in output.out
    assert "private-test-value" not in output.out + output.err
    assert "OPENAI_API_KEY" not in os.environ


def test_environment_overrides_file_even_with_legacy_name(env_file, monkeypatch):
    env_file.write_text("OPENAI_API_KEY=file-key\nOPENAI_MODEL_ID=file-model\n")
    monkeypatch.setenv("OPENAI_API_KEY", "env-key")
    monkeypatch.setenv("OPENAI_MODEL", "env-model")
    settings = config.load_model_config()
    assert settings.model == "env-model"
    assert settings.api_key == "env-key"
    assert "env-key" not in repr(settings)
    assert settings.base_url == "https://api.openai.com/v1"


def test_missing_model_gives_actionable_error(env_file, monkeypatch, capsys):
    env_file.write_text("OPENAI_API_KEY=private-test-value\nOPENAI_MODEL_ID=  \n")
    monkeypatch.setattr(sys, "argv", ["chronoforge", "live"])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2
    output = capsys.readouterr()
    assert "OPENAI_MODEL_ID" in output.err
    assert "private-test-value" not in output.out + output.err


def test_inspect_does_not_read_dotenv(env_file, monkeypatch, capsys):
    monkeypatch.setattr(config, "dotenv_values", lambda *a, **kw: pytest.fail("离线模式不读配置"))
    monkeypatch.setattr(sys, "argv", ["chronoforge", "inspect"])
    cli.main()
    assert "search_papers" in capsys.readouterr().out


def test_live_passes_same_config_to_http_adapter(env_file, monkeypatch):
    env_file.write_text(
        "OPENAI_API_KEY=offline-test\nOPENAI_MODEL_ID=primary\nOPENAI_MODEL=legacy\n"
        "OPENAI_BASE_URL=https://example.invalid/v1/\n"
    )

    def fake_post(url, *, headers, json, timeout):
        assert url == "https://example.invalid/v1/chat/completions"
        assert headers["Authorization"] == "Bearer offline-test"
        assert json["model"] == "primary"
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    def fake_run(question, allowed_papers, complete):
        return [complete([{"role": "user", "content": question}], [])]

    monkeypatch.setattr(sys, "argv", ["chronoforge", "live"])
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(cli, "run_agent", fake_run)
    cli.main()
    assert "ok" in (env_file.parent / "artifacts/q01-live.json").read_text()

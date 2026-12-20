import pytest
from pydantic import ValidationError

from app.settings import ExtractionSettings, Settings


def test_extraction_config_is_server_only():
    config = ExtractionSettings(
        _env_file=None, gemini_api_key="private-test", tesseract_cmd="test-path"
    )
    assert "private-test" not in repr(config)
    assert config.tesseract_cmd == "test-path"
    with pytest.raises(ValidationError):
        ExtractionSettings(_env_file=None, gemini_model="https://example.invalid")


def settings(mode):
    return Settings(
        _env_file=None,
        db_host="db.invalid",
        db_name="example",
        db_port=5432,
        db_user="example-user",
        db_password="fake@:/?#%",
        db_sslmode=mode,
    )


def test_url_preserves_special_characters():
    config = settings("require")
    url = config.database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.password == "fake@:/?#%"
    assert url.query["sslmode"] == "require"
    assert "fake" not in repr(config)
    assert "fake" not in str(url)


@pytest.mark.parametrize("mode", ["disable", "prefer", "allow", ""])
def test_rejects_optional_tls(mode):
    with pytest.raises(ValidationError):
        settings(mode)

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import providers


def test_status_has_local_flag():
    st = providers.status()
    assert "local" in st
    assert isinstance(st["local"], bool)


def test_local_url_and_model_have_defaults():
    assert providers.LOCAL_URL.startswith("http://127.0.0.1")
    assert providers.LOCAL_MODEL

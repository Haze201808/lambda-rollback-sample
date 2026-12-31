import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

path = Path(__file__).parent.parent / "functions" / "v1_python" / "handler.py"
spec = importlib.util.spec_from_file_location("handler_v1", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

CONTEXT = SimpleNamespace(function_version="1")


@pytest.mark.parametrize("name", ["haze", "さいとうたろう", "あいうえおかきくけこ"])
def test_accepts_name(name):
    result = module.handler({"name": name}, CONTEXT)
    assert result["message"] == f"こんにちは、{name}さん"
    assert result["lambda_version"] == "1"


@pytest.mark.parametrize(
    "event", [None, {}, {"name": ""}, {"name": "  "}, {"name": 1}, {"name": "a" * 11}]
)
def test_rejects_invalid_name(event):
    with pytest.raises(ValueError):
        module.handler(event, CONTEXT)

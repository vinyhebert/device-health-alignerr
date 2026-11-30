import json

from app.storage import read_json, write_json


def test_read_json_returns_default_for_missing_file(tmp_path):
    payload = read_json(str(tmp_path / "missing.json"), {"default": True})

    assert payload == {"default": True}


def test_read_json_returns_file_payload(tmp_path):
    file_path = tmp_path / "payload.json"
    file_path.write_text(json.dumps({"camera": "cam-1"}), encoding="utf-8")

    payload = read_json(str(file_path), {})

    assert payload == {"camera": "cam-1"}


def test_write_json_creates_parent_directory_and_file(tmp_path):
    file_path = tmp_path / "nested" / "payload.json"

    write_json(str(file_path), {"status": "O"})

    assert json.loads(file_path.read_text(encoding="utf-8")) == {"status": "O"}


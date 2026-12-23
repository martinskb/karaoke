import json
import base64
import io
import os
import runpy
import tarfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_one_file_carries_the_code_and_the_house_key(tmp_path):
    for name in ("karaoke/__pycache__", "web", "ponte"):
        (tmp_path / name).mkdir(parents=True)
    for name in ("karaoke/app.py", "karaoke/__pycache__/x.pyc", "web/index.html", "ponte/requirements.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / "web" / "grande").write_bytes(os.urandom(30_000))  # força várias linhas
    make = runpy.run_path(str(ROOT / "ponte" / "pacote.py"))["make"]
    path = make(tmp_path, "10.0.0.5")
    key = (tmp_path / "data-computador" / "chave").read_text()
    assert path.stat().st_mode & 0o077 == 0
    text = path.read_text()
    assert "$" not in text  # o compose trocaria por variável
    service = yaml.safe_load(text)["services"]["karaoke"]
    assert service["environment"]["KARAOKE_CHAVE"] == key and "10.0.0.5" in service["command"]
    lines = service["build"]["dockerfile_inline"].splitlines()
    assert max(map(len, text.splitlines())) < 10_000  # o Kate quebra linhas maiores ao abrir
    payload = "".join(line.split()[2] for line in lines if line.startswith("RUN echo "))
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(payload))) as tar:
        names = tar.getnames()
    assert {"karaoke/app.py", "web/index.html", "ponte/requirements.txt"} <= set(names)
    assert not any("pycache" in n or "chave" in n for n in names)
    assert make(tmp_path, "10.0.0.5") and key == (tmp_path / "data-computador" / "chave").read_text()


def test_only_the_lyrics_door_goes_to_the_internet(tmp_path):
    for name in ("karaoke", "web", "ponte"):
        (tmp_path / name).mkdir()
    (tmp_path / "ponte" / "requirements.txt").write_text("x")
    make = runpy.run_path(str(ROOT / "ponte" / "pacote.py"))["make"]
    assert "internet" not in yaml.safe_load(make(tmp_path, "10.0.0.5").read_text())["services"]
    stack = yaml.safe_load(make(tmp_path, "10.0.0.5", internet=True).read_text())
    [site] = json.loads(stack["configs"]["serve"]["content"])["Web"].values()
    assert site["Handlers"] == {"/mcp": {"Proxy": "http://karaoke:8420/mcp"}}
    assert set(stack["volumes"]) == {"dados", "tailscale"} and not {"ports", "hostname"} & set(stack["services"]["internet"])

import runpy
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_has_the_code_and_the_stack_has_the_house_key(tmp_path):
    for name in ("karaoke", "web", "ponte"):
        (tmp_path / name).mkdir()
    for name in ("karaoke/app.py", "web/index.html", "ponte/Dockerfile", "ponte/requirements.txt"):
        (tmp_path / name).write_text("")
    (tmp_path / "karaoke" / "__pycache__").mkdir()
    (tmp_path / "karaoke" / "__pycache__" / "x.pyc").write_text("")
    make = runpy.run_path(str(ROOT / "ponte" / "pacote.py"))["make"]
    dist = make(tmp_path, "10.0.0.5")
    key = (tmp_path / "data-computador" / "chave").read_text()
    stack = (dist / "pilha.yml").read_text()
    assert key in stack and "10.0.0.5" in stack
    assert (dist / "pilha.yml").stat().st_mode & 0o077 == 0
    assert make(tmp_path, "10.0.0.5") and key == (tmp_path / "data-computador" / "chave").read_text()
    with tarfile.open(dist / "karaoke-ponte.tar.gz") as tar:
        names = tar.getnames()
    assert "Dockerfile" in names and "karaoke/app.py" in names
    assert not any("pycache" in n or "chave" in n for n in names)

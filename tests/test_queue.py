import pytest

from karaoke.queue import Full, Queue


def q(tmp_path):
    return Queue(tmp_path / "queue.json")


def test_limits_per_owner_and_total(tmp_path):
    queue = q(tmp_path)
    for _ in range(3):
        queue.add("s" * 11, "Bia", "dono-a")
    with pytest.raises(Full):
        queue.add("s" * 11, "Bia", "dono-a")
    for _ in range(17):
        queue.add("s" * 11, "PC", None)  # anfitrião não tem limite por dono
    with pytest.raises(Full):
        queue.add("s" * 11, "PC", None)


def test_guest_removes_only_own_and_view_hides_owners(tmp_path):
    queue = q(tmp_path)
    item = queue.add("a" * 11, "Bia", "dono-a")
    queue.add("a" * 11, "Leo", "dono-b")
    assert queue.remove(item["item"], "dono-b") is False
    view = queue.view("dono-b")
    assert [(v["name"], v["mine"]) for v in view] == [("Bia", False), ("Leo", True)]
    assert "dono-a" not in str(view)
    assert queue.remove(item["item"], "dono-a") is True


def test_persists_order_and_drops_deleted_song(tmp_path):
    queue = q(tmp_path)
    queue.add("a" * 11, "1", None)
    queue.add("b" * 11, "2", None)
    assert [v["name"] for v in q(tmp_path).view(None)] == ["1", "2"]
    queue.drop_song("a" * 11)
    assert [v["name"] for v in q(tmp_path).view(None)] == ["2"]

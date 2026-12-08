from __future__ import annotations

from app.history import ChatHistory


def test_history_round_trip(tmp_path):
    h = ChatHistory(tmp_path / "h.db")
    h.add("s1", "q1", "a1", [{"page": 1}])
    h.add("s1", "q2", "a2")
    h.add("s2", "other", "x")
    assert h.recent("s1", 5) == [("q1", "a1"), ("q2", "a2")]
    assert h.recent("s1", 1) == [("q2", "a2")]
    turns = h.get("s1")
    assert [t["question"] for t in turns] == ["q1", "q2"] and turns[0]["sources"] == [{"page": 1}]
    assert h.clear("s1") == 2
    assert h.get("s1") == [] and len(h.get("s2")) == 1


def test_history_survives_reopen(tmp_path):
    ChatHistory(tmp_path / "h.db").add("s", "q", "a")
    assert ChatHistory(tmp_path / "h.db").recent("s") == [("q", "a")]


def test_sessions_are_isolated(tmp_path):
    h = ChatHistory(tmp_path / "h.db")
    h.add("alice", "secret question", "answer")
    assert h.recent("bob") == []

from unittest.mock import MagicMock

from app.core import queue as queue_module


def test_enqueue_compute_matches_for_user_calls_queue_enqueue(monkeypatch):
    mock_queue = MagicMock()
    monkeypatch.setattr(queue_module, "get_matching_queue", lambda: mock_queue)

    queue_module.enqueue_compute_matches_for_user("user-123")

    assert mock_queue.enqueue.call_count == 1
    args, _kwargs = mock_queue.enqueue.call_args
    assert args[0].__name__ == "compute_matches_for_user"
    assert args[1] == "user-123"


def test_enqueue_recompute_all_matches_calls_queue_enqueue(monkeypatch):
    mock_queue = MagicMock()
    monkeypatch.setattr(queue_module, "get_matching_queue", lambda: mock_queue)

    queue_module.enqueue_recompute_all_matches()

    assert mock_queue.enqueue.call_count == 1
    args, _kwargs = mock_queue.enqueue.call_args
    assert args[0].__name__ == "recompute_all_matches"

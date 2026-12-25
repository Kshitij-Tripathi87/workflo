from dataclasses import replace

import pytest

from workflo_worker.mission import review


def test_scope_replay_and_expiry(monkeypatch):
    scope = review.ReviewScope(*["original"] * 12)
    channel = review.ReviewChannel(scope)
    token = channel.issue()
    for name in vars(scope):
        with pytest.raises(ValueError, match="rejected"):
            channel.deliver(token, replace(scope, **{name: "different"}), b"")
    with pytest.raises(ValueError, match="rejected"):
        channel.deliver(b"invalid", scope, b"")
    with pytest.raises(ValueError, match="artifact mismatch"):
        channel.deliver(token, scope, b"")
    with pytest.raises(ValueError, match="rejected"):
        channel.deliver(token, scope, b"")
    fresh = review.ReviewChannel(scope)
    monkeypatch.setattr(review.time, "monotonic", lambda: fresh._expires)
    with pytest.raises(ValueError, match="rejected"):
        fresh.deliver(fresh.issue(), scope, b"")

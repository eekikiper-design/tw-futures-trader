from tw_futures.security import redact_object, redact_secrets


def test_redact_secrets_replaces_values():
    text = "key=abc123456789 secret=xyz987654321"
    cleaned = redact_secrets(text, "abc123456789", "xyz987654321")
    assert "abc123456789" not in cleaned
    assert "xyz987654321" not in cleaned
    assert cleaned.count("***") == 2


def test_redact_object_recurses():
    payload = {
        "error": "failed abc123456789",
        "nested": ["xyz987654321"],
        "number": 1,
    }
    cleaned = redact_object(payload, "abc123456789", "xyz987654321")
    assert cleaned["error"] == "failed ***"
    assert cleaned["nested"] == ["***"]
    assert cleaned["number"] == 1

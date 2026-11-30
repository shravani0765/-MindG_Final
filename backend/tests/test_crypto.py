from app.crypto import decrypt, encrypt


def test_encrypt_roundtrip():
    token = encrypt("I can't sleep")
    assert decrypt(token) == "I can't sleep"
    assert "sleep" not in token


def test_ciphertext_differs_each_call():
    assert encrypt("same text") != encrypt("same text")

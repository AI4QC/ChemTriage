import pytest
import os
import hmac
import hashlib
from pathlib import Path
from chemconsensus.config.integrity import calculate_hmac, verify_config_integrity

def test_hmac_calculation(tmp_path):
    test_file = tmp_path / "config.yaml"
    test_file.write_text("test content")
    
    key = "secret_key"
    h = hmac.new(key.encode(), "test content".encode(), hashlib.sha256)
    expected = h.hexdigest()
    
    assert calculate_hmac(test_file, key) == expected

def test_verify_integrity_success(tmp_path, monkeypatch):
    test_file = tmp_path / "config.yaml"
    test_file.write_text("test content")
    
    key = "secret_key"
    monkeypatch.setenv("CHEMCONSENSUS_GOV_SECRET", key)
    
    h = hmac.new(key.encode(), "test content".encode(), hashlib.sha256)
    sig = h.hexdigest()
    
    assert verify_config_integrity(test_file, sig) is True

def test_verify_integrity_failure(tmp_path, monkeypatch):
    test_file = tmp_path / "config.yaml"
    test_file.write_text("test content")
    
    key = "secret_key"
    monkeypatch.setenv("CHEMCONSENSUS_GOV_SECRET", key)
    
    assert verify_config_integrity(test_file, "wrong_sig") is False

def test_verify_integrity_no_key(tmp_path, monkeypatch):
    test_file = tmp_path / "config.yaml"
    test_file.write_text("test content")
    
    monkeypatch.delenv("CHEMCONSENSUS_GOV_SECRET", raising=False)
    
    # Implementation Fails Closed: returns False if no secret is found
    assert verify_config_integrity(test_file, "any_sig") is False


def test_file_not_found_raises():
    """calculate_hmac should raise FileNotFoundError for non-existent files."""
    with pytest.raises(FileNotFoundError, match="Config file not found"):
        calculate_hmac(Path("/nonexistent/config.yaml"), "secret")


def test_empty_config_file(tmp_path):
    """Empty file should produce a valid (empty-content) HMAC, not crash."""
    empty_file = tmp_path / "empty.yaml"
    empty_file.write_text("")

    sig = calculate_hmac(empty_file, "secret")
    assert isinstance(sig, str)
    assert len(sig) == 64  # SHA256 hex digest length


def test_large_file_chunked_read(tmp_path):
    """Files larger than 8192 bytes should produce correct HMAC via chunked reading."""
    large_file = tmp_path / "large.yaml"
    content = "x" * 20000  # > 8192
    large_file.write_text(content)

    sig = calculate_hmac(large_file, "key")

    # Verify against Python's standard HMAC on same content
    expected = hmac.new("key".encode(), content.encode(), hashlib.sha256).hexdigest()
    assert sig == expected


def test_generate_signature_file(tmp_path):
    """generate_signature_file should create .sig file with correct HMAC."""
    from chemconsensus.config.integrity import generate_signature_file

    config_file = tmp_path / "governance.yaml"
    config_file.write_text("secure content")

    sig_path = generate_signature_file(config_file, "my_secret")

    assert sig_path.exists()
    assert sig_path.name == "governance.yaml.sig"
    assert sig_path.read_text() == calculate_hmac(config_file, "my_secret")


def test_generate_signature_custom_output(tmp_path):
    """generate_signature_file with explicit output_path should write there."""
    from chemconsensus.config.integrity import generate_signature_file

    config_file = tmp_path / "config.yaml"
    config_file.write_text("content")
    custom_out = tmp_path / "custom.sig"

    result = generate_signature_file(config_file, "secret", output_path=custom_out)

    assert result == custom_out
    assert custom_out.exists()


def test_explicit_secret_overrides_env(tmp_path, monkeypatch):
    """Explicit secret parameter should take precedence over env var."""
    test_file = tmp_path / "config.yaml"
    test_file.write_text("data")

    monkeypatch.setenv("CHEMCONSENSUS_GOV_SECRET", "env_secret")

    sig_with_explicit = calculate_hmac(test_file, "explicit_secret")
    assert verify_config_integrity(test_file, sig_with_explicit, secret="explicit_secret") is True

    # But the env secret should produce a different signature
    sig_with_env = calculate_hmac(test_file, "env_secret")
    assert sig_with_explicit != sig_with_env

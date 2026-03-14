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

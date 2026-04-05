"""Configuration Integrity Verification Utility.

Ensures that the "Absolute Zero" governance configuration has not been 
tampered with by verifying HMAC signatures.
"""

import hmac
import hashlib
import os
from pathlib import Path
from typing import Optional

def calculate_hmac(file_path: Path, secret: str) -> str:
    """Calculate HMAC-SHA256 signature of a file."""
    if not file_path.exists():
        raise FileNotFoundError(f"Config file not found: {file_path}")
        
    h = hmac.new(secret.encode(), digestmod=hashlib.sha256)
    with open(file_path, "rb") as f:
        # Read in chunks to handle large files efficiently
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()

def verify_config_integrity(file_path: Path, expected_signature: str, secret: Optional[str] = None) -> bool:
    """Verify if a config file matches its expected HMAC signature."""
    secret = secret or os.environ.get("CHEMCONSENSUS_GOV_SECRET")
    if not secret:
        # If no secret provided and no env var, we cannot verify (fails open or closed? 
        # For Absolute Zero, we Fail Closed).
        return False
        
    try:
        actual_sig = calculate_hmac(file_path, secret)
        return hmac.compare_digest(actual_sig, expected_signature)
    except Exception:
        return False

def generate_signature_file(file_path: Path, secret: str, output_path: Optional[Path] = None):
    """Generate a .sig file containing the HMAC of the config."""
    sig = calculate_hmac(file_path, secret)
    out = output_path or file_path.with_suffix(file_path.suffix + ".sig")
    with open(out, "w", encoding="utf-8") as f:
        f.write(sig)
    return out

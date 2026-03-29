#!/usr/bin/env python3
"""Download ECHA C&L Inventory bulk data."""

import requests
from pathlib import Path

# ECHA C&L Inventory download URL (updated as of 2026)
ECHA_CL_URL = "https://echa.europa.eu/documents/10162/17228/clp_en.csv"

def download_echa_cl(output_path: str = "data/echa_cl_inventory.csv"):
    """Download ECHA C&L Inventory CSV file."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    print(f"Downloading ECHA C&L Inventory from {ECHA_CL_URL}...")

    response = requests.get(ECHA_CL_URL, stream=True, timeout=300)
    response.raise_for_status()

    total_size = int(response.headers.get('content-length', 0))
    downloaded = 0

    with open(output, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
            downloaded += len(chunk)
            if total_size:
                print(f"\rProgress: {downloaded / 1024 / 1024:.1f} MB / {total_size / 1024 / 1024:.1f} MB", end='')

    print(f"\n✓ Downloaded to {output.absolute()}")
    print(f"  File size: {output.stat().st_size / 1024 / 1024:.1f} MB")

if __name__ == "__main__":
    download_echa_cl()

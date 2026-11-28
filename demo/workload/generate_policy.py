"""Compile a numeric surcharge policy into an implementation for the quote engine."""

from pathlib import Path
import sys

input_path, output_path = map(Path, sys.argv[1:])
surcharge = int(input_path.read_text())
if not 0 <= surcharge <= 100:
    raise ValueError("The surcharge must be in the range 0 to 100")
output_path.write_text(f"int policy_surcharge() {{ return {surcharge}; }}\n")

"""Verify packaged file digests and recover the historical master in memory. Python 3, standard library."""
import csv
import hashlib
from pathlib import Path
root = Path(__file__).resolve().parent
for line in (root / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit("Digest mismatch: " + name)
master_name = "KDP-PIN-5.0-RECONSTRUCTED-MASTER-SYSTEM-SPECIFICATION.md"
current = (root / master_name).read_bytes()
original = (root / "sources" / "KDP-PIN-5.0-UNIFIED-MASTER-SYSTEM-PROMPT.md").read_bytes()
with (root / "trace" / "source_map.tsv").open(newline="") as fp:
    blocks = sorted(csv.DictReader(fp, delimiter="\t"), key=lambda row: int(row["source_first_byte"]))
restored = bytearray()
for row in blocks:
    part = current[int(row["canonical_first_byte"]):int(row["canonical_end_byte_exclusive"])]
    if len(restored) != int(row["source_first_byte"]) or hashlib.sha256(part).hexdigest() != row["source_sha256"]:
        raise SystemExit("Invalid passage: " + row["passage"])
    restored.extend(part)
if restored != original:
    raise SystemExit("Reconstruction differs from the supplied source.")
print(f"Verified all file digests and {len(blocks)} passages. Recovered {len(original):,} identical source bytes.")

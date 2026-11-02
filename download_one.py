"""Download exactly one file at the audited commit; verify its Git blob hash."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import urllib.request


def download_one(kind="frequency", index=0, dest="data"):
    snapshot = json.loads(Path(__file__).with_name("repository_snapshot.json").read_text(encoding="utf-8"))
    relative = f"data/{kind}/{kind}_{index}.npy"
    entry = next((item for item in snapshot["files"] if item["path"] == relative), None)
    if entry is None:
        raise ValueError("No such file in the audited snapshot: frequency 0..20, voltage 0..30")
    path = Path(dest) / kind / f"{kind}_{index}.npy"
    part = path.with_suffix(".npy.part")
    if path.exists() or part.exists():
        raise FileExistsError(f"Not overwriting {path} or {part}; use another --dest")
    path.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://raw.githubusercontent.com/NanpengYu/pmuBAGE/{snapshot['commit']}/{relative}"
    blob = hashlib.sha1(f"blob {entry['size_bytes']}\0".encode("ascii"))
    sha256 = hashlib.sha256()
    count = 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "pmubage-minimal-inspector"})
        with urllib.request.urlopen(request, timeout=45) as response, part.open("xb") as f:
            while chunk := response.read(1024 * 1024):
                count += len(chunk)
                if count > entry["size_bytes"]:
                    raise ValueError("Response is larger than the audited file")
                f.write(chunk)
                blob.update(chunk)
                sha256.update(chunk)
        if count != entry["size_bytes"] or blob.hexdigest() != entry["git_blob_sha1"]:
            raise ValueError("Size/hash mismatch: the response is not the audited NumPy file")
        part.rename(path)
    finally:
        part.unlink(missing_ok=True)
    print(f"Downloaded one file: {path.resolve()} ({count:,} bytes)")
    print(f"commit={snapshot['commit']}\nsha256={sha256.hexdigest()}")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("frequency", "voltage"), default="frequency")
    parser.add_argument("--index", type=int, default=0)
    parser.add_argument("--dest", type=Path, default=Path("data"))
    args = parser.parse_args()
    try:
        download_one(args.kind, args.index, args.dest)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)

"""Sandbox entrypoint: copy PREDICTED.json to /output/PREDICTED.json.

Deterministic and offline. Prefers /bot/PREDICTED.json (grader mount),
falls back to the file beside this script (local runs).
"""
import os
import sys


def source_path():
    for candidate in ("/bot/PREDICTED.json",
                      os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "PREDICTED.json")):
        if os.path.isfile(candidate):
            return candidate
    return None


def main():
    src = source_path()
    if src is None:
        print("PREDICTED.json not found", file=sys.stderr)
        return 1
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, "PREDICTED.json")
    with open(src, "rb") as f:
        data = f.read()
    with open(dst, "wb") as f:
        f.write(data)
    print(f"copied {len(data)} bytes to {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

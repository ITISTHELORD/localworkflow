"""Compare Rust and Python file inventory using the same generated tree."""
import argparse
import csv
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog
import native5

def measure(path, rust):
    api = native5.api
    if not rust:
        native5.api = None
    original = native5.request
    calls = []

    def checked(method, **params):
        result = original(method, **params)
        if method == "inventory":
            calls.append(result is not None)
        return result

    native5.request = checked
    try:
        start = time.perf_counter_ns()
        files = list(catalog.files({"path": str(path)}))
        duration = (time.perf_counter_ns() - start) // 1000
        if calls != [rust]:
            raise RuntimeError("The chosen inventory backend did not run.")
        return duration, sorted(files)
    finally:
        native5.api = api
        native5.request = original

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("inventory-samples.csv"))
    args = parser.parse_args()
    if not native5.available():
        raise SystemExit("Build and copy lw5.dll to activation/ first. Unset LW_V4_FALLBACK.")
    rows = []
    with tempfile.TemporaryDirectory(prefix="lw-inventory-") as temp:
        for size in (100, 1000, 5000):
            root = Path(temp) / str(size)
            for i in range(size):
                folder = root / f"part-{i // 50:04d}"
                folder.mkdir(parents=True, exist_ok=True)
                name = f"sample_{i:05d}.py"
                (folder / name).write_text(f"value = {i}\n", encoding="utf-8")
            for excluded in [".git", "node_modules", "__pycache__"]:
                (root / excluded).mkdir()
                (root / excluded / "skip.py").write_text("skip = True\n", encoding="utf-8")
            for run in range(10):
                pair = {}
                for mode in ([True, False] if run % 2 else [False, True]):
                    pair[mode] = measure(root, mode)
                if pair[False][1] != pair[True][1] or len(pair[True][1]) != size:
                    raise RuntimeError("Backends disagreed on paths, timestamps or sizes")
                if run:
                    rows.append((size, run, pair[False][0], pair[True][0]))
            print(size, "files. Median Python and Rust microseconds",
                  *[statistics.median(r[i] for r in rows if r[0] == size) for i in (2, 3)])
    with args.output.open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["files", "round", "python_us", "rust_us"])
        writer.writerows(rows)

if __name__ == "__main__":
    main()

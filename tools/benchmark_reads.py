"""Compare the file reads for the same query across seekable frame sizes."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import mkdtemp


ROOT = Path(__file__).resolve().parents[1]


def run(command, *args):
    return subprocess.check_output(
        [*command, *(str(arg) for arg in args)], cwd=ROOT, timeout=120
    ).decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--moon", default="moon")
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    work = Path(mkdtemp(dir=args.work_dir.resolve(), prefix="moonseekzst-reads-"))
    data = Random(20261201).randbytes(16 * 1024 * 1024)
    source = work / "input.bin"
    source.write_bytes(data)
    offset, length = (9 << 20) - 32, 91
    expected = data[offset:offset + length]
    command = [args.moon, "run", "--target", "native", "cmd/moonseekzst", "--"]

    results = []
    for frame in (65536, 262144, 1048576):
        archive = work / f"{frame}.zst"
        output = work / f"{frame}.bin"
        run(command, "pack", source, archive, frame)
        trace = run(command, "extract", archive, offset, length, output, "--trace-reads")
        actual = output.read_bytes()
        if actual != expected:
            raise ValueError(f"Extracted bytes differ at frame size {frame}")
        reads = [
            [int(value) for value in line.split()[1:]]
            for line in trace.splitlines() if line.startswith("read ")
        ]
        if len(reads) != 4:
            raise ValueError(f"Expected footer, index, and two frame reads: {reads}")
        archive_bytes = archive.stat().st_size
        read_bytes = sum(length for _, length in reads)
        results.append({
            "frame_bytes": frame,
            "archive_bytes": archive_bytes,
            "read_bytes": read_bytes,
            "archive_share_percent": round(read_bytes / archive_bytes * 100, 3),
            "reads": reads,
        })
    result = json.dumps({
        "input_bytes": len(data),
        "extracted_offset": offset,
        "extracted_length": length,
        "extracted_sha256": sha256(expected).hexdigest(),
        "runs": results,
    }, indent=2)
    (work / "results.json").write_text(result + "\n", encoding="utf-8")
    print(result)
    print(f"Result file: {work / 'results.json'}")


if __name__ == "__main__":
    main()

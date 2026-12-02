"""Build Meta's reference from a pinned release and verify the small sample set."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
from urllib.request import urlretrieve
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "_build"
SAMPLES = ROOT / "samples"
TAG = "v1.5.7"
RELEASE = "https://github.com/meta/zstd/releases/tag/" + TAG
SOURCE_URL = "https://codeload.github.com/meta/zstd/zip/refs/tags/" + TAG
SOURCE_SHA256 = "7897bc5d620580d9b7cd3539c44b59d78f3657d33663fe97a145e07b4ebd69a4"
TOOL = BUILD / ("reference-tool.exe" if os.name == "nt" else "reference-tool")
COMMANDS = []


def run(*args):
    args = [str(arg.relative_to(ROOT)) if isinstance(arg, Path) and arg.is_relative_to(ROOT)
            else str(arg) for arg in args]
    if not Path(args[0]).is_absolute() and Path(args[0]).parent != Path("."):
        args[0] = str((ROOT / args[0]).resolve())
    COMMANDS.append(args)
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_reference_tool():
    BUILD.mkdir(exist_ok=True)
    zip_path = BUILD / f"zstd-{TAG}.zip"
    if not zip_path.is_file():
        urlretrieve(SOURCE_URL, zip_path)
    if sha256(zip_path.read_bytes()) != SOURCE_SHA256:
        raise ValueError("unexpected SHA-256 for the pinned upstream source archive")
    upstream = BUILD / f"zstd-{TAG[1:]}"
    if not upstream.is_dir():
        with ZipFile(zip_path) as archive:
            archive.extractall(BUILD)

    library = upstream / "lib"
    seekable = upstream / "contrib" / "seekable_format"
    sources = sorted(path for directory in ["common", "compress", "decompress"]
                     for path in (library / directory).glob("*.c"))
    run("gcc", "-O2", "-DXXH_NAMESPACE=ZSTD_", "-DZSTD_DISABLE_ASM",
        "-I", seekable, "-I", library, "-I", library / "common",
        ROOT / "reference_tool.c", seekable / "zstdseek_compress.c",
        seekable / "zstdseek_decompress.c", *sources, "-o", TOOL)


def collect_case(name, size, frames, checksum, ranges):
    raw = bytes((i * 17 + (i >> 1) * 11 + (i >> 5) * 31 + (i >> 10) * 73) & 255
                for i in range(size))
    source_path = SAMPLES / f"{name}.bin"
    archive_path = SAMPLES / f"{name}.zst"
    source_path.write_bytes(raw)
    run(TOOL, "pack", source_path, archive_path, 1024, int(checksum))
    archive = archive_path.read_bytes()
    inspected = run(TOOL, "inspect", archive_path).decode("ascii").splitlines()
    measured = [tuple(map(int, line.split())) for line in inspected]
    if [decompressed for _, decompressed in measured] != frames:
        raise ValueError(f"{name}: unexpected frame sizes {measured}")
    if int.from_bytes(archive[-4:], "little") != 0x8F92EAB1:
        raise ValueError(f"{name}: missing seek table footer")
    if bool(archive[-5] & 0x80) != checksum:
        raise ValueError(f"{name}: unexpected seek table checksum flag")
    if int.from_bytes(archive[-9:-5], "little") != len(frames):
        raise ValueError(f"{name}: unexpected seek table frame count")
    if run("zstd", "-dc", archive_path) != raw:
        raise ValueError(f"{name}: full decode differs from source")

    verified_ranges = []
    for label, offset, length in ranges:
        expected = raw[offset:offset + length]
        expected_path = SAMPLES / f"{name}.{label}.expected.bin"
        expected_path.write_bytes(expected)
        reference_path = BUILD / f"{name}.{label}.upstream.bin"
        run(TOOL, "range", archive_path, reference_path, offset, length)
        if reference_path.read_bytes() != expected:
            raise ValueError(f"{name}/{label}: seekable decoder differs from original slice")
        verified_ranges.append({
            "label": label, "offset": offset, "length": length,
            "expected": expected_path.name, "sha256": sha256(expected),
        })

    return {
        "archive": archive_path.name, "archive_sha256": sha256(archive),
        "source": source_path.name, "source_bytes": size, "source_sha256": sha256(raw),
        "checksum": checksum,
        "frames": [{"compressed_bytes": c, "decompressed_bytes": d} for c, d in measured],
        "verified_ranges": verified_ranges,
    }


def main():
    build_reference_tool()
    SAMPLES.mkdir(exist_ok=True)
    cases = [
        collect_case("single-no-checksum", 731, [731], False, [
            ("inside", 117, 43), ("tail", 708, 23),
        ]),
        collect_case("multi-no-checksum", 2969, [1024, 1024, 921], False, [
            ("cross-frame", 997, 77), ("tail", 2940, 29),
        ]),
        collect_case("short-tail-checksum", 2067, [1024, 1024, 19], True, [
            ("cross-frame", 997, 77), ("tail", 2038, 29), ("tail-frame", 2048, 19),
        ]),
    ]
    cli_version = run("zstd", "--version").decode().strip()
    gcc_version = run("gcc", "--version").decode().splitlines()[0]
    manifest = {
        "upstream": RELEASE, "source_zip": SOURCE_URL, "source_zip_sha256": SOURCE_SHA256,
        "compiler": gcc_version, "standard_cli": cli_version, "maximum_frame_bytes": 1024,
        "compression_level": 3, "cases": cases,
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    shell_quote = subprocess.list2cmdline if os.name == "nt" else shlex.join
    display_commands = [shell_quote(
        [str(Path(cmd[0]).relative_to(ROOT)), *cmd[1:]] if Path(cmd[0]).is_relative_to(ROOT)
        and Path(cmd[0]).is_absolute() else cmd
    ) for cmd in COMMANDS]
    (ROOT / "commands.txt").write_text("\n".join(display_commands) + "\n", encoding="utf-8")
    print(f"Verified {len(cases)} full decodes and "
          f"{sum(len(case['verified_ranges']) for case in cases)} range decodes.")


if __name__ == "__main__":
    main()

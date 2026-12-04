"""Run the release candidate against the supplied MoonBit and upstream fixtures."""

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from random import Random
import shutil
import struct
import subprocess
import sys
from tempfile import mkdtemp
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("native", "wasm-gc")
PACKAGE = "Sakuraqwq1/moonseekzst"
DEPENDENCIES = {
    "codec-0.1.1": "fd1d051aab08e8cdd180b943ae8e54900dc232d9c17ebef9c02486d19f63ecab",
    "codec_bytes-0.1.2": "71d254a3dde6c4659b32a43b34400c34fab60f5609da90e72007805a7b8eed37",
    "zstd-0.6.0": "b97cd3b8c59226ab53cb6531dda05b2e4a421ab7d174cf86ae69f551a2f8aeef",
}
OPEN_ERRORS = {
    1: "InvalidIndex: wrong footer magic",
    2: "InvalidIndex: wrong footer magic",
    3: "InvalidIndex: invalid seek-table frame header",
    4: "InvalidIndex: reserved descriptor bits are set",
    5: "InvalidIndex: invalid seek-table frame header",
    6: "InvalidFrame: frame 2: compressed size exceeds the data area or is too small",
}
READ_ERRORS = {
    7: "InvalidFrame: frame 1: decoded size disagrees with the index: expected 1025, got 1024",
    8: "ChecksumMismatch: frame 1: seek-table checksum failed",
}


def equal(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_checked(path, expected_hash):
    data = path.read_bytes()
    equal(sha256(data).hexdigest(), expected_hash, str(path))
    return data


def offline_project(work, downloads):
    source = work / "source"
    ignored = shutil.ignore_patterns("_build", ".mooncakes", ".git", "__pycache__")

    def skip(directory, names):
        exclusions = ignored(directory, names)
        if Path(directory) == work.parent:
            exclusions.add(work.name)
        return exclusions

    shutil.copytree(ROOT, source, ignore=skip)
    members = ["source"]
    for stem, digest in DEPENDENCIES.items():
        package = downloads / f"{stem}.zip"
        read_checked(package, digest)
        member = f"dependencies/{stem}"
        with ZipFile(package) as published:
            published.extractall(work / member)
        members.append(member)
    (work / "moon.work").write_text(f"members = {json.dumps(members)}\n", encoding="utf-8")
    return source


class Acceptance:
    def __init__(self, options, work):
        self.work = work
        self.project = offline_project(work, options.dependency_dir) if options.dependency_dir else ROOT
        self.moon = shutil.which(options.moon)
        self.zstd = shutil.which(options.zstd)
        if not self.moon or not self.zstd:
            raise FileNotFoundError("moon and zstd must be available")
        self.moon = Path(self.moon).resolve()
        self.env = os.environ.copy()
        self.env.setdefault("RUST_LOG", "warn")
        if Path(options.moon).is_file():
            self.env["MOON_HOME"] = str(self.moon.parent.parent)
            self.env["PATH"] = str(self.moon.parent) + os.pathsep + self.env.get("PATH", "")
        self.reference = options.support / "reference-fixtures"
        self.negative = options.support / "negative-fixtures"
        exe = "reference-tool.exe" if os.name == "nt" else "reference-tool"
        self.reference_tool = options.reference_tool or self.reference / "_build" / exe
        self.results = {
            "commands": [], "unit_tests": [], "comparisons": [],
            "negative_cases": [], "file_reads": [], "cli_indexes": [],
        }

    def run(self, *args, expect_failure=False, cwd=None):
        command = [str(arg) for arg in args]
        record = {"argv": command, "cwd": str(cwd or self.project)}
        self.results["commands"].append(record)
        result = subprocess.run(
            command, cwd=cwd or self.project, env=self.env, capture_output=True, timeout=240,
        )
        if os.name == "nt":
            for delay in (4, 8, 12):
                if (
                    result.returncode != 0
                    and b"Failed to spawn command" in result.stderr
                    and b"os error 5" in result.stderr
                ):
                    time.sleep(delay)
                    result = subprocess.run(
                        command, cwd=cwd or self.project, env=self.env, capture_output=True, timeout=240,
                    )
                else:
                    break
        record["returncode"] = result.returncode
        if expect_failure != (result.returncode != 0):
            raise RuntimeError(
                f"Unexpected command outcome for {command[:8]}: {result.returncode}\n"
                + (result.stderr + result.stdout).decode("utf-8", errors="replace")
            )
        return result

    def prepare_reference_tool(self, requested):
        if self.reference_tool.is_file():
            return
        if requested is not None:
            raise FileNotFoundError(self.reference_tool)
        build = self.work / "reference-build"
        inputs = build / "_build"
        inputs.mkdir(parents=True)
        for name in ("generate.py", "reference_tool.c"):
            shutil.copyfile(self.reference / name, build / name)
        source = "zstd-v1.5.7.zip"
        cached = self.reference / "_build" / source
        if cached.is_file():
            shutil.copyfile(cached, inputs / source)
        result = self.run(
            sys.executable, "-B", "-c",
            "import json, generate; generate.build_reference_tool(); print(json.dumps(generate.COMMANDS))",
            cwd=build,
        )
        self.results["reference_build"] = json.loads(result.stdout)
        self.reference_tool = inputs / self.reference_tool.name
        if not self.reference_tool.is_file():
            raise FileNotFoundError(self.reference_tool)

    def moon_command(self, action, target, *args):
        return (
            self.moon, "-C", self.project, action, "--target", target,
            "--target-dir", self.work / "build", *args,
        )

    def test(self, target):
        result = self.run(*self.moon_command("test", target, "-p", PACKAGE))
        output = result.stdout.decode(errors="replace")
        matched = re.search(r"Total tests: (\d+), passed: (\d+), failed: (\d+)", output)
        if not matched:
            raise AssertionError(f"Missing {target} test summary: {output}")
        total, passed, failed = (int(value) for value in matched.groups())
        equal((passed, failed), (total, 0), f"{target} unit test summary")
        if total < 32:
            raise AssertionError(f"Expected at least 32 {target} unit tests, got {total}")
        self.results["unit_tests"].append(dict(target=target, total=total, passed=passed, failed=failed))
        print(f"{target}: {matched[0]}", flush=True)

    def driver(self, target, action, data, *args):
        result = self.run(*self.moon_command(
            "run", target, "tools/fixture_driver", "--", action,
            b64encode(data).decode("ascii"), *args,
        ))
        return result.stdout.decode("utf-8").strip()

    def successful_bytes(self, output, stage):
        prefix = f"OK {stage} "
        if not output.startswith(prefix):
            raise ValueError(f"Expected successful {stage}: {output}")
        return b64decode(output[len(prefix):], validate=True)

    def compare(self, actual, expected, **details):
        if actual != expected:
            raise AssertionError(f"Byte mismatch: {details} ({len(actual)} vs {len(expected)})")
        self.results["comparisons"].append(dict(
            **details, bytes=len(actual), sha256=sha256(actual).hexdigest()
        ))

    def upstream_interop(self, target, cases):
        samples = self.reference / "samples"
        inputs = []
        for case in cases:
            archive = read_checked(samples / case["archive"], case["archive_sha256"])
            raw = read_checked(samples / case["source"], case["source_sha256"])
            inputs.append(raw)
            for item in case["verified_ranges"]:
                offset, length = item["offset"], item["length"]
                expected = read_checked(samples / item["expected"], item["sha256"])
                equal(expected, raw[offset:offset + length], item["label"])
                reported = self.driver(target, "read", archive, offset, length)
                self.compare(self.successful_bytes(reported, "read"), expected,
                             target=target, direction="upstream-to-library",
                             case=case["archive"], offset=offset, length=length)

        raw = b"".join(inputs)
        packed = self.successful_bytes(self.driver(target, "pack", raw, 1024), "pack")
        archive = self.work / f"library-{target}.zst"
        archive.write_bytes(packed)
        output = self.work / f"upstream-range-{target}.bin"
        offset, length = 997, 91
        self.run(self.reference_tool, "range", archive, output, offset, length)
        self.compare(output.read_bytes(), raw[offset:offset + length],
                     target=target, direction="library-to-upstream", offset=offset, length=length)
        self.compare(self.run(self.zstd, "-dc", archive).stdout, raw,
                     target=target, direction="library-to-standard-zstd")
        print(f"{target}: 7 upstream ranges, 1 reverse upstream range and 1 full zstd decode passed", flush=True)

    def differential_matrix(self, target):
        for frame_size in (17, 255, 1024):
            source = self.work / f"matrix-{target}-{frame_size}.bin"
            raw = Random(frame_size).randbytes(3 * frame_size - 2)
            source.write_bytes(raw)
            offset, length = frame_size - 3, 8
            expected = raw[offset:offset + length]
            for checksums in (0, 1):
                upstream = self.work / f"matrix-{target}-{frame_size}-{checksums}.zst"
                self.run(self.reference_tool, "pack", source, upstream, frame_size, checksums)
                result = self.driver(target, "read", upstream.read_bytes(), offset, length)
                self.compare(self.successful_bytes(result, "read"), expected,
                             target=target, direction="matrix-upstream-to-library",
                             frame_size=frame_size, checksums=bool(checksums))
            generated = self.work / f"matrix-library-{target}-{frame_size}.zst"
            result = self.driver(target, "pack", raw, frame_size)
            generated.write_bytes(self.successful_bytes(result, "pack"))
            output = self.work / f"matrix-reference-output-{target}-{frame_size}.bin"
            self.run(self.reference_tool, "range", generated, output, offset, length)
            self.compare(output.read_bytes(), expected,
                         target=target, direction="matrix-library-to-upstream", frame_size=frame_size)
        print(f"{target}: 9 generated upstream comparisons passed", flush=True)

    def negative_fixtures(self, target, cases):
        for case in cases:
            case_id = case["id"]
            data = read_checked(self.negative / "samples" / case["file"], case["sha256"])
            phase = case["expected_behavior"]["phase"]
            opened = self.driver(target, "open", data)
            if phase == "open":
                expected = OPEN_ERRORS[case_id]
                equal(opened, f"ERROR open {expected}", case["file"])
            else:
                expected = READ_ERRORS[case_id]
                equal(opened, "OK open", f"{case['file']} must open first")
                trigger = case["trigger"]
                equal((trigger["offset"], trigger["length"]), (1024, 1024), case["file"])
                actual = self.driver(target, "read", data, trigger["offset"], trigger["length"])
                equal(actual, f"ERROR read {expected}", case["file"])
            self.results["negative_cases"].append(dict(
                target=target, id=case_id, file=case["file"], phase=phase, error=expected,
            ))
        print(f"{target}: 8 negative cases passed (6 open, 2 read)", flush=True)

    def large_offset_cli(self):
        frame_bytes = 1024 * 1024
        leading_frames = 4095
        frames = []
        for value in b"ABC":
            input_path = self.work / f"large-offset-{value}.bin"
            input_path.write_bytes(bytes([value]) * frame_bytes)
            frames.append(self.run(self.zstd, "-c", input_path).stdout)
        first, second, third = frames
        entries = [len(first)] * leading_frames + [len(second), len(third)]
        table = b"".join(struct.pack("<II", size, frame_bytes) for size in entries)
        table += struct.pack("<IBI", len(entries), 0, 0x8F92EAB1)
        archive = self.work / "large-logical-offset.zst"
        with archive.open("wb") as output:
            for _ in range(leading_frames):
                output.write(first)
            output.write(second)
            output.write(third)
            output.write(struct.pack("<II", 0x184D2A5E, len(table)))
            output.write(table)
        command = self.moon_command("run", "native", "cmd/moonseekzst", "--")
        edge = 1 << 32
        for offset, expected in ((edge - 16, b"B" * 16 + b"C" * 17), (edge + 11, b"C" * 33)):
            output = self.work / f"large-offset-output-{offset}.bin"
            self.run(*command, "extract", archive, offset, len(expected), output)
            self.compare(output.read_bytes(), expected,
                         target="native", direction="file-cli-large-offset", offset=offset)
        print("native file CLI: actual on-disk archive crosses the 4 GiB logical boundary", flush=True)

    def sparse_file_cli(self):
        # Holes model the unused data of two legal Zstd skippable frames.
        # The actual compressed frame starts beyond the 32-bit seek limit.
        skip_sizes = (1 << 31, (1 << 31) + 123)
        payload = b"sample beyond the 32-bit compressed file offset"
        source = self.work / "sparse payload.bin"
        source.write_bytes(payload)
        frame = self.run(self.zstd, "-c", source).stdout
        archive = self.work / "compression offset.zst"
        with archive.open("wb") as output:
            for size in skip_sizes:
                output.write(struct.pack("<II", 0x184D2A50, size - 8))
                output.seek(size - 8, os.SEEK_CUR)
            output.write(frame)
            table = b"".join(struct.pack("<II", size, 0) for size in skip_sizes)
            table += struct.pack("<IIIBI", len(frame), len(payload), 3, 0, 0x8F92EAB1)
            output.write(struct.pack("<II", 0x184D2A5E, len(table)))
            output.write(table)
        position = sum(skip_sizes)
        output = self.work / "sparse output.bin"
        command = self.moon_command("run", "native", "cmd/moonseekzst", "--")
        result = self.run(*command, "extract", archive, 0, len(payload), output, "--trace-reads")
        if f"read {position} {len(frame)}".encode() not in result.stdout:
            raise AssertionError("CLI did not seek past 4 GiB in the compressed file")
        self.compare(output.read_bytes(), payload,
                     target="native", direction="file-cli-sparse-offset", compressed_offset=position)
        print("native file CLI: read beyond a 4 GiB compressed file offset", flush=True)

    def file_cli(self, case, checked_case, negatives):
        samples = self.reference / "samples"
        archive = samples / case["archive"]
        raw = read_checked(samples / case["source"], case["source_sha256"])
        sizes = [frame["compressed_bytes"] for frame in case["frames"]]
        table_offset = sum(sizes)
        indexed_length = 8 + len(sizes) * 8
        index_reads = [(table_offset + indexed_length, 9), (table_offset, indexed_length)]
        command = self.moon_command("run", "native", "cmd/moonseekzst", "--")

        def assert_reads(result, expected, action):
            reads = [
                [int(value) for value in line.split()[1:]]
                for line in result.stdout.decode("utf-8").splitlines()
                if line.startswith("read ")
            ]
            equal(reads, [list(item) for item in expected], action)
            self.results["file_reads"].append(dict(action=action, reads=reads))

        info = self.run(*command, "info", archive, "--trace-reads")
        assert_reads(info, index_reads, "info")
        if f"frames 3 plain_bytes {len(raw)} checksums false".encode() not in info.stdout:
            raise AssertionError(f"Wrong info output: {info.stdout!r}")

        report = json.loads(self.run(*command, "info", archive, "--json").stdout)
        equal(report["frame_count"], len(sizes), "JSON frame count")
        equal(report["plain_size"], str(len(raw)), "JSON 64-bit length")
        equal(report["checksums"], False, "JSON checksum flag")
        equal(report["frames"][1]["compressed_offset"], str(sizes[0]), "JSON frame position")
        equal(report["frames"][1]["plain_offset"], "1024", "JSON uncompressed position")
        equal("checksum" in report["frames"][1], False, "JSON omits absent checksum")
        checked = samples / checked_case["archive"]
        indexed = json.loads(self.run(*command, "info", checked, "--json").stdout)
        equal(indexed["checksums"], True, "JSON reports checked archive")
        equal(indexed["frame_count"], len(checked_case["frames"]), "JSON checked frame count")
        equal(indexed["plain_size"], str(checked_case["source_bytes"]), "JSON checked 64-bit length")
        if not isinstance(indexed["frames"][0]["checksum"], int):
            raise AssertionError("JSON checksum must be an unsigned number")

        for fixture, index in ((case, report), (checked_case, indexed)):
            equal(type(index["frame_count"]), int, "JSON frame count type")
            equal(type(index["checksums"]), bool, "JSON checksum flag type")
            equal(len(index["frames"]), index["frame_count"], "JSON frame array length")
            self.results["cli_indexes"].append(dict(
                archive=fixture["archive"], frame_count=index["frame_count"],
                plain_size=index["plain_size"], checksums=index["checksums"],
            ))

        verified = self.run(*command, "verify", archive, "--trace-reads")
        assert_reads(verified, index_reads + [(0, sizes[0]), (sizes[0], sizes[1]),
                     (sizes[0] + sizes[1], sizes[2])], "verify")
        if b"verified frames 3" not in verified.stdout:
            raise AssertionError("verify did not report all frames")
        damaged_payload = bytearray(archive.read_bytes())
        damaged_payload[sizes[0]] ^= 1
        damaged_path = self.work / "bad-second-frame.zst"
        damaged_path.write_bytes(damaged_payload)
        self.run(*command, "info", damaged_path)
        result = self.run(*command, "verify", damaged_path, expect_failure=True)
        equal(result.returncode, 1, "verify damaged frame exit code")
        if b"InvalidFrame: frame 1" not in result.stderr:
            raise AssertionError("verify did not locate the damaged frame")
        match = re.search(rb"(?m)^verify: InvalidFrame: frame ([0-9]+):", result.stderr)
        if match is None:
            raise AssertionError(f"Missing verify frame diagnostic: {result.stderr!r}")
        frame_index = int(match[1])
        equal(frame_index, 1, "verify damaged frame index")
        self.results["cli_verify_failure"] = dict(
            archive=damaged_path.name, returncode=result.returncode, frame_index=frame_index,
            error=result.stderr.decode("utf-8").strip(),
        )
        print(f"native file CLI: JSON indexes passed; verify rejected frame {frame_index}", flush=True)

        partial = self.work / "partial-extract.bin"
        failed = self.run(*command, "extract", damaged_path, 0, 1025, partial, expect_failure=True)
        if partial.exists() or b"InvalidFrame: frame 1" not in failed.stderr:
            raise AssertionError("streamed extraction did not remove partial output after a late error")

        for offset, length, hit_reads in (
            (1040, 32, [(sizes[0], sizes[1])]),
            (997, 77, [(0, sizes[0]), (sizes[0], sizes[1])]),
        ):
            output = self.work / f"file-range-{offset}.bin"
            result = self.run(*command, "extract", archive, offset, length, output, "--trace-reads")
            assert_reads(result, index_reads + hit_reads, f"extract {offset} {length}")
            self.compare(output.read_bytes(), raw[offset:offset + length],
                         target="native", direction="file-cli-extract", offset=offset, length=length)

        source = self.work / "本地 输入.bin"
        source.write_bytes(raw)
        for mode, extra in (("checksum", ()), ("plain", ("--no-checksum",))):
            output = self.work / f"本地 {mode}.zst"
            self.run(*command, "pack", source, output, 1024, *extra)
            info = self.run(*command, "info", output)
            condition = "true" if mode == "checksum" else "false"
            if f"frames 3 plain_bytes {len(raw)} checksums {condition}".encode() not in info.stdout:
                raise AssertionError(f"Wrong {mode} info output: {info.stdout!r}")
            self.compare(self.run(self.zstd, "-dc", output).stdout, raw,
                         target="native", direction="file-cli-to-standard-zstd", mode=mode)
            existing = output.read_bytes()
            self.run(*command, "pack", source, output, expect_failure=True)
            equal(output.read_bytes(), existing, "pack preserves existing output")

        bad_output = self.work / "failed-pack.zst"
        failed = self.run(*command, "pack", source, bad_output, 0, expect_failure=True)
        if b"LimitExceeded" not in failed.stderr or bad_output.exists():
            raise AssertionError("Failed pack must report the frame limit and clean up output")
        for damaged in negatives:
            case_id = damaged["id"]
            if case_id not in READ_ERRORS:
                continue
            archive = self.negative / "samples" / damaged["file"]
            self.run(*command, "info", archive)
            output = self.work / f"failed-extract-{case_id}.bin"
            failed = self.run(*command, "extract", archive, 1024, 1024, output, expect_failure=True)
            equal(failed.stderr.decode("utf-8").strip(),
                  f"read: {READ_ERRORS[case_id]}", damaged["file"])
            if output.exists():
                raise AssertionError(f"Failed extract created {output}")
        print("native file CLI: pack/info/extract, two checksum modes, and exact file reads passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--support", type=Path, default=ROOT / "test-support")
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--moon", default="moon")
    parser.add_argument("--zstd", default="zstd")
    parser.add_argument("--dependency-dir", type=Path)
    parser.add_argument("--reference-tool", type=Path)
    args = parser.parse_args()
    for attr in ("support", "work_dir", "dependency_dir", "reference_tool"):
        if (path := getattr(args, attr)) is not None:
            setattr(args, attr, path.resolve())
    args.work_dir.mkdir(parents=True, exist_ok=True)
    work = Path(mkdtemp(prefix="moonseekzst-", dir=args.work_dir))
    print(f"Acceptance output: {work}", flush=True)
    acceptance = Acceptance(args, work)
    try:
        for key, tools in (
            ("moon", (acceptance.moon, "version")),
            ("moonc", (acceptance.moon.with_name("moonc" + acceptance.moon.suffix), "-v")),
            ("zstd", (acceptance.zstd, "--version")),
        ):
            text = acceptance.run(*tools).stdout.decode().strip()
            acceptance.results[key] = text
            print(text, flush=True)
        positives = read_json(acceptance.reference / "manifest.json")["cases"]
        negatives = read_json(acceptance.negative / "manifest.json")["cases"]
        equal(sum(len(case["verified_ranges"]) for case in positives), 7, "positive range count")
        equal(sorted(case["id"] for case in negatives), list(range(1, 9)), "negative case ids")
        acceptance.prepare_reference_tool(args.reference_tool)
        for target in TARGETS:
            acceptance.test(target)
            acceptance.upstream_interop(target, positives)
            acceptance.differential_matrix(target)
            acceptance.negative_fixtures(target, negatives)
        file_case = next(case for case in positives if case["archive"] == "multi-no-checksum.zst")
        checked_case = next(case for case in positives if case["archive"] == "short-tail-checksum.zst")
        acceptance.file_cli(file_case, checked_case, negatives)
        acceptance.large_offset_cli()
        if sys.platform.startswith("linux"):
            acceptance.sparse_file_cli()
    finally:
        (work / "acceptance-results.json").write_text(
            json.dumps(acceptance.results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate and verify eight single-fault Seekable Zstd negative fixtures.

Only Python's standard library is used. Reference fixtures are read-only inputs;
all outputs are written next to this script.
"""

import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT.parent / "reference-fixtures"
SAMPLES = ROOT / "samples"
SPEC_URL = (
    "https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/"
    "zstd_seekable_compression_format.md"
)
SEEKABLE_MAGIC = 0x8F92EAB1
SKIPPABLE_MAGIC = 0x184D2A5E
FOOTER_SIZE = 9


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def put_u32(data, offset, value):
    struct.pack_into("<I", data, offset, value)


def parse_seek_table(data):
    """Parse a valid archive and return all offsets needed by the mutations."""
    if len(data) < 17:
        raise ValueError("archive is too short to contain a seek table")
    footer = len(data) - FOOTER_SIZE
    if u32(data, footer + 5) != SEEKABLE_MAGIC:
        raise ValueError("invalid seekable footer magic")
    descriptor = data[footer + 4]
    if descriptor & 0x7C:
        raise ValueError("reference archive has nonzero reserved bits")
    frame_count = u32(data, footer)
    if frame_count == 0:
        raise ValueError("reference archive has no frames")
    entry_size = 12 if descriptor & 0x80 else 8
    table_start = len(data) - (8 + frame_count * entry_size + FOOTER_SIZE)
    if table_start < 0:
        raise ValueError("seek table starts before the file")
    if u32(data, table_start) != SKIPPABLE_MAGIC:
        raise ValueError("invalid seek-table skippable magic")
    if u32(data, table_start + 4) != frame_count * entry_size + FOOTER_SIZE:
        raise ValueError("invalid seek-table skippable frame size")
    entries = []
    for index in range(frame_count):
        offset = table_start + 8 + index * entry_size
        entry = {
            "offset": offset,
            "compressed_offset": offset,
            "decompressed_offset": offset + 4,
            "compressed_size": u32(data, offset),
            "decompressed_size": u32(data, offset + 4),
        }
        if entry_size == 12:
            entry["checksum_offset"] = offset + 8
            entry["checksum"] = u32(data, offset + 8)
        entries.append(entry)
    if sum(entry["compressed_size"] for entry in entries) != table_start:
        raise ValueError("reference compressed sizes do not reach the seek table")
    return {
        "footer_offset": footer,
        "descriptor_offset": footer + 4,
        "frame_count_offset": footer,
        "seekable_magic_offset": footer + 5,
        "frame_count": frame_count,
        "descriptor": descriptor,
        "entry_size": entry_size,
        "table_start": table_start,
        "entries": entries,
    }


def load_reference():
    manifest = json.loads((REFERENCE / "manifest.json").read_text(encoding="utf-8"))
    loaded = {}
    for case in manifest["cases"]:
        archive_path = REFERENCE / "samples" / case["archive"]
        source_path = REFERENCE / "samples" / case["source"]
        archive = archive_path.read_bytes()
        source = source_path.read_bytes()
        if sha256(archive) != case["archive_sha256"]:
            raise ValueError(f"source archive hash mismatch: {case['archive']}")
        if sha256(source) != case["source_sha256"]:
            raise ValueError(f"source plaintext hash mismatch: {case['source']}")
        if len(source) != case["source_bytes"]:
            raise ValueError(f"source plaintext length mismatch: {case['source']}")
        table = parse_seek_table(archive)
        measured = [
            (entry["compressed_size"], entry["decompressed_size"])
            for entry in table["entries"]
        ]
        declared = [
            (frame["compressed_bytes"], frame["decompressed_bytes"])
            for frame in case["frames"]
        ]
        if measured != declared:
            raise ValueError(f"seek table differs from reference manifest: {case['archive']}")
        if sum(entry["decompressed_size"] for entry in table["entries"]) != len(source):
            raise ValueError(f"decompressed sizes do not match plaintext: {case['archive']}")
        loaded[case["archive"]] = {
            "case": case,
            "archive": archive,
            "source": source,
            "table": table,
        }
    return loaded


def source_record(reference):
    case = reference["case"]
    return {
        "archive": f"samples/{case['archive']}",
        "archive_sha256": case["archive_sha256"],
        "plaintext": f"samples/{case['source']}",
        "plaintext_sha256": case["source_sha256"],
    }


def modification(field, operation, offset, original, mutated, **extra):
    record = {
        "field": field,
        "operation": operation,
        "offset": offset,
        "length": len(original),
        "end_exclusive": offset + len(original),
        "original_hex": original.hex(),
        "mutated_hex": mutated.hex(),
    }
    record.update(extra)
    return record


def expected(phase, observable, **extra):
    record = {"phase": phase, "observable": observable}
    record.update(extra)
    return record


def read_trigger(reference, frame_index):
    table = reference["table"]
    offset = sum(
        entry["decompressed_size"] for entry in table["entries"][:frame_index]
    )
    length = table["entries"][frame_index]["decompressed_size"]
    plaintext = reference["source"][offset : offset + length]
    return {
        "plaintext": f"samples/{reference['case']['source']}",
        "offset": offset,
        "length": length,
        "end_exclusive": offset + length,
        "frame_index": frame_index,
        "original_range_sha256": sha256(plaintext),
        "requirement": "必须完整读取该区间并处理到目标 Zstd 帧尾；只读取区间前缀不足以触发检查。",
    }


def build_cases(loaded):
    multi = loaded["multi-no-checksum.zst"]
    checksummed = loaded["short-tail-checksum.zst"]
    cases = []

    # 1. Remove only the final byte of the seekable footer magic.
    source = multi["archive"]
    cases.append({
        "id": 1,
        "file": "01-truncated-end.zst",
        "kind": "truncated_end",
        "source": source_record(multi),
        "data": source[:-1],
        "modification": modification(
            "file_end", "remove_last_byte", len(source) - 1,
            source[-1:], b"", removed_bytes=1,
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：文件末尾不含完整的 9 字节 Seek Table Footer。",
        ),
    })

    # 2. Corrupt only the last byte of Seekable_Magic_Number.
    data = bytearray(source)
    offset = len(source) - 1
    original = data[offset : offset + 1]
    data[offset] ^= 0x01
    cases.append({
        "id": 2,
        "file": "02-bad-footer-magic.zst",
        "kind": "bad_seekable_footer_magic",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Seekable_Magic_Number", "xor_last_byte_with_0x01", offset,
            original, data[offset : offset + 1], magic_offset=len(source) - 4,
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：尾部 Seekable_Magic_Number 不再是 0x8F92EAB1。",
        ),
    })

    # 3. Corrupt only the first byte of the seek table's skippable magic.
    data = bytearray(source)
    offset = multi["table"]["table_start"]
    original = data[offset : offset + 1]
    data[offset] ^= 0x01
    cases.append({
        "id": 3,
        "file": "03-bad-seek-table-skippable-magic.zst",
        "kind": "bad_seek_table_skippable_magic",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Skippable_Magic_Number", "xor_first_byte_with_0x01", offset,
            original, data[offset : offset + 1], seek_table_offset=offset,
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：索引帧起始标识不再是 0x184D2A5E。",
        ),
    })

    # 4. Set reserved bit 2 while leaving checksum and unused bits untouched.
    data = bytearray(source)
    offset = multi["table"]["descriptor_offset"]
    original = data[offset : offset + 1]
    data[offset] |= 0x04
    cases.append({
        "id": 4,
        "file": "04-reserved-bit-set.zst",
        "kind": "nonzero_reserved_bits",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Seek_Table_Descriptor.Reserved_Bits", "set_bit_2", offset,
            original, data[offset : offset + 1], reserved_mask="0x7c",
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：规范要求为 0 的 Reserved_Bits 中含非零位。",
        ),
    })

    # 5. Declare two frames although three physical index entries remain.
    data = bytearray(source)
    table = multi["table"]
    offset = table["frame_count_offset"]
    original = data[offset : offset + 4]
    put_u32(data, offset, table["frame_count"] - 1)
    cases.append({
        "id": 5,
        "file": "05-frame-count-mismatch.zst",
        "kind": "frame_count_mismatch",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Number_Of_Frames", "decrement_u32", offset,
            original, data[offset : offset + 4],
            declared_frame_count=table["frame_count"] - 1,
            actual_index_entries=table["frame_count"],
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：尾部声明 2 帧，但索引区域实际保留 3 条记录，帧头位置随之不一致。",
        ),
    })

    # 6. Increase frame 0's compressed size without moving any frame bytes.
    data = bytearray(source)
    table = multi["table"]
    entry = table["entries"][0]
    offset = entry["compressed_offset"]
    original = data[offset : offset + 4]
    old_size = entry["compressed_size"]
    put_u32(data, offset, old_size + 1)
    cases.append({
        "id": 6,
        "file": "06-compressed-size-mismatch.zst",
        "kind": "compressed_size_cumulative_mismatch",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Seek_Table_Entries[0].Compressed_Size", "increment_u32", offset,
            original, data[offset : offset + 4], frame_index=0,
            declared_compressed_size=old_size + 1,
            actual_compressed_size=old_size,
            cumulative_compressed_size=table["table_start"] + 1,
            seek_table_offset=table["table_start"],
        ),
        "expected_behavior": expected(
            "open", "打开时拒绝：压缩帧长度累计值比索引起点多 1 字节。",
            required_check="校验 sum(Compressed_Size) == seek_table_offset。",
        ),
    })

    # 7. Increase frame 1's decompressed size; compressed payload is unchanged.
    data = bytearray(source)
    table = multi["table"]
    entry = table["entries"][1]
    offset = entry["decompressed_offset"]
    original = data[offset : offset + 4]
    old_size = entry["decompressed_size"]
    put_u32(data, offset, old_size + 1)
    cases.append({
        "id": 7,
        "file": "07-decompressed-size-mismatch.zst",
        "kind": "decompressed_size_mismatch",
        "source": source_record(multi),
        "data": bytes(data),
        "modification": modification(
            "Seek_Table_Entries[1].Decompressed_Size", "increment_u32", offset,
            original, data[offset : offset + 4], frame_index=1,
            declared_decompressed_size=old_size + 1,
            actual_decompressed_size=old_size,
        ),
        "trigger": read_trigger(multi, 1),
        "expected_behavior": expected(
            "read", "读取目标原文字节区间并到帧尾时报告解压长度不一致：索引声明 1025 字节，实际产生 1024 字节。",
            required_check="在目标帧结束时比较实际输出字节数与索引 Decompressed_Size。",
        ),
    })

    # 8. Change only frame 1's index checksum, not its compressed payload.
    source = checksummed["archive"]
    data = bytearray(source)
    table = checksummed["table"]
    entry = table["entries"][1]
    offset = entry["checksum_offset"]
    original = data[offset : offset + 4]
    data[offset] ^= 0x01
    cases.append({
        "id": 8,
        "file": "08-index-checksum-mismatch.zst",
        "kind": "index_checksum_mismatch",
        "source": source_record(checksummed),
        "data": bytes(data),
        "modification": modification(
            "Seek_Table_Entries[1].Checksum", "xor_first_byte_with_0x01", offset,
            original, data[offset : offset + 4], frame_index=1,
            original_checksum=f"0x{entry['checksum']:08x}",
            mutated_checksum=f"0x{entry['checksum'] ^ 1:08x}",
            checksum_algorithm="XXH64(uncompressed frame, seed=0) 的低 32 位，小端存储",
        ),
        "trigger": read_trigger(checksummed, 1),
        "expected_behavior": expected(
            "read", "读取目标原文字节区间并到帧尾时报告索引校验和失败；不得返回校验通过。",
            required_check="对目标帧全部解压输出计算 XXH64，比较低 32 位与被修改的索引 Checksum。",
        ),
    })
    return cases


def verify_mutation(case, loaded):
    source = loaded[case["source"]["archive"].split("/")[-1]]["archive"]
    data = case["data"]
    mod = case["modification"]
    if case["id"] == 1:
        if data != source[:-1]:
            raise ValueError("case 1 is not a pure one-byte truncation")
        return
    if len(data) != len(source):
        raise ValueError(f"case {case['id']} unexpectedly changed file length")
    changed = [index for index, (left, right) in enumerate(zip(source, data)) if left != right]
    # Compare byte strings rather than hex characters when deriving offsets.
    original = bytes.fromhex(mod["original_hex"])
    mutated = bytes.fromhex(mod["mutated_hex"])
    expected_changed = [
        mod["offset"] + index
        for index, (left, right) in enumerate(zip(original, mutated))
        if left != right
    ]
    if changed != expected_changed:
        raise ValueError(
            f"case {case['id']} changed {changed}, expected {expected_changed}"
        )
    if data[mod["offset"] : mod["end_exclusive"]] != mutated:
        raise ValueError(f"case {case['id']} has wrong replacement bytes")
    for trigger_key in ("trigger",):
        if trigger_key in case:
            trigger = case[trigger_key]
            plaintext = loaded[case["source"]["archive"].split("/")[-1]]["source"]
            selected = plaintext[trigger["offset"] : trigger["end_exclusive"]]
            if len(selected) != trigger["length"]:
                raise ValueError(f"case {case['id']} has an invalid trigger range")
            if sha256(selected) != trigger["original_range_sha256"]:
                raise ValueError(f"case {case['id']} trigger range hash mismatch")


def readme(cases):
    rows = []
    for case in cases:
        trigger = "打开归档"
        if "trigger" in case:
            item = case["trigger"]
            trigger = f"读取原文 [{item['offset']}, {item['end_exclusive']})，共 {item['length']} 字节并到帧尾"
        rows.append(
            f"| {case['id']} | `{case['file']}` | {case['modification']['field']} "
            f"@ `{case['modification']['offset']}` | {trigger} | "
            f"{case['expected_behavior']['observable']} |"
        )
    table = "\n".join(rows)
    return f"""# moonseekzst 损坏归档测试样本

本目录包含 8 个 **Seekable Zstd** 单点异常样本。它们由 `../reference-fixtures/samples/` 中上游 Zstd v1.5.7 生成的正常归档复制后修改而来；参考目录始终只读。生成器只使用 Python 标准库，不需要 zstd、第三方 Python 包或网络访问。

## 重新生成

在本目录运行：

```sh
python generate.py
```

脚本会验证参考 `manifest.json` 中的来源 SHA-256、正常归档的索引结构和帧长，再覆盖生成 `samples/` 中的 8 个 `.zst`、本目录的 `manifest.json` 和本 README。每个异常归档都会做来源逐字节差异检查，清单中的样本 SHA-256 也会重新读取核对。输出不含时间戳，因此同一输入下重复生成的文件内容和哈希一致。

## 主 Agent 如何接入

1. 将 `samples/` 和 `manifest.json` 作为 MoonBit 测试输入；不要在测试中修复或重新压缩异常归档。
2. 对 `expected_behavior.phase == "open"` 的样本，断言打开/初始化 seekable reader 时失败，不得静默接受。
3. 对第 7、8 项，先允许打开，再按 `trigger` 中给出的 **未压缩原文** 零基偏移和长度发起读取。必须读取整个区间并处理到目标帧尾，再断言 `expected_behavior.observable` 描述的可观察失败。
4. 具体 MoonBit 错误类型、错误消息和 API 名称由主 Agent 决定；本清单只约定阶段与可观察结果。第 6 项要求实现累计压缩长度与索引起点的严格一致性检查。
5. 正常归档仍使用 `../reference-fixtures/`；本目录只覆盖负例，不替代正常解压与区间读取测试。

字节位置均为从文件开头计算的零基偏移，`end_exclusive` 为开区间末端；多字节整数均为小端。第 7、8 项的触发偏移则是解压后原文的零基偏移，不是压缩文件偏移。

| # | 文件 | 修改字段及文件偏移 | 触发条件 | 预期行为 |
|---|---|---|---|---|
{table}

格式依据：[Seekable Zstd 格式规范]({SPEC_URL})。预期行为是本项目对合规解码器的测试契约；尚未在 MoonBit 实现上执行。
"""


def main():
    loaded = load_reference()
    cases = build_cases(loaded)
    if len(cases) != 8:
        raise ValueError("exactly eight negative cases are required")
    SAMPLES.mkdir(exist_ok=True)
    public_cases = []
    for case in cases:
        verify_mutation(case, loaded)
        path = SAMPLES / case["file"]
        path.write_bytes(case["data"])
        written = path.read_bytes()
        if written != case["data"]:
            raise ValueError(f"written bytes differ: {case['file']}")
        public = {key: value for key, value in case.items() if key != "data"}
        public["archive_bytes"] = len(written)
        public["sha256"] = sha256(written)
        public_cases.append(public)
        print(f"{case['id']}: {case['file']}  {public['sha256']}")

    manifest = {
        "format": {
            "name": "Seekable Zstd negative fixtures",
            "specification": SPEC_URL,
            "specification_version": "0.1.0",
            "byte_order": "little-endian",
            "offset_convention": "zero-based; end_exclusive is excluded",
        },
        "generator": {
            "command": "python generate.py",
            "python": "3.9+",
            "dependencies": "Python standard library only",
            "reference_directory": "../reference-fixtures",
        },
        "cases": public_cases,
        "generator_verification": {
            "reference_sha256_checked": True,
            "reference_seek_tables_checked": True,
            "single_fault_byte_differences_checked": True,
            "written_sample_sha256_checked": True,
            "moonbit_behavior_checked": False,
        },
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (ROOT / "manifest.json").write_bytes(manifest_bytes)
    (ROOT / "README.md").write_bytes(readme(public_cases).encode("utf-8"))

    reread = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    for case in reread["cases"]:
        data = (SAMPLES / case["file"]).read_bytes()
        if len(data) != case["archive_bytes"] or sha256(data) != case["sha256"]:
            raise ValueError(f"manifest verification failed: {case['file']}")
    print("Verified 8 single-fault samples and manifest hashes; MoonBit behavior remains to be tested.")


if __name__ == "__main__":
    main()

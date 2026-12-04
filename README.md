# moonseekzst

[![CI](https://github.com/Sakuraqwq1/moonseekzst/actions/workflows/ci.yml/badge.svg)](https://github.com/Sakuraqwq1/moonseekzst/actions/workflows/ci.yml)
[![mooncakes.io](https://img.shields.io/badge/mooncakes.io-Sakuraqwq1%2Fmoonseekzst-blue)](https://mooncakes.io/docs/Sakuraqwq1/moonseekzst)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-green.svg)](LICENSE)

Seekable Zstandard 文件读写和原文字节区间提取库，面向大型日志与二进制归档。打开归档时读取尾部与索引，随后按原文偏移定位命中的独立压缩帧。核心库与帧编解码均为 MoonBit。原生命令行的本地文件适配使用标准文件 I/O。

## 用法

在另一模块中运行 `moon add Sakuraqwq1/moonseekzst` 即可安装使用（完整版本变更见 [CHANGELOG.md](CHANGELOG.md)）。在源码目录可直接构建本模块，依赖为 `gaato/zstd@0.6.0`。

在调用方的 MoonBit 包中将 `Sakuraqwq1/moonseekzst` 导入为 `@seek`。

```moonbit
fn demo(input : Bytes) -> Bytes raise @seek.ArchiveError {
  let packed = @seek.compress(input, frame_size=1024, checksums=true)
  let archive = @seek.Archive::open(@seek.Source::from_bytes(packed))
  archive.read_range(0L, input.length().min(32))
}
```

- `compress` 写出内存归档。`write_archive` 从 `Source` 按帧读取，逐帧写给调用方提供的 sink，末尾写 Seek Table。source 和 sink 由调用方管理。
- `Source::new` 接收 `Int64` 文件大小和同步读取回调（返回请求的 `Bytes`）。一次操作内，数据源应保持内容稳定。在浏览器 `wasm-gc` 环境下接入异步 `fetch` Range 请求时，可通过预取缓存 / 异步桥接（或在 Web Worker 中做同步 Range 读取）向该同步回调供数。
- `Archive::open` 仅读取尾部 9 字节 footer 与完整 Seek Table 表头及表项（不读取数据帧），支持有或无校验和的索引；`frame_count`、`plain_size`、`has_checksums` 和 `frame` 可查询索引。随后的 `read_range` / `read_range_to` 仅读取覆盖目标区间的命中压缩帧。
- `read_range_to` 用 64 位长度把每帧切片依次写给调用方，适合大区间。Windows Native CLI 的 `extract` 使用该入口。调用方负责在失败后处理部分输出。
- `read_range` 的起点是零基 `Int64` 原文偏移，长度用 `Int32`。读取时检查单帧边界、输出上限、实际解压长度和索引校验和。`Archive::extract` 可传入自定义解码器。
- `write_archive` 与 `compress` 默认每帧 1 MiB（可指定 1 字节至 32 MiB），硬性上限为 1,000,000 帧；`Archive::open` 的 `max_frames` 默认 1,000,000（调用方可调），`read_range` / `read_range_to` / `verify` 默认每个命中帧的压缩和解压长度各不超过 64 MiB。低层 `encode_table` 与返回 `Bytes` 的内存归档/提取受 MoonBit `Bytes` 缓冲区长度上限约束。

在仓库根目录运行示例：

```sh
moon run examples/round_trip
moon run examples/counting_source
moon run examples/stream_range
```

三个示例分别演示内存往返、自定义 `Source` 的真实读取统计，以及流式写归档和跨帧提取。

## 本地文件 CLI

```powershell
moon run --target native cmd/moonseekzst -- pack app.log app.zst 1024
moon run --target native cmd/moonseekzst -- info app.zst
moon run --target native cmd/moonseekzst -- extract app.zst 1001 91 slice.bin --trace-reads
```

`pack` 默认写索引校验和，末尾可传 `--no-checksum`。CLI 使用 64 位文件寻址，`--trace-reads` 输出压缩偏移和实际读取长度。`info --json` 输出结构化索引；64 位偏移和原文总长以十进制字符串传输，便于精确处理。

`verify` 会逐帧校验帧边界、Zstd 解码与解压长度，且不生成解压文件；存在索引校验和时一并核对 XXH64 低 32 位（无校验和时，仍可正常解码且长度不变的静默内容篡改不保证能被检出）。帧级失败（`InvalidFrame` / `ChecksumMismatch`）报告零基帧号，读取越界或超限等其它错误不携带帧号。输出路径需可新建。输入和输出文件名支持空格，Windows 复跑覆盖了中文文件名。

## 干净环境验收

从 GitHub 检出仓库。需要 MoonBit、Python 3.9+、GCC 和 Zstd CLI。实测版本见 [DEPENDENCIES.md](DEPENDENCIES.md)。在仓库根目录运行：

```powershell
python tools/acceptance.py --work-dir "$env:TEMP/moonseekzst-acceptance"
```

脚本读取仓库的 `test-support`。默认下载并校验 Zstd v1.5.7 官方源码，再用 GCC 构建参考工具。可用 `--reference-tool` 复用已构建的工具，用 `--moon`、`--zstd` 指定工具位置。已有发布原包的离线环境可传 `--dependency-dir`，脚本会核对原包 SHA-256。

验收读取既有样本与清单，把构建、命令及结果写入 `--work-dir` 下独立目录。查阅其中的 `acceptance-results.json` 获取完整命令、字节对比哈希、负例失败阶段和真实文件读取记录。

当前验收还生成一份原文超过 4 GiB 的磁盘归档，测试 CLI 跨越及位于 4 GiB 之后的提取。压缩归档本身很小。 Linux CI 另用稀疏归档实测超过 4 GiB 的压缩文件偏移，并验证输出与预期内容相同。

### v0.1.2 Windows 实测 · 2026-12-02

| 验证 | native | wasm-gc |
|---|---:|---:|
| 核心单测 | 32/32 | 32/32 |
| 官方归档 → 正式库 | 7/7 切片 | 7/7 切片 |
| 正式库 → 官方 Seekable 跨帧提取 | 91 字节一致 | 91 字节一致 |
| 正式库 → 普通 `zstd -dc` | 5,767 字节一致 | 5,767 字节一致 |
| 生成样本的上游差分验证 | 9/9 | 9/9 |
| 损坏归档 | 6 项打开拒绝、2 项读取拒绝 | 6 项打开拒绝、2 项读取拒绝 |

读取负例都先成功打开，再请求原文 `[1024, 2048)`。第 7 项报告索引声明 1,025 字节，实际解压出 1,024 字节。第 8 项报告第二帧的索引校验和失败。

原生 CLI 对三帧归档提取 `[1040, 1072)` 时，实际文件读取为 `(1797, 9)`、`(1765, 32)`、`(592, 592)`。三个元组依次是尾部、表头与表项、命中的第二帧。跨帧提取 `[997, 1074)` 只多读一个命中帧。每组结果均与原文逐字节相同。

`info --json` 核对了两个三帧样本的原文总长和校验和标志（2,969 字节、关闭和 2,067 字节、开启）。篡改第二个数据帧后，`verify` 以退出码 1 报告 `InvalidFrame: frame 1`。Windows 原生 CLI 的两组 4 GiB 原文偏移切片均通过字节对比。

## 按需读取基准

运行 `python tools/benchmark_reads.py --work-dir ./bench-output`，需要 Python 3.9+ 和 MoonBit。脚本用固定种子生成 16 MiB 合成数据，对三种帧长提取同一段 91 字节跨帧切片，验证输出并统计尾部、索引及命中帧的实际读取量。一次 Windows 本机复跑中，64 KiB、256 KiB 与 1 MiB 帧分别读取归档的 0.800%、3.130% 与 12.501%。脚本将本次结果写入 JSON。

参见 [归档格式](docs/format.md)、[读写设计](docs/design.md)、[版本记录](CHANGELOG.md)、[许可证](LICENSE) 和 [第三方来源](DEPENDENCIES.md)。

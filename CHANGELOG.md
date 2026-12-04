# Changelog

## 0.1.4 · 2026-12-04

- 新增 `.gitattributes` 并将全部受跟踪文本文件统一为 LF 行尾，避免 Windows 下打包产物与 Git blob 产生 CRLF 差异。
- 在 `README.md` 与 `docs/design.md` 中精确界定 `verify` 校验范围（无索引校验和时不保证检出仍可正常解码且长度不变的静默内容篡改）、`Archive::open` 读取整个 Seek Table 的行为、`Source` 同步回调在浏览器 `wasm-gc` 下通过预取缓存/异步桥接接入的方式、各入口帧数上限与 `ArchiveError` 携带零基帧号的变体范围。
- 加固 `tools/acceptance.py` 回归断言（单测总数要求 `>= 32`，`verify` 篡改第二帧要求退出码恰为 `1` 并保留零基帧号 `1` 断言），并在 `range_boundaries_wbtest.mbt` 补充 `write_archive` 的 `1,000,000` / `1,000,001` 帧数上限精确边界测试。

## 0.1.3 · 2026-12-03

- 扩充 GitHub Actions CI 至 Linux / macOS / Windows 三平台，新增三个示例的 `native` / `wasm-gc` 双后端运行验证与 `.mbti` 接口同步检查。
- 更新 README 状态徽章与安装说明，移除发布前措辞；核心库、CLI 与测试行为相对 0.1.2 无变更。

## 0.1.2 · 2026-12-02

- 将 `@buffer.Buffer::write_bytes` 迁移为 `write_bytesview`，消除 `moonc v1.0.0-rc1`（`0.1.20261126`）下的废弃告警 `[0020]`，恢复 `moon check --deny-warn` 与双平台 CI 全绿。
- 补齐并提交各包的 `pkg.generated.mbti` 接口文件。

## 0.1.1 · 2026-12-02

- 新增 `Archive::verify` 与原生 CLI 的 `verify`，逐帧验证帧边界、解压长度和可选校验和，并报告损坏帧的零基编号。
- 新增 CLI 的 `info --json`，提供机器可读的索引详情。原文总长及偏移保留为十进制字符串。
- 新增 `Archive::read_range_to`，以 64 位区间长度逐帧写出已校验的切片。原生 CLI 的 `extract` 使用该接口，并在晚到的读取错误发生时清理部分输出。
- 在 Windows 实际归档上验证跨越和超过 4 GiB 的原文偏移，在 Linux 稀疏归档上验证超过 4 GiB 的压缩文件偏移。按需读取基准报告 64 KiB、256 KiB 和 1 MiB 帧的真实读取量。
- 新增 GitHub Actions，在 Windows 和 Linux 上运行禁止警告检查、格式检查及 native、wasm-gc 双后端测试。Linux 还运行上游互操作验收。
- 扩充双向 Zstd 互操作验收，按多种帧大小和校验和设置进行差分比对。负例文档根据清单列出两种失败阶段，验收核对双后端对 8 个负例的处理。
- 新增 16 个单测，覆盖帧长与区间限制、固定种子随机切片、按需读取轨迹、流式写入、sink 错误与归档字节一致性。
- 新增三个可运行示例，并记录 Seek Table 布局、校验和、Source 和 sink 契约及错误分类。
- 扩充 CLI 验收，验证两种校验和模式下的 JSON 帧数、原文总长及标志，并记录篡改帧的 `verify` 退出码和确切帧号。

## 0.1.0 · 2026-12-01

- 实现 Seekable Zstd 分帧写入、标准尾部索引和按原文偏移提取。支持带索引校验和及无索引校验和的归档。
- 使用 `gaato/zstd@0.6.0` 编解码独立帧。读取时验证帧边界、解压长度和可选 XXH64 校验和。
- 提供 Windows Native 已实测的 `pack`、`info` 和 `extract` 命令，支持查看真实文件读取区间。
- 提供离线验收和发布包。相较 RC1，移除复验说明中的个人路径，支持在验收目录重建官方参考工具，并补齐许可证及分发范围。库和 CLI 的功能范围与 RC1 一致。


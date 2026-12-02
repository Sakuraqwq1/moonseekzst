# moonseekzst 损坏归档测试样本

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
| 1 | `01-truncated-end.zst` | file_end @ `1805` | 打开归档 | 打开时拒绝：文件末尾不含完整的 9 字节 Seek Table Footer。 |
| 2 | `02-bad-footer-magic.zst` | Seekable_Magic_Number @ `1805` | 打开归档 | 打开时拒绝：尾部 Seekable_Magic_Number 不再是 0x8F92EAB1。 |
| 3 | `03-bad-seek-table-skippable-magic.zst` | Skippable_Magic_Number @ `1765` | 打开归档 | 打开时拒绝：索引帧起始标识不再是 0x184D2A5E。 |
| 4 | `04-reserved-bit-set.zst` | Seek_Table_Descriptor.Reserved_Bits @ `1801` | 打开归档 | 打开时拒绝：规范要求为 0 的 Reserved_Bits 中含非零位。 |
| 5 | `05-frame-count-mismatch.zst` | Number_Of_Frames @ `1797` | 打开归档 | 打开时拒绝：尾部声明 2 帧，但索引区域实际保留 3 条记录，帧头位置随之不一致。 |
| 6 | `06-compressed-size-mismatch.zst` | Seek_Table_Entries[0].Compressed_Size @ `1773` | 打开归档 | 打开时拒绝：压缩帧长度累计值比索引起点多 1 字节。 |
| 7 | `07-decompressed-size-mismatch.zst` | Seek_Table_Entries[1].Decompressed_Size @ `1785` | 读取原文 [1024, 2048)，共 1024 字节并到帧尾 | 读取目标原文字节区间并到帧尾时报告解压长度不一致：索引声明 1025 字节，实际产生 1024 字节。 |
| 8 | `08-index-checksum-mismatch.zst` | Seek_Table_Entries[1].Checksum @ `1240` | 读取原文 [1024, 2048)，共 1024 字节并到帧尾 | 读取目标原文字节区间并到帧尾时报告索引校验和失败；不得返回校验通过。 |

格式依据：[Seekable Zstd 格式规范](https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/zstd_seekable_compression_format.md)。预期行为是本项目对合规解码器的测试契约；尚未在 MoonBit 实现上执行。

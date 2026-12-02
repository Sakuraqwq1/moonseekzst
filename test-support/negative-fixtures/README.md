# moonseekzst 损坏归档测试样本

本目录包含 8 个 **Seekable Zstd** 单点异常样本。它们由 `../reference-fixtures/samples/` 中上游 Zstd v1.5.7 生成的正常归档复制后修改而来；参考目录始终只读。生成器只使用 Python 标准库，不需要 zstd、第三方 Python 包或网络访问。

## 重新生成

在本目录运行：

```sh
python generate.py
```

脚本会验证参考 `manifest.json` 中的来源 SHA-256、正常归档的索引结构和帧长，再覆盖生成 `samples/` 中的 8 个 `.zst`、本目录的 `manifest.json` 和本 README。每个异常归档都会做来源逐字节差异检查，清单中的样本 SHA-256 也会重新读取核对。输出不含时间戳，因此同一输入下重复生成的文件内容和哈希一致。

## 验证失败阶段

[`tools/acceptance.py`](../../tools/acceptance.py) 直接读取样本和清单，已在 `native` 和 `wasm-gc` 上验证下表的八项行为。第 1 至 6 项在打开归档时失败。第 7、8 项可以打开，读取原文 `[1024, 2048)` 并解压到第二帧末尾时，分别报告解压长度和索引校验和错误。验收脚本在两个后端分别核对失败阶段和错误消息。

表中的修改位置是从压缩文件开头计算的零基偏移。第 7、8 项的读取位置以解压后的原文为准，`end_exclusive` 表示不含末尾。多字节整数使用小端字节序。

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

归档布局依据 [Seekable Zstd 格式规范](https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/zstd_seekable_compression_format.md)。正常归档和切片见 [`reference-fixtures`](../reference-fixtures/)。

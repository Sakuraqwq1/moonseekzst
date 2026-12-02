# Seekable Zstd 归档格式

moonseekzst 写出的归档由零个或多个独立压缩的 Zstd 数据帧组成，末尾紧跟一个装载 Seek Table 的 Zstd skippable frame。普通 Zstd 解码器可以依次解压数据帧并跳过该表。归档中的多字节整数均采用小端序。

| 区域 | 长度 | 内容 |
| --- | ---: | --- |
| 数据区 | 各帧的压缩长度之和 | 按原文顺序排列的数据帧 |
| Seek Table 帧头 | 8 字节 | 4 字节魔数 `0x184D2A5E`，随后是 4 字节无符号 payload 长度 |
| Seek Table 表项 | 每项 8 或 12 字节 | 按数据帧顺序排列，一帧一项 |
| Seek Table footer | 9 字节 | 帧数、描述符、尾部魔数 |

帧头中的 payload 长度是全部表项长度加 9，包含 footer。空原文写出零个数据帧，归档仅包含 17 字节的 Seek Table 帧。

## 表项

| 字段 | 长度 | 含义 |
| --- | ---: | --- |
| `Compressed_Size` | 4 字节 | 对应帧的完整压缩长度 |
| `Decompressed_Size` | 4 字节 | 对应帧解压后的长度，空帧或可跳过帧可为 0 |
| `Checksum` | 4 字节，可选 | 对应数据帧**完整解压内容**的 XXH64 低 32 位，种子为 0 |

前面各帧的压缩长度之和给出当前帧的文件偏移。前面各帧的解压长度之和给出当前帧在原文中的偏移。提取帧内一小段时，也要用整帧解压内容核对表项校验和。

`archive.mbt` 中的 `pack_frames` 对每个原文帧调用 `checksum32(plain[:])`，流式写入路径使用同一算法。随后 `encode_table` 将该值按小端序写入对应表项。

## 9 字节 footer

| 偏移 | 字段 | 长度 | 含义 |
| ---: | --- | ---: | --- |
| 0 | `Number_Of_Frames` | 4 字节 | 数据区的帧数 |
| 4 | `Seek_Table_Descriptor` | 1 字节 | 位 7 表示每个表项都包含校验和。位 6 至 2 保留且必须为 0。读端忽略位 1 至 0，写端将它们置 0。 |
| 5 | `Seekable_Magic_Number` | 4 字节 | `0x8F92EAB1`，位于压缩文件最后 4 字节 |

Footer 只有这三个字段，没有整表校验和字段。

参见 [Zstandard Seekable Format 0.1.0](https://github.com/facebook/zstd/blob/v1.5.7/contrib/seekable_format/zstd_seekable_compression_format.md)。

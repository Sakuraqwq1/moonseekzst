# moonseekzst 上游参考样本

这套小样本由 Meta Zstd v1.5.7 的官方 Seekable C 实现写出。区间期望值由原文直接切片生成，再跟官方 Seekable API 的输出逐字节比较。3 个归档也已用普通 zstd v1.5.7 完整解压，输出与原文逐字节相等。

| 样本 | 解压后帧大小（字节） | 索引校验和 | 已验证区间（偏移、长度） |
|---|---|---|---|
| single-no-checksum | 731 | 无 | (117, 43)、(708, 23) |
| multi-no-checksum | 1024、1024、921 | 无 | (997, 77)、(2940, 29) |
| short-tail-checksum | 1024、1024、19 | 有 | (997, 77)、(2038, 29)、(2048, 19) |

偏移从 0 开始，指向解压后的字节序列。压缩级别为 3，最大解压帧大小为 1024 字节。样本目录里的 .zst 是压缩归档，与归档同名的 .bin 是原文，*.expected.bin 是区间期望值。manifest.json 记录每个文件的 SHA-256、实际帧长和区间参数。commands.txt 记录本次构建、生成、检查及验证命令。

有 Python 3.9+、GCC 和 zstd 的环境，可以在此目录运行 python generate.py，从固定的上游源码构建参考程序并重新生成、验证这些样本。_build 是构建缓存，样本使用方只需 samples 和 manifest.json。本次用 Windows 上的 GCC 16.1.0 和普通 zstd v1.5.7 验证。

[上游 Zstd v1.5.7](https://github.com/meta/zstd/releases/tag/v1.5.7) · [同版本 Seekable 参考实现](https://github.com/meta/zstd/tree/v1.5.7/contrib/seekable_format)

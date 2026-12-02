# 依赖来源

| 组件 | 版本 | 用途与来源 |
|---|---|---|
| MoonBit CLI | 0.1.20261126，ccd306a | Windows 本机工具链 |
| MoonBit 编译器 | v1.0.0-rc1+3c0520448，2026-11-26 | Windows 本机工具链 |
| `gaato/zstd` | 0.6.0 | 正式库使用的纯 MoonBit 帧编解码器，[Mooncakes](https://mooncakes.io/docs/gaato/zstd@0.6.0)、[源码](https://github.com/gaato/codecs.mbt) |
| `gaato/codec`、`gaato/codec_bytes` | 0.1.1、0.1.2 | Mooncakes 索引记录的传递依赖 |
| Zstandard | 1.5.7 | 以同版源码构建的 Seekable 参考工具已通过双向验收。普通 CLI 已通过完整解压校验。[发布页](https://github.com/facebook/zstd/releases/tag/v1.5.7) |
| Python | 3.14.7 | 本机验证脚本 |

正式库使用 MoonBit 标准库实现表头、表项、尾部与 XXH64 的低 32 位校验和。格式定义来自 [Zstandard Seekable 格式 0.1.0](https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/zstd_seekable_compression_format.md)。哈希算法参照 [xxHash 算法规范](https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md)，实测与普通 Zstd 帧的校验字段相符。

候选包的注册表记录标注 Apache-2.0。验收使用 Mooncakes 发布原包，三份归档的 SHA-256 均与下表一致。

| 版本 | Mooncakes 索引校验值 |
|---|---|
| `gaato/zstd@0.6.0` | `b97cd3b8c59226ab53cb6531dda05b2e4a421ab7d174cf86ae69f551a2f8aeef` |
| `gaato/codec@0.1.1` | `fd1d051aab08e8cdd180b943ae8e54900dc232d9c17ebef9c02486d19f63ecab` |
| `gaato/codec_bytes@0.1.2` | `71d254a3dde6c4659b32a43b34400c34fab60f5609da90e72007805a7b8eed37` |

## 官方互操作工具与夹具

- 模块发布包分发项目自有源码、CLI、验收脚本和许可证。注册表按模块声明提供依赖。
- 验证包内的三个 Mooncakes ZIP 保留发布原样及 Apache-2.0 许可证。zstd 0.6.0 ZIP 另有 NOTICE，载明其中上游测试数据的 BSD 许可与归属。
- 验证包内的 Zstd v1.5.7 是 [上游发布源码](https://github.com/facebook/zstd/releases/tag/v1.5.7)，保留 BSD 许可证及 GPLv2 选项文本。本项目使用 BSD 条款取得参考实现，源码 ZIP 校验值在夹具清单中。
- 参考工具是随夹具保存的 C 包装器，调用同版 Zstd Seekable API。验收在工作目录中从源码构建参考工具，或使用调用方通过 --reference-tool 指定的程序。参考工具及 Zstd 源码属于验收材料。
- 正例是生成器用确定性字节序列和官方参考工具产生的三份归档、原文及七组切片。负例是对这些归档定点修改所得。原始生成脚本、清单、SHA-256 与复验记录随验证包交付。
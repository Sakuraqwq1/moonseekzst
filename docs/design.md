# 读写设计

## Source 与 sink

`Source::new(length, read_at)` 将数据源表示为长度已知的稳定快照。长度和回调偏移均为 `Int64`，单次请求长度为 `Int32`。回调为同步接口，需要支持随机访问并返回恰好请求的字节数；在浏览器 `wasm-gc` 环境下对接异步 `fetch` Range 时，须通过预取缓存 / 异步适配层（或在 Web Worker 中执行同步 Range）向其供数。归档打开后仍保留该回调，调用方须保证后续读取看到同一个快照。`Source::from_bytes` 提供内存适配。文件、网络和资源的生命周期由调用方管理。

`write_archive` 从 Source 顺序读取原文并逐帧压缩。sink 每次接收一个完整的压缩帧，最后一次接收完整的 Seek Table。库为写表保留每帧元数据。`compress` 使用内存 sink 收集同样的输出。

`read_range_to` 以 `Int64` 表示区间长度，按原文顺序将每个命中帧的已校验切片作为 `BytesView` 交给 sink。`read_range` 接受 `Int32` 长度，并将相同的切片收集为一个 `Bytes`。两个流式入口均会传播 sink 抛出的 `ArchiveError`，调用方可用 `ArchiveError::sink_error` 报告写入失败。发生错误时，调用方负责处理已写入的部分输出。

## 限制

| 路径 | 默认值与规则 |
| --- | --- |
| `write_archive`、`compress` | 默认每帧 1 MiB，接受 1 字节至 32 MiB，最多写入 1,000,000 个帧并默认启用表项校验和 |
| `Archive::open` | `max_frames` 默认为 1,000,000（调用方可调）。表头和表项需能放入一次 `Bytes` 读取 |
| `encode_table` | 低层索引序列化不额外限制 1,000,000 帧，仅受 `Bytes` 缓冲区容量上限约束 |
| `read_range`、`read_range_to`、`extract`、`verify` | `max_frame_bytes` 默认为 64 MiB，每个待解码帧的压缩长度和解压长度分别受限 |
| 内建帧解码器 | 解压输出上限为表项声明的解压长度，解码窗口限制为 `max_window_bits=26` |
| 内存归档 | `compress` 和 `pack_frames` 对输出应用 `Bytes` 长度上限（2,147,483,647 字节） |

## 打开和读取

1. `Archive::open` 先读取文件末尾的 9 字节 footer，检查魔数和描述符保留位，再按帧数及表项宽度检查 Seek Table 是否落在数据源内并满足帧数和读取长度限制。
2. 打开阶段第二次读取表头及所有表项，检查魔数、payload 长度、各帧压缩长度及其累计值是否与数据区一致，同时累计压缩偏移和原文偏移。帧内容在后续读取或验证时检查。
3. 提取时检查半开区间 `[offset, offset + length)` 是否落在原文内。合法的零长度区间立即返回，包括位于原文末尾的区间。非空区间通过二分查找定位首个命中帧，随后按顺序读取覆盖该区间的非空帧。
4. 每次解码前检查该帧的字节限制。内建解码器要求输入恰好对应一个帧，并按声明的解压长度约束输出。对自定义解码器，`Archive::extract` 也会传入输出上限，调用方负责遵守该上限和单帧契约。解码后，库核对实际解压长度和可选的整帧内容校验和，再交付所需切片。`verify` 对全部表项执行帧边界、解码、解压长度及可选索引校验和检查（包括零原文长度的表项）；当归档无索引校验和且帧本身不含 Zstd 内容校验和时，不保证检出仍能合法解码且长度不变的静默内容篡改。

## ArchiveError

帧号从 0 开始；仅 `InvalidFrame` 与 `ChecksumMismatch` 携带零基帧号，其它错误变体不携带帧号。可使用 `describe()` 取得带分类和详情的错误消息。

| 变体 | 触发条件 |
| --- | --- |
| `InvalidIndex(detail)` | footer 或 Seek Table 的结构不合法，或压缩长度的累计值未覆盖数据区 |
| `InvalidRange` | 偏移或长度为负，或区间超出原文长度 |
| `InvalidFrame(index, detail)` | 表项中的压缩长度不合法。也用于写表时缺少所需校验和，以及解码失败或实际解压长度与表项不符 |
| `ChecksumMismatch(index)` | 解压长度核对通过，完整解压内容的校验和与表项中的值不同 |
| `LimitExceeded(detail)` | 触发帧数、帧长或字节缓冲区限制 |
| `SourceError(detail)` | 读取超出 Source 范围，读取回调失败，返回长度与请求不同，或写入时发现原文 Source 长度为负 |
| `SinkError(detail)` | sink 使用 `ArchiveError::sink_error` 报告写入失败 |

参见 [Seekable Zstd 归档格式](format.md)。

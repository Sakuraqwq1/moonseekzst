///|
let default_frame_size : Int32 = 1024 * 1024

///|
let default_frame_limit : Int32 = 64 * 1024 * 1024

///|
let max_write_frame_size : Int32 = 32 * 1024 * 1024

///|
priv suberror FrameBoundaryError {
  WrongFrameBoundary
}

///|
fn decode_frame(input : BytesView, limit : Int32) -> Bytes raise {
  guard @zstd.frame_size(input) == input.length().to_int64() else {
    raise WrongFrameBoundary
  }
  @zstd.decompress(input, max_output=limit, max_window_bits=26)
}

///|
/// Extract [offset, offset + length) with the built-in Zstandard decoder.
pub fn Archive::read_range(
  self : Archive,
  offset : Int64,
  length : Int32,
  max_frame_bytes~ : Int32 = default_frame_limit,
) -> Bytes raise ArchiveError {
  self.extract(offset, length, decode_frame, max_frame_bytes~)
}

///|
/// Stream [offset, offset + length) to the sink, one verified frame at a time.
/// Bytes already accepted by the sink remain written if a later frame fails.
pub fn Archive::read_range_to(
  self : Archive,
  offset : Int64,
  length : Int64,
  write : (BytesView) -> Unit raise ArchiveError,
  max_frame_bytes~ : Int32 = default_frame_limit,
) -> Unit raise ArchiveError {
  self.extract_to(offset, length, decode_frame, max_frame_bytes, write)
}

///|
/// Validate the payload and optional checksum of every indexed frame.
pub fn Archive::verify(
  self : Archive,
  max_frame_bytes~ : Int32 = default_frame_limit,
) -> Unit raise ArchiveError {
  for i in 0..<self.frames.length() {
    let _ = self.decode_entry(i, decode_frame, max_frame_bytes)
  }
}

///|
/// Encode one frame at a time and send the frames and final seek table to a sink.
/// The caller is responsible for discarding an incomplete sink on failure.
pub fn write_archive(
  source : Source,
  write : (Bytes) -> Unit raise ArchiveError,
  frame_size~ : Int32 = default_frame_size,
  checksums~ : Bool = true,
) -> Unit raise ArchiveError {
  guard frame_size > 0 && frame_size <= max_write_frame_size else {
    raise LimitExceeded("frame size must be between 1 and 33554432 bytes")
  }
  guard source.length >= 0L else { raise SourceError("negative source length") }
  let chunk_size = frame_size.to_int64()
  let count = source.length / chunk_size +
    (if source.length % chunk_size != 0L { 1L } else { 0L })
  guard count <= default_max_frames.to_int64() else {
    raise LimitExceeded("too many frames; increase frame size")
  }
  let entries = Array(capacity=count.to_int())
  for offset = 0L; offset < source.length; {
    let size = (source.length - offset).min(chunk_size)
    let plain = source.read(offset, size.to_int())
    let compressed = @zstd.compress(plain[:], level=3)
    entries.push({
      compressed_size: compressed.length().reinterpret_as_uint(),
      plain_size: plain.length().reinterpret_as_uint(),
      checksum: if checksums {
        Some(checksum32(plain[:]))
      } else {
        None
      },
    })
    write(compressed)
    continue offset + size
  }
  write(encode_table(entries, checksums~))
}

///|
/// Write a complete Seekable Zstd archive to memory.
pub fn compress(
  input : Bytes,
  frame_size~ : Int32 = default_frame_size,
  checksums~ : Bool = true,
) -> Bytes raise ArchiveError {
  let output = @buffer.Buffer()
  write_archive(
    Source::from_bytes(input),
    (chunk : Bytes) => {
      guard chunk.length() <= 0x7fffffff - output.length() else {
        raise LimitExceeded("archive is too large for a Bytes value")
      }
      output.write_bytesview(chunk[:])
    },
    frame_size~,
    checksums~,
  )
  output.to_bytes()
}

///|
fn main {
  try {
    let input = b"seekable zstd"
    let packed = @seek.compress(input, frame_size=4)
    let archive = @seek.Archive::open(@seek.Source::from_bytes(packed))
    let restored = archive.read_range(0L, input.length())
    println("Recovered: \{@utf8.decode_lossy(restored[:])}")
    println("Frames: \{archive.frame_count()}")
  } catch {
    error => abort(error.describe())
  }
}

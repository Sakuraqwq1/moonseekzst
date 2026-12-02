///|
fn main {
  try {
    let source = @seek.Source::from_bytes(b"abcdefghijklmno")
    // Use a buffer as the archive sink in this in-memory example.
    let packed = @buffer.Buffer()
    @seek.write_archive(
      source,
      chunk => {
        println("Archive sink: \{chunk.length()} bytes")
        packed.write_bytesview(chunk[:])
      },
      frame_size=4,
    )
    let archive = @seek.Archive::open(
      @seek.Source::from_bytes(packed.to_bytes()),
    )
    println("Reading plaintext [3, 10) across three frames:")
    archive.read_range_to(3L, 7L, chunk => {
      println("Range sink: \{@utf8.decode_lossy(chunk)}")
    })
  } catch {
    error => abort(error.describe())
  }
}

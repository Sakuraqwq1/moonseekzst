///|
fn main {
  try {
    let packed = @seek.compress(b"abcdefghijklmnop", frame_size=4)
    let reads = Ref(0)
    let bytes_read = Ref(0L)
    let source = @seek.Source::new(packed.length().to_int64(), (offset, length) => {
      reads.val += 1
      bytes_read.val += length.to_int64()
      println("  read \{offset} \{length}")
      let start = offset.to_int()
      packed[start:start + length].to_owned()
    })
    println("Opening the archive:")
    let archive = @seek.Archive::open(source)
    println("Reading plaintext [5, 7):")
    let result = archive.read_range(5L, 2)
    println("Recovered: \{@utf8.decode_lossy(result[:])}")
    println(
      "Total: \{reads.val} reads, \{bytes_read.val} of \{packed.length()} archive bytes",
    )
  } catch {
    error => abort(error.describe())
  }
}

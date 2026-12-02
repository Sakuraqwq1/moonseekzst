///|
fn check_counted_range(
  offset : Int32,
  length : Int32,
  hit_frames : Array[Int32],
) -> Unit raise {
  let plain = b"abcdefghijklmnop"
  let packed = compress(plain, frame_size=4)
  let reads : Array[(Int64, Int32)] = []
  let total_bytes = Ref(0L)
  let packed_length = packed.length().to_int64()
  let source = Source::new(packed_length, (start, size) => {
    reads.push((start, size))
    total_bytes.val += size.to_int64()
    assert_true(
      start >= 0L && size > 0 && start + size.to_int64() <= packed_length,
    )
    packed[start.to_int():start.to_int() + size].to_owned()
  })
  let archive = Archive::open(source)
  assert_eq(archive.frame_count(), 4)
  let footer_offset = packed_length - 9L
  let table_prefix = 8 + 4 * 12
  let table_offset = footer_offset - table_prefix.to_int64()
  let index_reads = [(footer_offset, 9), (table_offset, table_prefix)]
  assert_eq(reads, index_reads)
  let index_bytes = (table_prefix + 9).to_int64()
  assert_eq(total_bytes.val, index_bytes)

  assert_eq(
    archive.read_range(offset.to_int64(), length),
    plain[offset:offset + length].to_owned(),
  )
  let expected = [..index_reads]
  let mut expected_bytes = index_bytes
  for index in hit_frames {
    guard archive.frame(index) is Some(frame) else { fail("missing frame") }
    let size = frame.entry.compressed_size.to_int64().to_int()
    expected.push((frame.compressed_offset, size))
    expected_bytes += size.to_int64()
  }
  assert_eq(reads, expected)
  assert_eq(total_bytes.val, expected_bytes)

  for i, read in reads {
    let (start, size) = read
    for j in 0..<i {
      let (other_start, other_size) = reads[j]
      assert_true(
        start + size.to_int64() <= other_start ||
        other_start + other_size.to_int64() <= start,
      )
    }
  }
}

///|
test "open reads only the index and a single-frame range reads only its frame" {
  check_counted_range(5, 2, [1])
}

///|
test "a range crossing a frame boundary reads just the two intersecting frames" {
  check_counted_range(6, 4, [1, 2])
}

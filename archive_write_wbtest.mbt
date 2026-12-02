///|
fn check_written_frames(raw : Bytes, sizes : Array[UInt32]) -> Unit raise {
  let chunks : Array[Bytes] = []
  write_archive(
    Source::from_bytes(raw),
    chunk => chunks.push(chunk),
    frame_size=8,
  )
  assert_eq(chunks.length(), sizes.length() + 1)
  let table = chunks.last().unwrap()
  assert_eq(table.length(), 17 + sizes.length() * 12)
  assert_eq(table[:4].to_owned(), b"\x5e\x2a\x4d\x18")
  let packed = @buffer.Buffer()
  for chunk in chunks {
    packed.write_bytesview(chunk[:])
  }
  let archive = Archive::open(Source::from_bytes(packed.to_bytes()))
  assert_eq(archive.frame_count(), sizes.length())
  assert_eq(archive.plain_size(), raw.length().to_int64())
  for index, size in sizes {
    guard archive.frame(index) is Some(frame) else { fail("missing frame") }
    assert_eq(frame.entry.plain_size, size)
    assert_eq(
      frame.entry.compressed_size.to_int64(),
      chunks[index].length().to_int64(),
    )
  }
  assert_eq(archive.read_range(0L, raw.length()), raw)
}

///|
test "write_archive emits only a seek table for empty input" {
  check_written_frames(b"", [])
}

///|
test "write_archive emits one frame and a seek table for an exact frame" {
  check_written_frames(b"abcdefgh", [8U])
}

///|
test "write_archive emits a partial frame for a non-multiple of the frame size" {
  check_written_frames(b"abcdefghijklm", [8U, 5U])
}

///|
test "write_archive preserves a one-byte final frame" {
  check_written_frames(b"abcdefghijklmnopq", [8U, 8U, 1U])
}

///|
test "write_archive stops at the sink error and skips subsequent frames and the table" {
  let attempts = Ref(0)
  let source = Source::from_bytes(b"abcdefghijklmnop")
  let error = failure(() => {
    write_archive(
      source,
      _ => {
        attempts.val += 1
        if attempts.val == 2 {
          raise ArchiveError::sink_error("interrupted write")
        }
      },
      frame_size=4,
    )
  })
  assert_true(error is Some(SinkError("interrupted write")))
  assert_eq(attempts.val, 2)
}

///|
fn check_writer_matches_compress(checksums : Bool) -> Unit raise {
  let raw = b"multiple frames and a tail"
  let streamed = @buffer.Buffer()
  write_archive(
    Source::from_bytes(raw),
    chunk => streamed.write_bytesview(chunk[:]),
    frame_size=8,
    checksums~,
  )
  let packed = streamed.to_bytes()
  assert_eq(packed, compress(raw, frame_size=8, checksums~))
  assert_eq(
    Archive::open(Source::from_bytes(packed)).has_checksums(),
    checksums,
  )
}

///|
test "compress and write_archive produce identical bytes with checksums" {
  check_writer_matches_compress(true)
}

///|
test "compress and write_archive produce identical bytes without checksums" {
  check_writer_matches_compress(false)
}

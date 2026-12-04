///|
test "a one-byte frame size makes one frame per input byte" {
  let raw = b"abc"
  let archive = Archive::open(Source::from_bytes(compress(raw, frame_size=1)))
  assert_eq(archive.frame_count(), 3)
  assert_eq(archive.plain_size(), 3L)
  assert_eq(archive.read_range(0L, 3), raw)
}

///|
test "the writer accepts a 32 MiB frame and rejects a larger setting" {
  let limit = 32 * 1024 * 1024
  assert_true(
    failure(() => compress(b"", frame_size=limit + 1)) is Some(LimitExceeded(_)),
  )
  let raw = Bytes::make(limit, b'x')
  let archive = Archive::open(
    Source::from_bytes(compress(raw, frame_size=limit)),
  )
  assert_eq(archive.frame_count(), 1)
  assert_eq(archive.plain_size(), limit.to_int64())
  assert_eq(archive.read_range(limit.to_int64() - 1L, 1), b"x")
}

///|
test "the frame-count limit accepts equality and rejects one extra entry" {
  let source = Source::from_bytes(compress(b"abc", frame_size=1))
  assert_eq(Archive::open(source, max_frames=3).frame_count(), 3)
  assert_true(
    failure(() => Archive::open(source, max_frames=2)) is Some(LimitExceeded(_)),
  )
}

///|
test "the selected-frame byte limit rejects an oversized decoded frame" {
  let raw = Bytes::make(1024, b'x')
  let archive = Archive::open(Source::from_bytes(compress(raw)))
  guard archive.frame(0) is Some(frame) else { fail("missing frame") }
  assert_true(frame.entry.compressed_size <= 1023U)
  assert_eq(archive.read_range(0L, 1, max_frame_bytes=1024), b"x")
  assert_true(
    failure(() => archive.read_range(0L, 1, max_frame_bytes=1023))
    is Some(LimitExceeded(_)),
  )
}

///|
test "range validation handles negative inputs, EOF and zero lengths" {
  let archive = Archive::open(Source::from_bytes(compress(b"abcd")))
  assert_true(failure(() => archive.read_range(-1L, 1)) is Some(InvalidRange))
  assert_true(failure(() => archive.read_range(0L, -1)) is Some(InvalidRange))
  assert_true(failure(() => archive.read_range(3L, 2)) is Some(InvalidRange))
  assert_true(failure(() => archive.read_range(5L, 0)) is Some(InvalidRange))
  assert_eq(archive.read_range(2L, 0), b"")
  assert_eq(archive.read_range(4L, 0), b"")
  archive.read_range_to(4L, 0L, _ => {
    raise SinkError("zero-length range called the sink")
  })
}

///|
fn next_range_random(state : Ref[UInt32]) -> UInt32 {
  let mut value = state.val
  value = value ^ (value << 13)
  value = value ^ (value >> 17)
  value = value ^ (value << 5)
  state.val = value
  value
}

///|
fn random_below(state : Ref[UInt32], bound : Int32) -> Int32 {
  (next_range_random(state) % bound.reinterpret_as_uint()).reinterpret_as_int()
}

///|
fn assert_range_matches(
  archive : Archive,
  raw : Bytes,
  offset : Int32,
  length : Int32,
) -> Unit raise {
  let expected = raw[offset:offset + length].to_owned()
  let extracted = archive.read_range(offset.to_int64(), length)
  assert_eq(extracted, expected)
  let streamed = @buffer.Buffer()
  let received = Ref(0L)
  archive.read_range_to(offset.to_int64(), length.to_int64(), slice => {
    received.val += slice.length().to_int64()
    streamed.write_bytesview(slice)
  })
  assert_eq(received.val, length.to_int64())
  assert_eq(streamed.to_bytes(), extracted)
}

///|
fn check_randomized_ranges(checksums : Bool) -> Unit raise {
  let state = Ref(0x6d2b79f5U)
  for trial in 0..<300 {
    let frame_size = 1 + random_below(state, 3000)
    let size = if trial == 0 {
      0
    } else {
      random_below(state, 3 * frame_size + 1)
    }
    let raw = Bytes::makei(size, _ => random_below(state, 256).to_byte())
    let packed = compress(raw, frame_size~, checksums~)
    let archive = Archive::open(Source::from_bytes(packed))
    let start = random_below(state, size + 1)
    let length = random_below(state, size - start + 1)
    assert_range_matches(archive, raw, start, length)
    assert_range_matches(archive, raw, start, 0)
    if size > frame_size {
      assert_range_matches(archive, raw, frame_size - 1, 2)
    }
    if size > 0 {
      let last_frame_start = (size - 1) / frame_size * frame_size
      let tail = last_frame_start + random_below(state, size - last_frame_start)
      assert_range_matches(archive, raw, tail, size - tail)
    }
  }
}

///|
test "fixed-seed random ranges match plaintext and streamed bytes with checksums" {
  check_randomized_ranges(true)
}

///|
test "fixed-seed random ranges match plaintext and streamed bytes without checksums" {
  check_randomized_ranges(false)
}

///|
priv suberror WriteStopError {
  StopAtFirstRead
}

///|
test "write_archive enforces the 1,000,000 frame limit at the exact boundary" {
  let rejected_reads = Ref(0)
  let too_many = Source::new(1_000_001L, (_, _) => {
    rejected_reads.val += 1
    b"\x00"
  })
  assert_true(
    failure(() => write_archive(too_many, _ => (), frame_size=1))
    is Some(LimitExceeded(_)),
  )
  assert_eq(rejected_reads.val, 0)

  let exact_reads = Ref(0)
  let exact_limit = Source::new(1_000_000L, (_, _) => {
    exact_reads.val += 1
    raise StopAtFirstRead
  })
  assert_true(
    failure(() => write_archive(exact_limit, _ => (), frame_size=1))
    is Some(SourceError(_)),
  )
  assert_eq(exact_reads.val, 1)
}

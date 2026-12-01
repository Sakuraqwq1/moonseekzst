///|
test "formal API compresses real frames and decodes across them with and without checksums" {
  let pattern = b"level=INFO subsystem=archive request=moonseekzst\n"
  let raw = Bytes::makei(32768, i => pattern[i % pattern.length()])
  for checksums in [true, false] {
    let data = compress(raw, frame_size=8192, checksums~)
    assert_eq(data[:4].to_owned(), b"\x28\xb5\x2f\xfd")
    assert_true(data.length() < raw.length())
    let archive = Archive::open(Source::from_bytes(data))
    assert_eq(archive.frame_count(), 4)
    assert_eq(archive.has_checksums(), checksums)
    assert_eq(archive.read_range(8180L, 91), raw[8180:8271].to_owned())
    assert_eq(archive.read_range(32768L, 0), b"")
  }
}

///|
test "formal API handles an empty archive and invalid writer settings" {
  let empty = Archive::open(Source::from_bytes(compress(b"")))
  assert_eq(empty.frame_count(), 0)
  assert_true(empty.has_checksums())
  assert_eq(empty.read_range(0L, 0), b"")
  assert_true(
    failure(() => compress(b"", frame_size=0)) is Some(LimitExceeded(_)),
  )
}

///|
test "formal reader rejects extra frames in an entry and limits frame output" {
  let raw = b"one frame"
  let frame = @zstd.compress(raw[:])
  let another = @zstd.compress(b"another frame"[:])
  let joined = Bytes::from_array([..frame[:], ..another[:]])
  let archive = Archive::open(Source::from_bytes(pack_frames([(joined, raw)])))
  assert_true(
    failure(() => archive.read_range(0L, 1)) is Some(InvalidFrame(0, _)),
  )
  let valid = Archive::open(Source::from_bytes(compress(raw)))
  assert_true(
    failure(() => valid.read_range(0L, 1, max_frame_bytes=3))
    is Some(LimitExceeded(_)),
  )
  let smaller = Archive::open(
    Source::from_bytes(pack_frames([(frame, b"one")])),
  )
  assert_true(
    failure(() => smaller.read_range(0L, 1)) is Some(InvalidFrame(0, _)),
  )
}

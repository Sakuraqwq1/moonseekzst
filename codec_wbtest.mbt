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

///|
test "verify checks frames outside the extracted range and reports the failing entry" {
  let clean = compress(b"abcdefgh", frame_size=4)
  let valid = Archive::open(Source::from_bytes(clean))
  valid.verify()
  guard valid.frame(1) is Some(second) else { fail("missing second frame") }
  let broken = Bytes::makei(clean.length(), i => {
    if i == second.compressed_offset.to_int() {
      0
    } else {
      clean[i]
    }
  })
  let archive = Archive::open(Source::from_bytes(broken))
  assert_eq(archive.read_range(0L, 4), b"abcd")
  assert_true(failure(() => archive.verify()) is Some(InvalidFrame(1, _)))
}

///|
test "verify accepts empty and skippable frames and checks optional index checksums" {
  let raw = b"data"
  let skipped = @zstd.skippable_frame(1, b"metadata"[:])
  let empty = @zstd.compress(b""[:])
  let payload = @zstd.compress(raw[:])
  let checked = pack_frames([(skipped, b""), (empty, b""), (payload, raw)])
  Archive::open(Source::from_bytes(checked)).verify()
  Archive::open(Source::from_bytes(compress(b""))).verify()
  let mismatch = pack_frames([(payload, b"date")])
  let archive = Archive::open(Source::from_bytes(mismatch))
  assert_true(failure(() => archive.verify()) is Some(ChecksumMismatch(0)))
}

///|
test "streaming extraction emits frame slices and propagates sink failure" {
  let raw = b"abcdefghijklmnop"
  let archive = Archive::open(Source::from_bytes(compress(raw, frame_size=4)))
  let slices : Array[Bytes] = []
  archive.read_range_to(3L, 10L, chunk => slices.push(chunk.to_owned()))
  assert_eq(slices, [b"d", b"efgh", b"ijkl", b"m"])
  archive.read_range_to(16L, 0L, chunk => slices.push(chunk.to_owned()))
  assert_eq(slices.length(), 4)
  assert_true(
    failure(() => archive.read_range_to(3L, 0x7fff_ffff_ffff_ffffL, _ => ()))
    is Some(InvalidRange),
  )
  let attempts = Ref(0)
  let error = failure(() => {
    archive.read_range_to(3L, 10L, _ => {
      attempts.val += 1
      raise SinkError("interrupt")
    })
  })
  assert_true(error is Some(SinkError("interrupt")))
  assert_eq(attempts.val, 1)
}

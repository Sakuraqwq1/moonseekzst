///|
fn[T] failure(run : () -> T raise ArchiveError) -> ArchiveError? {
  try {
    let _ = run()
    None
  } catch {
    error => Some(error)
  }
}

///|
fn stub_frame(marker : Byte) -> Bytes {
  Bytes::makei(9, _ => marker)
}

///|
fn stub_decoder(bytes : BytesView, size : Int32) -> Bytes raise {
  guard bytes.length() > 0 else { raise InvalidFrame(0, "empty fixture") }
  Bytes::makei(size, _ => bytes[0])
}

///|
test "empty archive and zero-length request avoid data reads" {
  let data = pack_frames([])
  assert_eq(data.length(), 17)
  let archive = Archive::open(Source::from_bytes(data))
  assert_eq(archive.frame_count(), 0)
  assert_eq(archive.plain_size(), 0L)
  assert_eq(archive.extract(0L, 0, (_, _) => panic()), b"")
}

///|
test "single frame and exclusive EOF" {
  let data = pack_frames([(stub_frame(b'a'), b"aaaa")])
  let archive = Archive::open(Source::from_bytes(data))
  assert_eq(archive.extract(3L, 1, stub_decoder), b"a")
  assert_eq(archive.extract(4L, 0, (_, _) => panic()), b"")
}

///|
test "cross-frame extraction visits only footer, table, and the two hit frames" {
  let data = pack_frames(
    [
      (stub_frame(b'a'), b"aaaa"),
      (stub_frame(b'b'), b"bbbb"),
      (stub_frame(b'c'), b"cccc"),
    ],
    checksums=false,
  )
  let reads = []
  let source = Source::new(data.length().to_int64(), (offset, length) => {
    reads.push((offset, length))
    data[offset.to_int():offset.to_int() + length].to_owned()
  })
  let archive = Archive::open(source)
  assert_eq(reads, [(59L, 9), (27L, 32)])
  assert_eq(archive.extract(3L, 3, stub_decoder), b"abb")
  assert_eq(reads, [(59L, 9), (27L, 32), (0L, 9), (9L, 9)])
}

///|
test "zero-output entries do not shift range boundaries" {
  let data = pack_frames([
    (stub_frame(b'a'), b"aa"),
    (stub_frame(b'x'), b""),
    (stub_frame(b'b'), b"bb"),
  ])
  let archive = Archive::open(Source::from_bytes(data))
  let calls = []
  assert_eq(
    archive.extract(1L, 2, (frame, limit) => {
      calls.push(frame[0])
      stub_decoder(frame, limit)
    }),
    b"ab",
  )
  assert_eq(calls, [b'a', b'b'])
}

///|
test "compressed and uncompressed offsets both exceed 4 GiB" {
  let preceding : Entry = {
    compressed_size: 0x90000000U,
    plain_size: 0xb0000000U,
    checksum: None,
  }
  let last_entry : Entry = {
    compressed_size: 9U,
    plain_size: 4U,
    checksum: None,
  }
  let table = encode_table([preceding, preceding, last_entry], checksums=false)
  let frame_offset = 0x120000000L
  let data_end = frame_offset + 9L
  let size = data_end + table.length().to_int64()
  let reads = []
  let source = Source::new(size, (offset, count) => {
    reads.push((offset, count))
    if offset >= data_end {
      let start = (offset - data_end).to_int()
      table[start:start + count].to_owned()
    } else {
      assert_eq((offset, count), (frame_offset, 9))
      stub_frame(b'z')
    }
  })
  let archive = Archive::open(source)
  assert_eq(archive.plain_size(), 0x160000004L)
  assert_eq(archive.extract(0x160000001L, 2, stub_decoder), b"zz")
  assert_eq(reads, [(size - 9L, 9), (data_end, 32), (frame_offset, 9)])
}

///|
test "truncation and reserved descriptor are rejected" {
  let data = pack_frames([])
  assert_true(
    failure(() => Archive::open(Source::from_bytes(data[:16].to_owned())))
    is Some(InvalidIndex(_)),
  )
  let reserved = Bytes::makei(17, i => if i == 12 { b'\x84' } else { data[i] })
  assert_true(
    failure(() => Archive::open(Source::from_bytes(reserved)))
    is Some(InvalidIndex(_)),
  )
  let unused = Bytes::makei(17, i => if i == 12 { b'\x83' } else { data[i] })
  assert_eq(Archive::open(Source::from_bytes(unused)).frame_count(), 0)
}

///|
test "decoded length and checksum errors are distinct" {
  let data = pack_frames([(stub_frame(b'a'), b"aaaa")])
  let archive = Archive::open(Source::from_bytes(data))
  assert_true(
    failure(() => archive.extract(0L, 1, (_, _) => b"a"))
    is Some(InvalidFrame(0, _)),
  )
  assert_true(
    failure(() => archive.extract(0L, 1, (_, _) => b"bbbb"))
    is Some(ChecksumMismatch(0)),
  )
}

///|
test "invalid frame size and oversize selected frame are rejected" {
  let good = pack_frames([(stub_frame(b'a'), b"aaaa")], checksums=false)
  let corrupt = Bytes::makei(good.length(), i => {
    if i == 17 {
      b'\xff'
    } else {
      good[i]
    }
  })
  assert_true(
    failure(() => Archive::open(Source::from_bytes(corrupt)))
    is Some(InvalidFrame(0, _)),
  )
  let archive = Archive::open(Source::from_bytes(good))
  assert_true(
    failure(() => archive.extract(0L, 1, stub_decoder, max_frame_bytes=8))
    is Some(LimitExceeded(_)),
  )
}

///|
test "invalid ranges are rejected before any frame read" {
  let data = pack_frames([(stub_frame(b'a'), b"aaaa")])
  let archive = Archive::open(Source::from_bytes(data))
  assert_true(
    failure(() => archive.extract(-1L, 1, (_, _) => panic()))
    is Some(InvalidRange),
  )
  assert_true(
    failure(() => archive.extract(0L, -1, (_, _) => panic()))
    is Some(InvalidRange),
  )
  assert_true(
    failure(() => archive.extract(3L, 2, (_, _) => panic()))
    is Some(InvalidRange),
  )
  assert_true(
    failure(() => archive.extract(0x7fffffffffffffffL, 0, (_, _) => panic()))
    is Some(InvalidRange),
  )
}

///|
test "XXH64 seed-zero check values" {
  assert_eq(checksum32(b""[:]), 0x51d8e999U)
  assert_eq(checksum32(b"a"[:]), 0xa98c6e5bU)
  assert_eq(checksum32(b"hello"[:]), 0x889f6da3U)
}

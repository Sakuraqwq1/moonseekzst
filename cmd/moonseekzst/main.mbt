///|
priv suberror CliError {
  CliError(String)
}

///|
let usage =
  #|Usage:
  #|  moonseekzst pack INPUT OUTPUT [FRAME_SIZE] [--no-checksum]
  #|  moonseekzst info ARCHIVE [--trace-reads | --json]
  #|  moonseekzst verify ARCHIVE [--trace-reads]
  #|  moonseekzst extract ARCHIVE OFFSET LENGTH OUTPUT [--trace-reads]
  #|Offsets are zero-based bytes in the uncompressed input.

///|
fn pack(
  input : String,
  output : String,
  options : ArrayView[String],
) -> Unit raise {
  let (frame_size, checksums) = match options {
    [] => (1048576, true)
    ["--no-checksum"] => (1048576, false)
    [size] => (@string.parse_int(size[:]), true)
    [size, "--no-checksum"] => (@string.parse_int(size[:]), false)
    _ => raise CliError(usage)
  }
  with_input(input, false, source => {
    with_output(output, write => {
      @seek.write_archive(source, write, frame_size~, checksums~)
    })
  })
}

///|
fn open(source : @seek.Source) -> @seek.Archive raise CliError {
  @seek.Archive::open(source) catch {
    error => raise CliError("open: \{error.describe()}")
  }
}

///|
fn info(input : String, trace : Bool) -> Unit raise {
  with_input(input, trace, source => {
    let archive = open(source)
    println(
      "frames \{archive.frame_count()} plain_bytes \{archive.plain_size()} checksums \{archive.has_checksums()}",
    )
    for index in 0..<archive.frame_count() {
      guard archive.frame(index) is Some(frame) else { break }
      let checksum = match frame.entry.checksum {
        Some(value) => value.to_string()
        None => "-"
      }
      println(
        "frame \{index} \{frame.compressed_offset} \{frame.entry.compressed_size} \{frame.plain_offset} \{frame.entry.plain_size} \{checksum}",
      )
    }
  })
}

///|
#derive(@json.ToJson)
priv struct JsonFrame {
  index : Int32
  compressed_offset : String
  compressed_size : UInt32
  plain_offset : String
  plain_size : UInt32
  checksum : UInt32?
}

///|
#derive(@json.ToJson)
priv struct JsonArchive {
  frame_count : Int32
  plain_size : String
  checksums : Bool
  frames : Array[JsonFrame]
}

///|
fn info_json(input : String) -> Unit raise {
  with_input(input, false, source => {
    let archive = open(source)
    let frames = []
    for index in 0..<archive.frame_count() {
      if archive.frame(index) is Some(frame) {
        frames.push({
          index,
          compressed_offset: frame.compressed_offset.to_string(),
          compressed_size: frame.entry.compressed_size,
          plain_offset: frame.plain_offset.to_string(),
          plain_size: frame.entry.plain_size,
          checksum: frame.entry.checksum,
        })
      }
    }
    let report : JsonArchive = {
      frame_count: archive.frame_count(),
      plain_size: archive.plain_size().to_string(),
      checksums: archive.has_checksums(),
      frames,
    }
    println(@json.to_json(report).stringify())
  })
}

///|
fn verify(input : String, trace : Bool) -> Unit raise {
  with_input(input, trace, source => {
    let archive = open(source)
    archive.verify() catch {
      error => raise CliError("verify: \{error.describe()}")
    }
    println(
      "verified frames \{archive.frame_count()} plain_bytes \{archive.plain_size()} checksums \{archive.has_checksums()}",
    )
  })
}

///|
fn extract(
  input : String,
  start : String,
  size : String,
  output : String,
  trace : Bool,
) -> Unit raise {
  let offset = @string.parse_int64(start[:])
  let length = @string.parse_int64(size[:])
  with_input(input, trace, source => {
    let archive = open(source)
    with_output(output, label="read: ", write => {
      archive.read_range_to(offset, length, chunk => write(chunk.to_owned()))
    })
  })
}

///|
fn run(args : Array[String]) -> Unit raise {
  match args {
    [_, "pack", input, output, .. options] => pack(input, output, options)
    [_, "info", input] => info(input, false)
    [_, "info", input, "--trace-reads"] => info(input, true)
    [_, "info", input, "--json"] => info_json(input)
    [_, "verify", input] => verify(input, false)
    [_, "verify", input, "--trace-reads"] => verify(input, true)
    [_, "extract", input, offset, count, output] =>
      extract(input, offset, count, output, false)
    [_, "extract", input, offset, count, output, "--trace-reads"] =>
      extract(input, offset, count, output, true)
    [_, "--help"] => println(usage)
    _ => raise CliError(usage)
  }
}

///|
fn main {
  run(@env.args()) catch {
    CliError(message) => cli_error(c_string(message))
    error => cli_error(c_string(error.to_string()))
  }
}

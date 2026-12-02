///|
priv suberror CliError {
  CliError(String)
}

///|
let usage =
  #|Usage:
  #|  moonseekzst pack INPUT OUTPUT [FRAME_SIZE] [--no-checksum]
  #|  moonseekzst info ARCHIVE [--trace-reads]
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
  let length = @string.parse_int(size[:])
  let data = with_input(input, trace, source => {
    let archive = open(source)
    archive.read_range(offset, length) catch {
      error => raise CliError("read: \{error.describe()}")
    }
  })
  with_output(output, write => write(data))
}

///|
fn run(args : Array[String]) -> Unit raise {
  match args {
    [_, "pack", input, output, .. options] => pack(input, output, options)
    [_, "info", input] => info(input, false)
    [_, "info", input, "--trace-reads"] => info(input, true)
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

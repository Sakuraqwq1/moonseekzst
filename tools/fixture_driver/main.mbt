///|
fn emit_result(
  action : String,
  run : () -> Bytes raise @seek.ArchiveError,
) -> Unit {
  try {
    let result = run()
    println("OK \{action} \{@base64.encode(result[:])}")
  } catch {
    error => println("ERROR \{action} \{error.describe()}")
  }
}

///|
fn verify_archive(data : Bytes, range : (Int64, Int32)?) -> Unit {
  let archive = @seek.Archive::open(@seek.Source::from_bytes(data)) catch {
    error => {
      println("ERROR open \{error.describe()}")
      return
    }
  }
  match range {
    None => println("OK open")
    Some((start, count)) =>
      emit_result("read", () => archive.read_range(start, count))
  }
}

///|
fn run(args : Array[String]) -> Unit raise {
  match args {
    [_, "pack", data, frame_size] => {
      let data = @base64.decode(data[:])
      let frame_size = @string.parse_int(frame_size[:])
      emit_result("pack", () => @seek.compress(data, frame_size~))
    }
    [_, "open", data] => verify_archive(@base64.decode(data[:]), None)
    [_, "read", data, start, count] =>
      verify_archive(
        @base64.decode(data[:]),
        Some((@string.parse_int64(start[:]), @string.parse_int(count[:]))),
      )
    _ => abort("invalid fixture driver arguments")
  }
}

///|
fn main {
  run(@env.args()) catch {
    error => abort(error.to_string())
  }
}

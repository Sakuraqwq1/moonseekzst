///|
#external
priv type FileHandle

///|
#borrow(path)
extern "C" fn file_open(path : Bytes, output : Bool) -> FileHandle = "moonseek_file_open"

///|
extern "C" fn file_valid(file : FileHandle) -> Bool = "moonseek_file_valid"

///|
extern "C" fn file_length(file : FileHandle) -> Int64 = "moonseek_file_length"

///|
extern "C" fn file_read(
  file : FileHandle,
  offset : Int64,
  size : Int32,
) -> Bytes = "moonseek_file_read"

///|
#borrow(data)
extern "C" fn file_write(file : FileHandle, data : Bytes, size : Int32) -> Bool = "moonseek_file_write"

///|
extern "C" fn file_close(file : FileHandle) -> Bool = "moonseek_file_close"

///|
#borrow(path)
extern "C" fn file_remove(path : Bytes) = "moonseek_file_remove"

///|
#borrow(message)
extern "C" fn cli_error(message : Bytes) = "moonseek_cli_error"

///|
fn c_string(value : String) -> Bytes {
  let encoded = @utf8.encode(value[:])
  Bytes::from_array([..encoded[:], b'\x00'])
}

///|
fn[T] with_input(
  path : String,
  trace : Bool,
  run : (@seek.Source) -> T raise,
) -> T raise {
  let file = file_open(c_string(path), false)
  guard file_valid(file) else { raise CliError("cannot open input: \{path}") }
  defer {
    let _ = file_close(file)
  }
  let length = file_length(file)
  guard length >= 0L else { raise CliError("cannot seek input: \{path}") }
  run(
    @seek.Source::new(length, (offset, size) => {
      let data = file_read(file, offset, size)
      if trace {
        println("read \{offset} \{data.length()}")
      }
      data
    }),
  )
}

///|
fn with_output(
  path : String,
  run : ((Bytes) -> Unit raise @seek.ArchiveError) -> Unit raise @seek.ArchiveError,
  label~ : String = "",
) -> Unit raise CliError {
  let name = c_string(path)
  let file = file_open(name, true)
  guard file_valid(file) else {
    raise CliError("cannot create output (it may already exist): \{path}")
  }
  run(data => {
    guard file_write(file, data, data.length()) else {
      raise @seek.ArchiveError::sink_error("cannot write output: \{path}")
    }
  }) catch {
    error => {
      let _ = file_close(file)
      file_remove(name)
      raise CliError(label + error.describe())
    }
  }
  guard file_close(file) else {
    file_remove(name)
    raise CliError("cannot close output: \{path}")
  }
}

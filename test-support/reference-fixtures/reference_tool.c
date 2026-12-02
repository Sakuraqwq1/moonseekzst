#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "zstd_seekable.h"

static void check_zstd(size_t result) {
    if (ZSTD_isError(result)) {
        fprintf(stderr, "Zstd: %s\n", ZSTD_getErrorName(result));
        exit(EXIT_FAILURE);
    }
}

static void fail(const char *message) {
    fprintf(stderr, "%s\n", message);
    exit(EXIT_FAILURE);
}

static FILE *open_file(const char *path, const char *mode) {
    FILE *stream = fopen(path, mode);
    if (!stream) {
        perror(path);
        exit(EXIT_FAILURE);
    }
    return stream;
}

static void write_all(FILE *stream, const void *data, size_t length) {
    if (fwrite(data, 1, length, stream) != length) fail("write failed");
}

static void close_file(FILE *stream) {
    if (fclose(stream) != 0) fail("close failed");
}

static unsigned long long parse_unsigned(const char *value) {
    char *end = NULL;
    errno = 0;
    if (value[0] < '0' || value[0] > '9') fail("expected an unsigned decimal integer");
    unsigned long long result = strtoull(value, &end, 10);
    if (errno || *end) fail("invalid unsigned decimal integer");
    return result;
}

static void pack(const char *source_path, const char *archive_path,
                 unsigned max_frame_size, int checksum) {
    FILE *source = open_file(source_path, "rb");
    FILE *archive = open_file(archive_path, "wb");
    ZSTD_seekable_CStream *stream = ZSTD_seekable_createCStream();
    if (!stream) fail("unable to create seekable writer");

    unsigned char input_data[2048];
    unsigned char output_data[2048];
    check_zstd(ZSTD_seekable_initCStream(stream, 3, checksum, max_frame_size));
    size_t length;
    while ((length = fread(input_data, 1, sizeof(input_data), source)) > 0) {
        ZSTD_inBuffer input = {input_data, length, 0};
        while (input.pos < input.size) {
            ZSTD_outBuffer output = {output_data, sizeof(output_data), 0};
            check_zstd(ZSTD_seekable_compressStream(stream, &output, &input));
            write_all(archive, output_data, output.pos);
        }
    }
    if (ferror(source)) fail("read failed");
    size_t remaining;
    do {
        ZSTD_outBuffer output = {output_data, sizeof(output_data), 0};
        remaining = ZSTD_seekable_endStream(stream, &output);
        check_zstd(remaining);
        write_all(archive, output_data, output.pos);
    } while (remaining > 0);

    check_zstd(ZSTD_seekable_freeCStream(stream));
    close_file(archive);
    close_file(source);
}

static ZSTD_seekable *open_seekable(FILE *archive) {
    ZSTD_seekable *stream = ZSTD_seekable_create();
    if (!stream) fail("unable to create seekable reader");
    check_zstd(ZSTD_seekable_initFile(stream, archive));
    return stream;
}

static void inspect(const char *archive_path) {
    FILE *archive = open_file(archive_path, "rb");
    ZSTD_seekable *stream = open_seekable(archive);
    unsigned frame_count = ZSTD_seekable_getNumFrames(stream);
    for (unsigned frame = 0; frame < frame_count; ++frame) {
        size_t compressed = ZSTD_seekable_getFrameCompressedSize(stream, frame);
        size_t decompressed = ZSTD_seekable_getFrameDecompressedSize(stream, frame);
        check_zstd(compressed);
        check_zstd(decompressed);
        printf("%zu %zu\n", compressed, decompressed);
    }
    check_zstd(ZSTD_seekable_free(stream));
    close_file(archive);
}

static void read_range(const char *archive_path, const char *output_path,
                       unsigned long long offset, size_t length) {
    FILE *archive = open_file(archive_path, "rb");
    ZSTD_seekable *stream = open_seekable(archive);
    unsigned char *output = malloc(length > 0 ? length : 1);
    if (!output) fail("unable to allocate output");
    size_t actual = ZSTD_seekable_decompress(stream, output, length, offset);
    check_zstd(actual);
    if (actual != length) fail("unexpected range length");
    FILE *destination = open_file(output_path, "wb");
    write_all(destination, output, actual);
    close_file(destination);
    free(output);
    check_zstd(ZSTD_seekable_free(stream));
    close_file(archive);
}

int main(int argc, char **argv) {
    if (argc == 6 && strcmp(argv[1], "pack") == 0) {
        unsigned long long frame_size = parse_unsigned(argv[4]);
        unsigned long long checksum = parse_unsigned(argv[5]);
        if (frame_size == 0 || frame_size > ZSTD_SEEKABLE_MAX_FRAME_DECOMPRESSED_SIZE || checksum > 1)
            fail("invalid frame size or checksum flag");
        pack(argv[2], argv[3], (unsigned)frame_size, (int)checksum);
    } else if (argc == 3 && strcmp(argv[1], "inspect") == 0) {
        inspect(argv[2]);
    } else if (argc == 6 && strcmp(argv[1], "range") == 0) {
        unsigned long long length = parse_unsigned(argv[5]);
        if (length > (size_t)-1) fail("range length does not fit size_t");
        read_range(argv[2], argv[3], parse_unsigned(argv[4]), (size_t)length);
    } else {
        fail("usage: reference-tool pack SOURCE ARCHIVE FRAME_SIZE CHECKSUM | inspect ARCHIVE | range ARCHIVE OUTPUT OFFSET LENGTH");
    }
    return EXIT_SUCCESS;
}

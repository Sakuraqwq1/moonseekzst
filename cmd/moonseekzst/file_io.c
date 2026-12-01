#ifndef _WIN32
#define _FILE_OFFSET_BITS 64
#define _POSIX_C_SOURCE 200809L
#endif

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "moonbit.h"

#ifdef _WIN32
#include <windows.h>
#define seek64 _fseeki64
#define tell64 _ftelli64

static wchar_t *wide_path(const uint8_t *path) {
    int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                   (const char *)path, -1, NULL, 0);
    if (size == 0) return NULL;
    wchar_t *wide = malloc((size_t)size * sizeof(*wide));
    if (wide && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                    (const char *)path, -1, wide, size) == 0) {
        free(wide);
        return NULL;
    }
    return wide;
}
#else
#define seek64 fseeko
#define tell64 ftello
#endif

void *moonseek_file_open(const uint8_t *path, int32_t output) {
#ifdef _WIN32
    wchar_t *wide = wide_path(path);
    if (!wide) return NULL;
    FILE *file = _wfopen(wide, output ? L"wbx" : L"rb");
    free(wide);
#else
    FILE *file = fopen((const char *)path, output ? "wbx" : "rb");
#endif
    // Keep each call to fread confined to its requested file interval.
    if (file && !output && setvbuf(file, NULL, _IONBF, 0) != 0) {
        fclose(file);
        return NULL;
    }
    return file;
}

int32_t moonseek_file_valid(void *file) {
    return file != NULL;
}

int64_t moonseek_file_length(void *file) {
    return seek64(file, 0, SEEK_END) == 0 ? tell64(file) : -1;
}

moonbit_bytes_t moonseek_file_read(void *file, int64_t offset, int32_t size) {
    if (size <= 0 || seek64(file, offset, SEEK_SET) != 0) {
        return moonbit_make_bytes(0, 0);
    }
    moonbit_bytes_t data = moonbit_make_bytes_raw(size);
    if (fread(data, 1, (size_t)size, file) != (size_t)size) {
        moonbit_decref(data);
        return moonbit_make_bytes(0, 0);
    }
    return data;
}

int32_t moonseek_file_write(void *file, const uint8_t *data, int32_t size) {
    return fwrite(data, 1, (size_t)size, file) == (size_t)size;
}

int32_t moonseek_file_close(void *file) {
    return fclose(file) == 0;
}

void moonseek_file_remove(const uint8_t *path) {
#ifdef _WIN32
    wchar_t *wide = wide_path(path);
    if (wide) {
        _wremove(wide);
        free(wide);
    }
#else
    remove((const char *)path);
#endif
}

void moonseek_cli_error(const uint8_t *message) {
    fprintf(stderr, "%s\n", (const char *)message);
    exit(EXIT_FAILURE);
}

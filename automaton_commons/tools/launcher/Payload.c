#include "Launcher.h"

#include <bcrypt.h>
#include <compressapi.h>
#include <string.h>

#define PAYLOAD_RESOURCE 1
#define PAYLOAD_MAGIC "AWPACK1"

typedef BOOL(WINAPI* CreateDecompressorFn)(DWORD, PCOMPRESS_ALLOCATION_ROUTINES, PDECOMPRESSOR_HANDLE);
typedef BOOL(WINAPI* DecompressFn)(DECOMPRESSOR_HANDLE, LPCVOID, SIZE_T, PVOID, SIZE_T, PSIZE_T);
typedef BOOL(WINAPI* CloseDecompressorFn)(DECOMPRESSOR_HANDLE);
typedef NTSTATUS(WINAPI* HashFn)(BCRYPT_ALG_HANDLE, PUCHAR, ULONG, PUCHAR, ULONG, PUCHAR, ULONG);

static CreateDecompressorFn createDecompressor;
static DecompressFn decompress;
static CloseDecompressorFn closeDecompressor;
static HashFn hashBytes;

// By full system path: the exe's own folder, where anyone may drop a DLL, is never searched
static BOOL LoadSystemFunctions(void) {
    HMODULE cabinet = LoadLibraryExW(L"cabinet.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    HMODULE bcrypt = LoadLibraryExW(L"bcrypt.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if ((cabinet == NULL) || (bcrypt == NULL)) {
        return FALSE;
    }
    createDecompressor = (CreateDecompressorFn)GetProcAddress(cabinet, "CreateDecompressor");
    decompress = (DecompressFn)GetProcAddress(cabinet, "Decompress");
    closeDecompressor = (CloseDecompressorFn)GetProcAddress(cabinet, "CloseDecompressor");
    hashBytes = (HashFn)GetProcAddress(bcrypt, "BCryptHash");
    return (createDecompressor != NULL) && (decompress != NULL) && (closeDecompressor != NULL) && (hashBytes != NULL);
}

// The payload is a resource, so it comes from the image Windows already mapped: swapping the exe on disk changes nothing
BOOL OpenPayload(Payload* payload) {
    HRSRC resource = FindResourceW(NULL, MAKEINTRESOURCEW(PAYLOAD_RESOURCE), (LPCWSTR)RT_RCDATA);
    if (resource == NULL) {
        return FALSE;
    }
    payload->base = LockResource(LoadResource(NULL, resource));
    if ((payload->base == NULL) || (memcmp(payload->base, PAYLOAD_MAGIC, sizeof(PAYLOAD_MAGIC)) != 0)) {
        return FALSE;
    }
    payload->header = (const PayloadHeader*)payload->base;
    payload->files = (const PayloadFile*)(payload->base + sizeof(PayloadHeader));
    return LoadSystemFunctions();
}

const wchar_t* PayloadFileName(const Payload* payload, const PayloadFile* file) {
    return (const wchar_t*)(payload->base + file->nameOffset);
}

static BOOL HashMatches(const uint8_t* data, const PayloadFile* file) {
    uint8_t hash[HASH_BYTES];
    NTSTATUS status = hashBytes(BCRYPT_SHA256_ALG_HANDLE, NULL, 0, (PUCHAR)data, file->size, hash, sizeof(hash));
    return (status == 0) && (memcmp(hash, file->hash, HASH_BYTES) == 0);
}

static BOOL Unpack(const uint8_t* packed, const PayloadFile* file, uint8_t* data) {
    if (file->packedSize == file->size) {
        memcpy(data, packed, file->size);
        return TRUE;
    }
    DECOMPRESSOR_HANDLE handle;
    if (!createDecompressor(COMPRESS_ALGORITHM_LZMS, NULL, &handle)) {
        return FALSE;
    }
    SIZE_T written = 0;
    BOOL unpacked = decompress(handle, packed, file->packedSize, data, file->size, &written);
    closeDecompressor(handle);
    return unpacked && (written == file->size);
}

uint8_t* UnpackFile(const Payload* payload, const PayloadFile* file) {
    uint8_t* data = HeapAlloc(GetProcessHeap(), 0, (SIZE_T)file->size + 1);
    if (data == NULL) {
        return NULL;
    }
    if ((!Unpack(payload->base + file->offset, file, data)) || (!HashMatches(data, file))) {
        HeapFree(GetProcessHeap(), 0, data);
        SetLastError(ERROR_FILE_CORRUPT);
        return NULL;
    }
    return data;
}

static BOOL ReadMatches(HANDLE handle, const PayloadFile* file) {
    LARGE_INTEGER size;
    if ((!GetFileSizeEx(handle, &size)) || (size.QuadPart != file->size)) {
        return FALSE;
    }
    uint8_t* data = HeapAlloc(GetProcessHeap(), 0, (SIZE_T)file->size + 1);
    if (data == NULL) {
        return FALSE;
    }
    DWORD read = 0;
    BOOL matches = ReadFile(handle, data, file->size, &read, NULL) && (read == file->size) && HashMatches(data, file);
    HeapFree(GetProcessHeap(), 0, data);
    return matches;
}

BOOL FileMatches(const wchar_t* path, const PayloadFile* file) {
    HANDLE handle = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE, NULL, OPEN_EXISTING,
                                FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (handle == INVALID_HANDLE_VALUE) {
        return FALSE;
    }
    BY_HANDLE_FILE_INFORMATION info;
    BOOL plainFile = GetFileInformationByHandle(handle, &info)
        && ((info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)) == 0);
    BOOL matches = plainFile && ReadMatches(handle, file);
    CloseHandle(handle);
    return matches;
}

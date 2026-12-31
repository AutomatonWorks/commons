// <root>\files\<sha256> holds each distinct file once; <root>\apps\<game>\<id>\ is a game's PyInstaller folder made of
// hard links to them. The number of links tells which files are still needed, so no game keeps a list of the others.
#include "Launcher.h"

#include <stdio.h>
#include <wchar.h>

#define COMPLETE_MARKER L".complete"
#define MAX_WORKERS 8
#define LOCK_POLL_MS 20

typedef struct {
    const Runtime* runtime;
    const Payload* payload;
    BOOL (*work)(const Runtime*, const Payload*, const PayloadFile*);
    volatile LONG next;
    volatile LONG error;
} FileJob;

static volatile LONG64 reusedBytes;
static volatile LONG64 extractedBytes;

BOOL JoinPath(wchar_t* joined, const wchar_t* folder, const wchar_t* name) {
    int length = _snwprintf(joined, PATH_CHARS, L"%ls\\%ls", folder, name);
    if ((length < 0) || (length >= PATH_CHARS)) {
        SetLastError(ERROR_FILENAME_EXCED_RANGE);
        return FALSE;
    }
    return TRUE;
}

HANDLE LockStore(const Runtime* runtime, DWORD timeoutMs) {
    wchar_t path[PATH_CHARS];
    if (!JoinPath(path, runtime->root, L".lock")) {
        return INVALID_HANDLE_VALUE;
    }
    ULONGLONG deadline = GetTickCount64() + timeoutMs;
    while (TRUE) {
        HANDLE lock = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, PrivateSecurity(runtime->trust), OPEN_ALWAYS,
                                  FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
        if ((lock != INVALID_HANDLE_VALUE) || (GetLastError() != ERROR_SHARING_VIOLATION)
            || (GetTickCount64() >= deadline)) {
            return lock;
        }
        Sleep(LOCK_POLL_MS);
    }
}

static BOOL StoredPath(const Runtime* runtime, const PayloadFile* file, wchar_t* path) {
    wchar_t name[7 + (HASH_BYTES * 2)] = L"files\\";
    for (int index = 0; index < HASH_BYTES; index++) {
        swprintf(name + 6 + (index * 2), 3, L"%02x", file->hash[index]);
    }
    return JoinPath(path, runtime->root, name);
}

BOOL IsComplete(const Runtime* runtime, const Payload* payload) {
    wchar_t path[PATH_CHARS];
    if ((!JoinPath(path, runtime->home, COMPLETE_MARKER)) || (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES)) {
        return FALSE;
    }
    for (uint32_t index = 0; index < payload->header->fileCount; index++) {
        const PayloadFile* file = &payload->files[index];
        WIN32_FILE_ATTRIBUTE_DATA data;
        if ((!JoinPath(path, runtime->home, PayloadFileName(payload, file)))
            || (!GetFileAttributesExW(path, GetFileExInfoStandard, &data))
            || ((data.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)) != 0)
            || (data.nFileSizeHigh != 0) || (data.nFileSizeLow != file->size)) {
            return FALSE;
        }
    }
    return TRUE;
}

static BOOL WriteNewFile(const wchar_t* path, const void* data, DWORD size, Trust trust) {
    HANDLE handle = CreateFileW(path, GENERIC_WRITE, 0, PrivateSecurity(trust), CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (handle == INVALID_HANDLE_VALUE) {
        return FALSE;
    }
    DWORD written = 0;
    // flushed, or a power cut could leave a marked folder with zeroed files in it
    BOOL saved = WriteFile(handle, data, size, &written, NULL) && (written == size) && FlushFileBuffers(handle);
    DWORD error = GetLastError();
    CloseHandle(handle);
    SetLastError(error);
    return saved;
}

static BOOL RemoveFile(const wchar_t* path) {
    return DeleteFileW(path) || (GetLastError() == ERROR_FILE_NOT_FOUND);
}

static BOOL UnpackTo(const wchar_t* path, const Runtime* runtime, const Payload* payload, const PayloadFile* file) {
    uint8_t* data = UnpackFile(payload, file);
    if (data == NULL) {
        return FALSE;
    }
    BOOL written = WriteNewFile(path, data, file->size, runtime->trust);
    HeapFree(GetProcessHeap(), 0, data);
    InterlockedExchangeAdd64(&extractedBytes, file->size);
    return written;
}

static BOOL StoreFile(const Runtime* runtime, const Payload* payload, const PayloadFile* file) {
    if (file->repeated) {
        return TRUE;
    }
    wchar_t path[PATH_CHARS];
    if (!StoredPath(runtime, file, path)) {
        return FALSE;
    }
    if (FileMatches(path, file)) {
        InterlockedExchangeAdd64(&reusedBytes, file->size);
        return TRUE;
    }
    return RemoveFile(path) && UnpackTo(path, runtime, payload, file);
}

static BOOL PlaceFile(const Runtime* runtime, const Payload* payload, const PayloadFile* file) {
    wchar_t stored[PATH_CHARS];
    wchar_t placed[PATH_CHARS];
    if ((!StoredPath(runtime, file, stored)) || (!JoinPath(placed, runtime->home, PayloadFileName(payload, file)))) {
        return FALSE;
    }
    if (CreateHardLinkW(placed, stored, NULL)) {
        return TRUE;
    }
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        if (FileMatches(placed, file)) {
            return TRUE;
        }
        if (!RemoveFile(placed)) {
            return FALSE;
        }
        if (CreateHardLinkW(placed, stored, NULL)) {
            return TRUE;
        }
    }
    // a disk without hard links, or a file with the 1023 NTFS allows
    return UnpackTo(placed, runtime, payload, file);
}

static BOOL CreateParents(const Runtime* runtime, const Payload* payload) {
    for (uint32_t index = 0; index < payload->header->fileCount; index++) {
        wchar_t path[PATH_CHARS];
        if (!JoinPath(path, runtime->home, PayloadFileName(payload, &payload->files[index]))) {
            return FALSE;
        }
        for (wchar_t* cut = wcschr(path + wcslen(runtime->home) + 1, L'\\'); cut != NULL; cut = wcschr(cut + 1, L'\\')) {
            *cut = L'\0';
            if ((!CreateDirectoryW(path, PrivateSecurity(runtime->trust))) && (GetLastError() != ERROR_ALREADY_EXISTS)) {
                return FALSE;
            }
            *cut = L'\\';
        }
    }
    return TRUE;
}

static DWORD WINAPI Worker(void* argument) {
    FileJob* job = argument;
    while (job->error == ERROR_SUCCESS) {
        uint32_t index = (uint32_t)InterlockedIncrement(&job->next) - 1;
        if (index >= job->payload->header->fileCount) {
            break;
        }
        if (!job->work(job->runtime, job->payload, &job->payload->files[index])) {
            DWORD error = GetLastError();
            InterlockedCompareExchange(&job->error, (LONG)((error != 0) ? error : ERROR_WRITE_FAULT), ERROR_SUCCESS);
        }
    }
    return 0;
}

static BOOL ForEachFile(const Runtime* runtime, const Payload* payload,
                        BOOL (*work)(const Runtime*, const Payload*, const PayloadFile*)) {
    FileJob job = {runtime, payload, work, 0, ERROR_SUCCESS};
    SYSTEM_INFO system;
    GetSystemInfo(&system);
    DWORD wanted = min(system.dwNumberOfProcessors, MAX_WORKERS);
    HANDLE threads[MAX_WORKERS];
    DWORD started = 0;
    while (started < (wanted - 1)) {
        threads[started] = CreateThread(NULL, 0, Worker, &job, 0, NULL);
        if (threads[started] == NULL) {
            break;
        }
        started++;
    }
    Worker(&job);
    if (started > 0) {
        WaitForMultipleObjects(started, threads, TRUE, INFINITE);
    }
    for (DWORD index = 0; index < started; index++) {
        CloseHandle(threads[index]);
    }
    SetLastError((DWORD)job.error);
    return job.error == ERROR_SUCCESS;
}

// The caller holds the store lock
BOOL Extract(const Runtime* runtime, const Payload* payload) {
    wchar_t marker[PATH_CHARS];
    wchar_t files[PATH_CHARS];
    if ((!JoinPath(marker, runtime->home, COMPLETE_MARKER)) || (!RemoveFile(marker))
        || (!JoinPath(files, runtime->root, L"files"))) {
        return FALSE;
    }
    HANDLE folder = HoldTrustedFolder(files, runtime->trust, TRUE);
    if (folder == INVALID_HANDLE_VALUE) {
        return FALSE;
    }
    reusedBytes = 0;
    extractedBytes = 0;
    BOOL extracted = ForEachFile(runtime, payload, StoreFile) && CreateParents(runtime, payload)
        && ForEachFile(runtime, payload, PlaceFile);
    DWORD error = GetLastError();
    CloseHandle(folder);
    if (!extracted) {
        SetLastError(error);
        return FALSE;
    }
    char summary[96];
    int length = snprintf(summary, sizeof(summary), "reused=%lld\nextracted=%lld\n", (long long)reusedBytes,
                          (long long)extractedBytes);
    return WriteNewFile(marker, summary, (DWORD)length, runtime->trust);
}

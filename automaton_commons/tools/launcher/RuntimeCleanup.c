#include "Launcher.h"

#include <wchar.h>

static BOOL IsDots(const wchar_t* name) {
    return (wcscmp(name, L".") == 0) || (wcscmp(name, L"..") == 0);
}

// Never follows a link: a junction is removed, what it points at is not touched
static void RemoveTree(const wchar_t* folder) {
    wchar_t path[PATH_CHARS];
    WIN32_FIND_DATAW entry;
    HANDLE search = JoinPath(path, folder, L"*") ? FindFirstFileW(path, &entry) : INVALID_HANDLE_VALUE;
    if (search != INVALID_HANDLE_VALUE) {
        do {
            if (IsDots(entry.cFileName) || (!JoinPath(path, folder, entry.cFileName))) {
                continue;
            }
            if ((entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) == 0) {
                DeleteFileW(path);
            } else if ((entry.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) != 0) {
                RemoveDirectoryW(path);
            } else {
                RemoveTree(path);
            }
        } while (FindNextFileW(search, &entry));
        FindClose(search);
    }
    RemoveDirectoryW(folder);
}

// A running game holds its folder without FILE_SHARE_DELETE, so this open fails while it is in use
static BOOL IsInUse(const wchar_t* folder) {
    HANDLE handle = CreateFileW(folder, DELETE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                                OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (handle == INVALID_HANDLE_VALUE) {
        return TRUE;
    }
    CloseHandle(handle);
    return FALSE;
}

static BOOL IsOldVersion(const Runtime* runtime, const WIN32_FIND_DATAW* entry) {
    return ((entry->dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0)
        && ((entry->dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) == 0) && (!IsDots(entry->cFileName))
        && (_wcsicmp(entry->cFileName, runtime->id) != 0);
}

// Calls remove for each old version until it returns FALSE; TRUE when there was at least one
static BOOL VisitOldVersions(const Runtime* runtime, void (*visit)(const wchar_t*)) {
    wchar_t path[PATH_CHARS];
    WIN32_FIND_DATAW entry;
    HANDLE search = JoinPath(path, runtime->app, L"*") ? FindFirstFileW(path, &entry) : INVALID_HANDLE_VALUE;
    if (search == INVALID_HANDLE_VALUE) {
        return FALSE;
    }
    BOOL found = FALSE;
    do {
        if (IsOldVersion(runtime, &entry) && JoinPath(path, runtime->app, entry.cFileName)) {
            found = TRUE;
            if (visit != NULL) {
                visit(path);
            }
        }
    } while (FindNextFileW(search, &entry));
    FindClose(search);
    return found;
}

static void RemoveVersion(const wchar_t* folder) {
    wchar_t marker[PATH_CHARS];
    if (IsInUse(folder) || (!JoinPath(marker, folder, L".complete"))) {
        return;
    }
    // the marker goes first: a removal cut short leaves a folder nobody takes for a complete one
    if ((!DeleteFileW(marker)) && (GetLastError() != ERROR_FILE_NOT_FOUND)) {
        return;
    }
    RemoveTree(folder);
}

static DWORD LinkCount(const wchar_t* path) {
    HANDLE handle = CreateFileW(path, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                                OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (handle == INVALID_HANDLE_VALUE) {
        return 0;
    }
    BY_HANDLE_FILE_INFORMATION info;
    DWORD links = GetFileInformationByHandle(handle, &info) ? info.nNumberOfLinks : 0;
    CloseHandle(handle);
    return links;
}

// A stored file with a single link is in no game's folder any more
static void RemoveUnlinkedFiles(const Runtime* runtime) {
    wchar_t files[PATH_CHARS];
    wchar_t path[PATH_CHARS];
    WIN32_FIND_DATAW entry;
    if ((!JoinPath(files, runtime->root, L"files")) || (!JoinPath(path, files, L"*"))) {
        return;
    }
    HANDLE search = FindFirstFileW(path, &entry);
    if (search == INVALID_HANDLE_VALUE) {
        return;
    }
    do {
        if (((entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) == 0) && JoinPath(path, files, entry.cFileName)
            && (LinkCount(path) == 1)) {
            DeleteFileW(path);
        }
    } while (FindNextFileW(search, &entry));
    FindClose(search);
}

void RemoveUnusedVersions(const Runtime* runtime) {
    if (!VisitOldVersions(runtime, NULL)) {
        return;
    }
    HANDLE lock = LockStore(runtime, 0);
    if (lock == INVALID_HANDLE_VALUE) {
        return;
    }
    VisitOldVersions(runtime, RemoveVersion);
    RemoveUnlinkedFiles(runtime);
    CloseHandle(lock);
}

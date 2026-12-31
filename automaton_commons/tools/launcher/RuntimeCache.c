#include "Launcher.h"

#include <knownfolders.h>
#include <shlobj.h>
#include <wchar.h>

#define LOCK_TIMEOUT_MS 120000

static BOOL OpenRoot(const wchar_t* parent, Trust trust, BOOL create, Runtime* runtime) {
    wchar_t brand[PATH_CHARS];
    if ((!JoinPath(brand, parent, L"AutomatonWorks")) || (!JoinPath(runtime->root, brand, L"runtime"))) {
        return FALSE;
    }
    if (trust == TRUST_ADMINS) {
        // both handles stay open until the process ends
        if (HoldTrustedFolder(brand, trust, create) == INVALID_HANDLE_VALUE) {
            return FALSE;
        }
    } else if (create && (!CreateDirectoryW(brand, NULL)) && (GetLastError() != ERROR_ALREADY_EXISTS)) {
        return FALSE;
    }
    return HoldTrustedFolder(runtime->root, trust, create) != INVALID_HANDLE_VALUE;
}

static BOOL FillPaths(const Payload* payload, Runtime* runtime) {
    wchar_t apps[PATH_CHARS];
    for (int index = 0; index < 8; index++) {
        swprintf(runtime->id + (index * 2), 3, L"%02x", payload->header->id[index]);
    }
    return JoinPath(apps, runtime->root, L"apps") && JoinPath(runtime->app, apps, payload->header->app)
        && JoinPath(runtime->home, runtime->app, runtime->id);
}

static BOOL CreateHome(const Runtime* runtime) {
    wchar_t apps[PATH_CHARS];
    if (!JoinPath(apps, runtime->root, L"apps")) {
        return FALSE;
    }
    HANDLE appsFolder = HoldTrustedFolder(apps, runtime->trust, TRUE);
    HANDLE appFolder = HoldTrustedFolder(runtime->app, runtime->trust, TRUE);
    BOOL created = (appsFolder != INVALID_HANDLE_VALUE) && (appFolder != INVALID_HANDLE_VALUE)
        && (HoldTrustedFolder(runtime->home, runtime->trust, TRUE) != INVALID_HANDLE_VALUE);
    DWORD error = GetLastError();
    if (appsFolder != INVALID_HANDLE_VALUE) {
        CloseHandle(appsFolder);
    }
    if (appFolder != INVALID_HANDLE_VALUE) {
        CloseHandle(appFolder);
    }
    SetLastError(error);
    return created;
}

static BOOL ExtractLocked(const Payload* payload, const Runtime* runtime) {
    HANDLE lock = LockStore(runtime, LOCK_TIMEOUT_MS);
    if (lock == INVALID_HANDLE_VALUE) {
        return FALSE;
    }
    // another copy may have extracted it while this one waited
    BOOL ready = CreateHome(runtime) && (IsComplete(runtime, payload) || Extract(runtime, payload));
    DWORD error = GetLastError();
    CloseHandle(lock);
    SetLastError(error);
    return ready;
}

BOOL UseCacheIn(const wchar_t* parent, Trust trust, BOOL create, const Payload* payload, Runtime* runtime) {
    runtime->trust = trust;
    if ((!OpenRoot(parent, trust, create, runtime)) || (!FillPaths(payload, runtime))) {
        return FALSE;
    }
    HANDLE home = HoldTrustedFolder(runtime->home, trust, FALSE);
    if ((home != INVALID_HANDLE_VALUE) && IsComplete(runtime, payload)) {
        return TRUE;
    }
    if (home != INVALID_HANDLE_VALUE) {
        CloseHandle(home);
    }
    return create && ExtractLocked(payload, runtime);
}

static BOOL KnownFolder(const KNOWNFOLDERID* id, wchar_t* path) {
    PWSTR found = NULL;
    BOOL known = SUCCEEDED(SHGetKnownFolderPath(id, 0, NULL, &found)) && (wcslen(found) < PATH_CHARS);
    if (known) {
        wcscpy(path, found);
    }
    CoTaskMemFree(found);
    return known;
}

static BOOL TempFolder(wchar_t* path) {
    DWORD length = GetTempPathW(PATH_CHARS, path);
    if ((length == 0) || (length >= PATH_CHARS)) {
        return FALSE;
    }
    path[length - 1] = L'\0';
    return TRUE;
}

// Elevated code only ever comes from Program Files: the temp folder is writable by programs that have no admin rights,
// and its path comes from variables they can change
BOOL PrepareRuntime(const Payload* payload, Runtime* runtime) {
    wchar_t parent[PATH_CHARS];
    BOOL elevated = IsElevated();
    if (KnownFolder(&FOLDERID_ProgramFiles, parent)
        && UseCacheIn(parent, TRUST_ADMINS, elevated, payload, runtime)) {
        return TRUE;
    }
    if (elevated) {
        return FALSE;
    }
    if (TempFolder(parent) && UseCacheIn(parent, TRUST_USER, TRUE, payload, runtime)) {
        return TRUE;
    }
    return KnownFolder(&FOLDERID_LocalAppData, parent) && UseCacheIn(parent, TRUST_USER, TRUE, payload, runtime);
}

static DWORD WINAPI Cleanup(void* argument) {
    RemoveUnusedVersions(argument);
    return 0;
}

void StartCleanup(const Runtime* runtime) {
    if ((runtime->trust == TRUST_ADMINS) && (!IsElevated())) {
        return;
    }
    HANDLE thread = CreateThread(NULL, 0, Cleanup, (void*)runtime, 0, NULL);
    if (thread != NULL) {
        SetThreadPriority(thread, THREAD_PRIORITY_LOWEST);
        CloseHandle(thread);
    }
}

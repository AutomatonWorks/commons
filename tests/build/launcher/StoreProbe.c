// The launcher's file store without Python, for test_LauncherStore.py:
//   StoreProbe use <parent>            prints the folder the payload was unpacked to
//   StoreProbe hold <parent>           the same, then keeps it in use until its input closes
//   StoreProbe clean <parent>          use, then removes the versions nobody uses
//   StoreProbe trust <folder> <admins|user>
#include "Launcher.h"

#include <stdio.h>
#include <wchar.h>

void ShowFailure(const wchar_t* message) {
    fwprintf(stderr, L"%ls\n", message);
}

static int CheckTrust(const wchar_t* folder, const wchar_t* who) {
    Trust trust = (wcscmp(who, L"admins") == 0) ? TRUST_ADMINS : TRUST_USER;
    wprintf(L"%ls\n", (HoldTrustedFolder(folder, trust, FALSE) != INVALID_HANDLE_VALUE) ? L"trusted" : L"refused");
    return 0;
}

int wmain(int count, wchar_t** arguments) {
    static Payload payload;
    static Runtime runtime;
    if (count < 3) {
        return 2;
    }
    if (count == 4) {
        return CheckTrust(arguments[2], arguments[3]);
    }
    if ((!OpenPayload(&payload)) || (!UseCacheIn(arguments[2], TRUST_USER, TRUE, &payload, &runtime))) {
        wprintf(L"error %lu\n", GetLastError());
        return 1;
    }
    if (wcscmp(arguments[1], L"clean") == 0) {
        RemoveUnusedVersions(&runtime);
    }
    wprintf(L"%ls\n", runtime.home);
    fflush(stdout);
    if (wcscmp(arguments[1], L"hold") == 0) {
        getchar();
    }
    return 0;
}

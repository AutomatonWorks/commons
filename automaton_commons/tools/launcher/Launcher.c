#include "Launcher.h"

#include <stdio.h>
#include <wchar.h>

void ShowFailure(const wchar_t* message) {
#ifdef WINDOWED
    MessageBoxW(NULL, message, L"AutomatonWorks", MB_OK | MB_ICONERROR);
#else
    fwprintf(stderr, L"%ls\n", message);
#endif
}

static int Launch(void) {
    static Payload payload;
    static Runtime runtime;
    // a reload passes on the folder the previous copy set
    SetDllDirectoryW(NULL);
    if (!OpenPayload(&payload)) {
        ShowFailure(L"This exe is damaged. Download it again.");
        return 1;
    }
    if (!PrepareRuntime(&payload, &runtime)) {
        wchar_t message[128];
        swprintf(message, 128, L"The app files could not be unpacked (Windows error %lu).", GetLastError());
        ShowFailure(message);
        return 1;
    }
    StartCleanup(&runtime);
    return RunPython(&payload, runtime.home);
}

#ifdef WINDOWED
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR commandLine, int show) {
    return Launch();
}
#else
int wmain(void) {
    return Launch();
}
#endif

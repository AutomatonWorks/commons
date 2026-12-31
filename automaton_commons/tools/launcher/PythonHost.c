// Runs Python inside this process, as PyInstaller's bootloader does, so sys.executable, the process path and the exit
// code are those of the exe the user started. LauncherBoot.py takes over once the interpreter is up.
#include "Launcher.h"

#include <shellapi.h>
#include <stdlib.h>
#include <wchar.h>

typedef struct PyObject PyObject;
typedef struct PyInitConfig PyInitConfig;

typedef struct {
    PyInitConfig* (*PyInitConfig_Create)(void);
    void (*PyInitConfig_Free)(PyInitConfig*);
    int (*PyInitConfig_GetError)(PyInitConfig*, const char**);
    int (*PyInitConfig_SetInt)(PyInitConfig*, const char*, int64_t);
    int (*PyInitConfig_SetStr)(PyInitConfig*, const char*, const char*);
    int (*PyInitConfig_SetStrList)(PyInitConfig*, const char*, size_t, char* const*);
    int (*Py_InitializeFromInitConfig)(PyInitConfig*);
    PyObject* (*PyMarshal_ReadObjectFromString)(const char*, intptr_t);
    PyObject* (*PyImport_AddModule)(const char*);
    PyObject* (*PyModule_GetDict)(PyObject*);
    int (*PyDict_SetItemString)(PyObject*, const char*, PyObject*);
    PyObject* (*PyUnicode_FromString)(const char*);
    PyObject* (*PyTuple_GetItem)(PyObject*, intptr_t);
    PyObject* (*PyEval_EvalCode)(PyObject*, PyObject*, PyObject*);
    void (*PyErr_Print)(void);
    int (*Py_FinalizeEx)(void);
} PythonApi;

static const char* const API_NAMES[] = {
    "PyInitConfig_Create", "PyInitConfig_Free", "PyInitConfig_GetError", "PyInitConfig_SetInt", "PyInitConfig_SetStr",
    "PyInitConfig_SetStrList", "Py_InitializeFromInitConfig", "PyMarshal_ReadObjectFromString", "PyImport_AddModule",
    "PyModule_GetDict", "PyDict_SetItemString", "PyUnicode_FromString", "PyTuple_GetItem", "PyEval_EvalCode",
    "PyErr_Print", "Py_FinalizeEx",
};

static BOOL LoadPython(const wchar_t* home, PythonApi* api) {
    wchar_t path[PATH_CHARS];
    if (!JoinPath(path, home, PYTHON_DLL)) {
        return FALSE;
    }
    HMODULE python = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (python == NULL) {
        return FALSE;
    }
    FARPROC* slots = (FARPROC*)api;
    for (size_t index = 0; index < (sizeof(API_NAMES) / sizeof(API_NAMES[0])); index++) {
        slots[index] = GetProcAddress(python, API_NAMES[index]);
        if (slots[index] == NULL) {
            return FALSE;
        }
    }
    return TRUE;
}

static char* Utf8(const wchar_t* text) {
    int size = WideCharToMultiByte(CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL);
    char* converted = malloc((size_t)size);
    WideCharToMultiByte(CP_UTF8, 0, text, -1, converted, size, NULL, NULL);
    return converted;
}

static char* Utf8Path(const wchar_t* folder, const wchar_t* name) {
    wchar_t path[PATH_CHARS];
    JoinPath(path, folder, name);
    return Utf8(path);
}

static int SetArguments(const PythonApi* api, PyInitConfig* config) {
    int count;
    LPWSTR* arguments = CommandLineToArgvW(GetCommandLineW(), &count);
    if (arguments == NULL) {
        return -1;
    }
    char** converted = malloc((size_t)count * sizeof(char*));
    for (int index = 0; index < count; index++) {
        converted[index] = Utf8(arguments[index]);
    }
    return api->PyInitConfig_SetStrList(config, "argv", (size_t)count, converted);
}

// The same settings as PyInstaller's bootloader, on top of Python's isolated configuration
static int Configure(const PythonApi* api, PyInitConfig* config, const wchar_t* home) {
    wchar_t executable[PATH_CHARS];
    GetModuleFileNameW(NULL, executable, PATH_CHARS);
    char* exe = Utf8(executable);
    char* folder = Utf8(home);
    char* searchPaths[] = {Utf8Path(home, L"base_library.zip"), Utf8Path(home, PYTHON_FOLDER L"\\lib-dynload"), folder};
    int failed = api->PyInitConfig_SetInt(config, "site_import", 0);
    failed |= api->PyInitConfig_SetInt(config, "write_bytecode", 0);
    failed |= api->PyInitConfig_SetInt(config, "install_signal_handlers", 1);
    failed |= api->PyInitConfig_SetInt(config, "configure_c_stdio", 1);
    failed |= api->PyInitConfig_SetInt(config, "parse_argv", 0);
    failed |= api->PyInitConfig_SetInt(config, "hash_seed", 0);
    failed |= api->PyInitConfig_SetStr(config, "program_name", exe);
    failed |= api->PyInitConfig_SetStr(config, "executable", exe);
    failed |= api->PyInitConfig_SetStr(config, "home", folder);
    failed |= api->PyInitConfig_SetStrList(config, "module_search_paths", 3, searchPaths);
    failed |= SetArguments(api, config);
    return failed;
}

static BOOL StartPython(const PythonApi* api, const wchar_t* home) {
    PyInitConfig* config = api->PyInitConfig_Create();
    if (config == NULL) {
        return FALSE;
    }
    if ((Configure(api, config, home) != 0) || (api->Py_InitializeFromInitConfig(config) != 0)) {
        const char* error = NULL;
        wchar_t message[PATH_CHARS] = L"Python did not start.";
        if ((api->PyInitConfig_GetError(config, &error) == 1) && (error != NULL)) {
            MultiByteToWideChar(CP_UTF8, 0, error, -1, message, PATH_CHARS);
        }
        ShowFailure(message);
        return FALSE;
    }
    api->PyInitConfig_Free(config);
    return TRUE;
}

static int RunBoot(const PythonApi* api, const Payload* payload, const wchar_t* home) {
    const PayloadHeader* header = payload->header;
    PyObject* boot = api->PyMarshal_ReadObjectFromString((const char*)payload->base + header->bootOffset,
                                                         header->bootSize);
    PyObject* globals = api->PyModule_GetDict(api->PyImport_AddModule("__main__"));
    if (boot != NULL) {
        api->PyDict_SetItemString(globals, "_boot", boot);
        api->PyDict_SetItemString(globals, "_home", api->PyUnicode_FromString(Utf8(home)));
        if (api->PyEval_EvalCode(api->PyTuple_GetItem(boot, 0), globals, globals) != NULL) {
            return 0;
        }
    }
    // ends the process with the right code on SystemExit
    api->PyErr_Print();
    return 1;
}

int RunPython(const Payload* payload, const wchar_t* home) {
    PythonApi api;
    // libraries loaded by bare name are looked up here, as in a PyInstaller exe
    SetDllDirectoryW(home);
    if (!LoadPython(home, &api)) {
        ShowFailure(L"Python could not be loaded.");
        return 1;
    }
    if (!StartPython(&api, home)) {
        return 1;
    }
    int exitCode = RunBoot(&api, payload, home);
    api.Py_FinalizeEx();
    return exitCode;
}

#pragma once

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>

#define PATH_CHARS 1024
#define HASH_BYTES 32
#define APP_NAME_CHARS 64

// ---- Payload.c: the resource LauncherPayload.py writes; both sides must agree on these layouts ----

#pragma pack(push, 1)
typedef struct {
    char magic[8];
    uint32_t fileCount;
    uint32_t bootOffset;
    uint32_t bootSize;
    uint8_t id[HASH_BYTES];
    wchar_t app[APP_NAME_CHARS];
} PayloadHeader;

typedef struct {
    uint64_t offset;
    uint32_t packedSize;
    uint32_t size;
    uint8_t hash[HASH_BYTES];
    uint32_t nameOffset;
    uint32_t repeated;
} PayloadFile;
#pragma pack(pop)

typedef struct {
    const uint8_t* base;
    const PayloadHeader* header;
    const PayloadFile* files;
} Payload;

BOOL OpenPayload(Payload* payload);
const wchar_t* PayloadFileName(const Payload* payload, const PayloadFile* file);
// The unpacked bytes, already checked against the hash; the caller frees them with HeapFree
uint8_t* UnpackFile(const Payload* payload, const PayloadFile* file);
BOOL FileMatches(const wchar_t* path, const PayloadFile* file);

// ---- Trust.c: who may write to the folder code is loaded from ----

typedef enum { TRUST_ADMINS, TRUST_USER } Trust;

BOOL IsElevated(void);
SECURITY_ATTRIBUTES* PrivateSecurity(Trust trust);
// Holding the handle keeps the folder and its parents from being renamed or deleted
HANDLE HoldTrustedFolder(const wchar_t* path, Trust trust, BOOL create);

// ---- RuntimeStore.c: the files on disk, shared by every game through hard links ----

typedef struct {
    wchar_t root[PATH_CHARS];
    wchar_t app[PATH_CHARS];
    wchar_t home[PATH_CHARS];
    wchar_t id[17];
    Trust trust;
} Runtime;

BOOL JoinPath(wchar_t* joined, const wchar_t* folder, const wchar_t* name);
HANDLE LockStore(const Runtime* runtime, DWORD timeoutMs);
BOOL IsComplete(const Runtime* runtime, const Payload* payload);
BOOL Extract(const Runtime* runtime, const Payload* payload);

// ---- RuntimeCleanup.c ----

void RemoveUnusedVersions(const Runtime* runtime);

// ---- RuntimeCache.c ----

BOOL UseCacheIn(const wchar_t* parent, Trust trust, BOOL create, const Payload* payload, Runtime* runtime);
BOOL PrepareRuntime(const Payload* payload, Runtime* runtime);
void StartCleanup(const Runtime* runtime);

// ---- PythonHost.c ----

int RunPython(const Payload* payload, const wchar_t* home);

// ---- Launcher.c ----

void ShowFailure(const wchar_t* message);

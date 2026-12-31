#include "Launcher.h"

#include <aclapi.h>
#include <sddl.h>
#include <wchar.h>

#define SDDL_CHARS 512
#define SID_TEXT_CHARS 192
#define TRUSTED_INSTALLER L"S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
#define WRITE_RIGHTS (FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_WRITE_EA | FILE_WRITE_ATTRIBUTES | FILE_DELETE_CHILD \
                      | DELETE | WRITE_DAC | WRITE_OWNER | GENERIC_WRITE | GENERIC_ALL)

static BOOL ReadToken(TOKEN_INFORMATION_CLASS kind, void* info, DWORD size) {
    HANDLE token;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
        return FALSE;
    }
    DWORD written;
    BOOL read = GetTokenInformation(token, kind, info, size, &written);
    CloseHandle(token);
    return read;
}

// A token that cannot be read counts as elevated: that picks the stricter folder
BOOL IsElevated(void) {
    TOKEN_ELEVATION elevation;
    return (!ReadToken(TokenElevation, &elevation, sizeof(elevation))) || (elevation.TokenIsElevated != 0);
}

static BOOL UserSid(wchar_t* text) {
    union {
        TOKEN_USER user;
        BYTE bytes[sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE];
    } info;
    LPWSTR sid;
    if ((!ReadToken(TokenUser, &info, sizeof(info))) || (!ConvertSidToStringSidW(info.user.User.Sid, &sid))) {
        return FALSE;
    }
    wcsncpy(text, sid, SID_TEXT_CHARS - 1);
    text[SID_TEXT_CHARS - 1] = L'\0';
    LocalFree(sid);
    return TRUE;
}

static BOOL BuildSecurity(Trust trust, SECURITY_ATTRIBUTES* attributes) {
    wchar_t sddl[SDDL_CHARS];
    if (trust == TRUST_ADMINS) {
        wcscpy(sddl, L"O:BAG:BAD:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)");
    } else {
        wchar_t user[SID_TEXT_CHARS];
        if (!UserSid(user)) {
            return FALSE;
        }
        swprintf(sddl, SDDL_CHARS, L"O:%lsD:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;%ls)", user, user);
    }
    attributes->nLength = sizeof(*attributes);
    attributes->bInheritHandle = FALSE;
    return ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1,
                                                                &attributes->lpSecurityDescriptor, NULL);
}

// NULL when it cannot be built. First called before any worker thread starts
SECURITY_ATTRIBUTES* PrivateSecurity(Trust trust) {
    static SECURITY_ATTRIBUTES attributes[2];
    SECURITY_ATTRIBUTES* wanted = &attributes[trust];
    if ((wanted->lpSecurityDescriptor == NULL) && (!BuildSecurity(trust, wanted))) {
        return NULL;
    }
    return wanted;
}

static BOOL IsTrustedSid(PSID sid, Trust trust) {
    if (IsWellKnownSid(sid, WinBuiltinAdministratorsSid) || IsWellKnownSid(sid, WinLocalSystemSid)) {
        return TRUE;
    }
    LPWSTR text;
    if (!ConvertSidToStringSidW(sid, &text)) {
        return FALSE;
    }
    wchar_t user[SID_TEXT_CHARS];
    BOOL trusted = (wcscmp(text, TRUSTED_INSTALLER) == 0)
        || ((trust == TRUST_USER) && UserSid(user) && (wcscmp(text, user) == 0));
    LocalFree(text);
    return trusted;
}

static BOOL OnlyTrustedWriters(PACL acl, Trust trust) {
    if (acl == NULL) {
        return FALSE;
    }
    for (DWORD index = 0; index < acl->AceCount; index++) {
        ACE_HEADER* ace;
        if (!GetAce(acl, index, (void**)&ace)) {
            return FALSE;
        }
        if (ace->AceType == ACCESS_DENIED_ACE_TYPE) {
            continue;
        }
        if (ace->AceType != ACCESS_ALLOWED_ACE_TYPE) {
            return FALSE;
        }
        ACCESS_ALLOWED_ACE* allowed = (ACCESS_ALLOWED_ACE*)ace;
        // on every folder in Program Files; it only names whoever is allowed to create something in it
        if (((ace->AceFlags & INHERIT_ONLY_ACE) != 0)
            && IsWellKnownSid((PSID)&allowed->SidStart, WinCreatorOwnerSid)) {
            continue;
        }
        if (((allowed->Mask & WRITE_RIGHTS) != 0) && (!IsTrustedSid((PSID)&allowed->SidStart, trust))) {
            return FALSE;
        }
    }
    return TRUE;
}

static BOOL IsTrustedFolder(HANDLE folder, Trust trust) {
    BY_HANDLE_FILE_INFORMATION info;
    if ((!GetFileInformationByHandle(folder, &info))
        || ((info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) == 0)
        || ((info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) != 0)) {
        return FALSE;
    }
    PSID owner;
    PACL acl;
    PSECURITY_DESCRIPTOR descriptor;
    if (GetSecurityInfo(folder, SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                        &owner, NULL, &acl, NULL, &descriptor) != ERROR_SUCCESS) {
        return FALSE;
    }
    BOOL trusted = (owner != NULL) && IsTrustedSid(owner, trust) && OnlyTrustedWriters(acl, trust);
    LocalFree(descriptor);
    return trusted;
}

HANDLE HoldTrustedFolder(const wchar_t* path, Trust trust, BOOL create) {
    if (create) {
        SECURITY_ATTRIBUTES* security = PrivateSecurity(trust);
        if ((security == NULL)
            || ((!CreateDirectoryW(path, security)) && (GetLastError() != ERROR_ALREADY_EXISTS))) {
            return INVALID_HANDLE_VALUE;
        }
    }
    // Windows only applies the share mode (no FILE_SHARE_DELETE) to a handle that asks for data access
    HANDLE folder = CreateFileW(path, FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES | READ_CONTROL,
                                FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING,
                                FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (folder == INVALID_HANDLE_VALUE) {
        return INVALID_HANDLE_VALUE;
    }
    if (!IsTrustedFolder(folder, trust)) {
        CloseHandle(folder);
        SetLastError(ERROR_INVALID_OWNER);
        return INVALID_HANDLE_VALUE;
    }
    return folder;
}

/* casual-gpu.exe : lance Python sur la carte graphique dediee (#528).
 *
 * Sur un PC a deux cartes, les pilotes AMD et NVIDIA choisissent la carte en cherchant deux symboles EXPORTES par l'executable. python.exe ne les a pas ;
 * ce programme les a, et execute Python dans le MEME processus (un python.exe lance a cote n'heriterait pas du choix).
 *
 * CASUAL_PYTHON = le python.exe a remplacer (pose par start.bat) : celui d'un dossier Python complet, ou celui d'un environnement .venv.
 * Pour les processus lances ensuite, sys.executable reste ce python.exe : ils tournent comme avant.
 * `casual-gpu.exe --essai` : verifie que Python peut etre charge, sans rien lancer ; rend 77 si tout va bien.
 * Fabrication et empreinte : casual-gpu.json (verifiee par tools/check_gl.py, check_lanceur_gpu).
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

__declspec(dllexport) DWORD AmdPowerXpressRequestHighPerformance = 1;
__declspec(dllexport) DWORD NvOptimusEnablement = 1;

#define LONG_PATH 1024
enum { ESSAI_OK = 77, SANS_PYTHON = 90, SANS_DLL = 91, DLL_REFUSEE = 92, SANS_ENTREE = 93 };

typedef int (*py_main_t)(int, wchar_t **);

/* La DLL de Python (python312.dll, jamais python3.dll) dans `dir` ; 0 si elle n'y est pas. */
static int find_dll(const wchar_t *dir, wchar_t *out) {
    wchar_t pattern[LONG_PATH];
    WIN32_FIND_DATAW found;
    int ok = 0;
    if (_snwprintf_s(pattern, LONG_PATH, _TRUNCATE, L"%ls\\python3*.dll", dir) < 0) return 0;
    HANDLE h = FindFirstFileW(pattern, &found);
    if (h == INVALID_HANDLE_VALUE) return 0;
    do {
        size_t n = wcslen(found.cFileName);
        if (n == 12 || n == 13) {                                   /* python39.dll, python312.dll */
            if (wcscmp(found.cFileName + n - 6, L"_d.dll") != 0)
                ok = _snwprintf_s(out, LONG_PATH, _TRUNCATE, L"%ls\\%ls", dir, found.cFileName) > 0;
        }
    } while (!ok && FindNextFileW(h, &found));
    FindClose(h);
    return ok;
}

/* Le dossier du Python de base d'un .venv : la ligne `home = ...` de pyvenv.cfg (UTF-8). */
static int venv_home(const wchar_t *cfg, wchar_t *out) {
    char line[LONG_PATH];
    int ok = 0;
    FILE *f = _wfopen(cfg, L"rb");
    if (!f) return 0;
    while (!ok && fgets(line, sizeof line, f)) {
        char *p = line;
        while (*p == ' ' || *p == '\t') p++;
        if (strncmp(p, "home", 4) != 0) continue;
        p += 4;
        while (*p == ' ' || *p == '\t') p++;
        if (*p != '=') continue;
        p++;
        while (*p == ' ' || *p == '\t') p++;
        size_t n = strlen(p);
        while (n && (p[n - 1] == '\n' || p[n - 1] == '\r' || p[n - 1] == ' ' || p[n - 1] == '\\')) p[--n] = 0;
        ok = n && MultiByteToWideChar(CP_UTF8, 0, p, -1, out, LONG_PATH) > 0;
    }
    fclose(f);
    return ok;
}

/* Remplace le dernier morceau du chemin par rien ; 0 s'il n'y en a plus. */
static int parent(wchar_t *path) {
    wchar_t *cut = wcsrchr(path, L'\\');
    if (!cut) return 0;
    *cut = 0;
    return 1;
}

int wmain(int argc, wchar_t **argv) {
    wchar_t python[LONG_PATH], dir[LONG_PATH], cfg[LONG_PATH], home[LONG_PATH], dll[LONG_PATH];
    DWORD n = GetEnvironmentVariableW(L"CASUAL_PYTHON", python, LONG_PATH);
    if (n == 0 || n >= LONG_PATH || GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES) {
        fwprintf(stderr, L"casual-gpu : CASUAL_PYTHON ne designe pas un python.exe\n");
        return SANS_PYTHON;
    }
    wcscpy_s(dir, LONG_PATH, python);
    int found = parent(dir) && find_dll(dir, dll);
    if (!found && parent(dir) && _snwprintf_s(cfg, LONG_PATH, _TRUNCATE, L"%ls\\pyvenv.cfg", dir) > 0)
        found = venv_home(cfg, home) && find_dll(home, dll);
    if (!found) {
        fwprintf(stderr, L"casual-gpu : DLL de Python introuvable pour %ls\n", python);
        return SANS_DLL;
    }
    HMODULE lib = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!lib) {
        fwprintf(stderr, L"casual-gpu : %ls ne se charge pas (erreur %lu)\n", dll, GetLastError());
        return DLL_REFUSEE;
    }
    py_main_t run = (py_main_t)(void *)GetProcAddress(lib, "Py_Main");
    if (!run) return SANS_ENTREE;
    if (argc == 2 && wcscmp(argv[1], L"--essai") == 0) return ESSAI_OK;
    _wputenv_s(L"__PYVENV_LAUNCHER__", python);                     /* comme le python.exe d'un .venv : Python se croit lance par `python` */
    _wputenv_s(L"CASUAL_PYTHON", L"");
    return run(argc, argv);
}

/* Klipper for Windows (portable): small program that starts the launcher
 *
 *   <folder>\python\pythonw.exe -E -s -X utf8
 *       "<folder>\windows\klipper_launcher.py" LAUNCH_CMD <arguments>
 *
 * Files dropped on the program in Explorer arrive as arguments.  Built
 * three times (Klipper.exe / Klipper Print.exe / Klipper Stop.exe) with a
 * different LAUNCH_CMD and icon.
 *
 * This file may be distributed under the terms of the GNU GPLv3 license.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

#ifndef LAUNCH_CMD
#define LAUNCH_CMD L"start"
#endif

#define MAX_LEN 32768

static int russian_ui(void)
{
    LANGID lid = GetUserDefaultUILanguage() & 0x3ff;
    return lid == 0x19 || lid == 0x23;
}

static void error_box(const wchar_t *text)
{
    MessageBoxW(NULL, text, L"Klipper", MB_OK | MB_ICONERROR);
}

/* Python needs the Universal C Runtime: part of Windows 10/11, on
 * Windows 8.1 it comes with Windows Update KB2999226 or the Visual C++
 * Redistributable */
static int has_ucrt(void)
{
    HMODULE lib = LoadLibraryW(L"ucrtbase.dll");
    if (!lib)
        return 0;
    FreeLibrary(lib);
    return 1;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show)
{
    static wchar_t dir[MAX_LEN], python[MAX_LEN], script[MAX_LEN];
    static wchar_t cmdline[3 * MAX_LEN], msg[2 * MAX_LEN];
    DWORD len = GetModuleFileNameW(NULL, dir, MAX_LEN);
    if (!len || len >= MAX_LEN)
        return 1;
    wchar_t *sep = wcsrchr(dir, L'\\');
    if (!sep)
        return 1;
    *sep = 0;
    _snwprintf(python, MAX_LEN, L"%ls\\python\\pythonw.exe", dir);
    _snwprintf(script, MAX_LEN, L"%ls\\windows\\klipper_launcher.py", dir);
    if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES
        || GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        _snwprintf(msg, 2 * MAX_LEN, russian_ui()
                   ? L"Не найдены файлы программы рядом с этим exe:\n%ls\n%ls"
                     L"\n\nРаспакуй архив целиком и запускай отсюда."
                   : L"Program files not found next to this exe:\n%ls\n%ls"
                     L"\n\nExtract the whole archive and start it from there.",
                   python, script);
        error_box(msg);
        return 1;
    }
    if (!has_ucrt()) {
        error_box(russian_ui()
            ? L"В Windows нет библиотеки Universal C Runtime, без неё Python"
              L" не запустится.\n\nУстанови Microsoft Visual C++"
              L" Redistributable 2015-2022 (x64) с сайта Microsoft"
              L" (vc_redist.x64.exe) или обновление Windows KB2999226,"
              L" потом запусти снова."
            : L"Windows lacks the Universal C Runtime that Python needs.\n\n"
              L"Install the Microsoft Visual C++ Redistributable 2015-2022"
              L" (x64) from Microsoft (vc_redist.x64.exe) or Windows update"
              L" KB2999226, then start again.");
        return 1;
    }
    _snwprintf(cmdline, 3 * MAX_LEN, L"\"%ls\" -E -s -X utf8 \"%ls\" %ls %ls",
               python, script, LAUNCH_CMD, args ? args : L"");
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (!CreateProcessW(python, cmdline, NULL, NULL, FALSE, 0, NULL, dir,
                        &si, &pi)) {
        DWORD err = GetLastError();
        _snwprintf(msg, 2 * MAX_LEN, russian_ui()
                   ? L"Не удалось запустить:\n%ls\n\nОшибка Windows %lu."
                   : L"Unable to start:\n%ls\n\nWindows error %lu.",
                   python, err);
        error_box(msg);
        return 1;
    }
    CloseHandle(pi.hThread);
    /* A crash right at start (eg, a missing DLL) ends with an NTSTATUS
     * error code - normal exits of the launcher are 0 or 1 */
    DWORD code = 0;
    if (WaitForSingleObject(pi.hProcess, 3000) == WAIT_OBJECT_0
        && GetExitCodeProcess(pi.hProcess, &code) && code >= 0xC0000000) {
        _snwprintf(msg, 2 * MAX_LEN, russian_ui()
                   ? L"Python не запустился (код 0x%08lX).\n\nЕсли раньше"
                     L" Windows писала про отсутствующий DLL - установи"
                     L" Microsoft Visual C++ Redistributable 2015-2022 (x64)."
                   : L"Python did not start (code 0x%08lX).\n\nIf Windows"
                     L" reported a missing DLL, install the Microsoft Visual"
                     L" C++ Redistributable 2015-2022 (x64).", code);
        error_box(msg);
    }
    CloseHandle(pi.hProcess);
    return 0;
}

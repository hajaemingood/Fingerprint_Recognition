#include "comparison_window.h"
#include "fingerprint_image.h"

#ifdef _MSC_VER
#pragma comment(                                                                                   \
    linker,                                                                                        \
    "/manifestdependency:\"type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\"")
#endif

// Entry point: initialize Windows image decoding, show the demo, then clean up.
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR commandLine, int showCommand)
{
    // Render native controls at monitor resolution instead of letting Windows stretch a bitmap.
    if (auto user = GetModuleHandleW(L"user32.dll"))
    {
        using SetAwareness = BOOL(WINAPI *)(HANDLE);
        auto setAwareness = reinterpret_cast<SetAwareness>(GetProcAddress(user, "SetProcessDpiAwarenessContext"));
        if (setAwareness) setAwareness(reinterpret_cast<HANDLE>(static_cast<INT_PTR>(-4))); // Per-monitor V2.
        else if (auto fallback = GetProcAddress(user, "SetProcessDPIAware"))
            reinterpret_cast<BOOL(WINAPI *)()>(fallback)();
    }
    const std::wstring arguments = commandLine ? commandLine : L"";
    const std::wstring workerPrefix = L"--fingerprint-worker ";
    const bool workerMode = arguments.compare(0, workerPrefix.size(), workerPrefix) == 0;
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED)))
    {
        if (workerMode) return ERROR_DLL_INIT_FAILED;
        MessageBoxW(nullptr, L"Windows 이미지 구성 요소를 초기화하지 못했습니다.",
                    L"Fingerprint Lab", MB_OK | MB_ICONERROR);
        return 1;
    }
    int result = 0;
    if (workerMode)
    {
        const auto directory = arguments.substr(workerPrefix.size());
        if (directory.size() < 3 || directory.front() != L'"' || directory.back() != L'"') result = 2;
        else result = demo::runEvaluationWorker(demo::fs::path(directory.substr(1, directory.size() - 2)));
    }
    else result = runComparisonWindow(instance, showCommand);
    CoUninitialize();
    return result;
}

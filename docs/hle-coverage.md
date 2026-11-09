# Max Payne 2: HLE coverage

Generated from `mp2host --import-report` after mapping all 27 modules. The host
resolves every import; a symbol without a lifted implementation becomes a stub.
`handled` means a C handler exists (or the runtime serves it in `heap.c`/`seh.c`/
`hle_fast.c`); `missing` means the process stops with the import's name if it is
called. Many MFC71 delay imports are features the game never uses.

## Summary

| Provider | Handled | Runtime | Missing |
|---|---:|---:|---:|
| `ADVAPI32.DLL` | 13 | 0 | 3 |
| `COMCTL32.DLL` | 0 | 0 | 17 |
| `COMDLG32.DLL` | 0 | 0 | 11 |
| `DINPUT.DLL` | 1 | 0 | 0 |
| `DSOUND.DLL` | 1 | 0 | 0 |
| `GDI32.DLL` | 16 | 0 | 100 |
| `KERNEL32.DLL` | 175 | 12 | 55 |
| `ODBC32.DLL` | 0 | 0 | 32 |
| `OLE32.DLL` | 0 | 0 | 80 |
| `OLEAUT32.DLL` | 0 | 0 | 52 |
| `OLEDLG.DLL` | 0 | 0 | 10 |
| `SHELL32.DLL` | 0 | 0 | 6 |
| `SHLWAPI.DLL` | 0 | 0 | 6 |
| `URLMON.DLL` | 0 | 0 | 4 |
| `USER32.DLL` | 90 | 0 | 130 |
| `WININET.DLL` | 0 | 0 | 39 |
| `WINMM.DLL` | 1 | 0 | 9 |
| `WINSPOOL.DRV` | 0 | 0 | 4 |
| `WS2_32.DLL` | 0 | 0 | 23 |
| `WSOCK32.DLL` | 0 | 0 | 14 |
| **total** | **297** | **12** | **595** |

## Startup-critical gaps

Missing symbols outside the MFC-only providers, sorted by provider. These are the
ones to implement first; the list is the work queue for the next bring-up run.

### `ADVAPI32.DLL` (3)

`GetFileSecurityA`, `IsTextUnicode`, `SetFileSecurityA`

### `GDI32.DLL` (100)

`AbortDoc`, `ArcTo`, `CloseMetaFile`, `CombineRgn`, `CopyMetaFileA`, `CreateBitmap`, `CreateDCA`, `CreateDIBPatternBrushPt`, `CreateEllipticRgn`, `CreateFontA`, `CreateHatchBrush`, `CreateMetaFileA`, `CreatePatternBrush`, `CreatePen`, `CreateRectRgn`, `CreateRectRgnIndirect`, `CreateSolidBrush`, `DeleteMetaFile`, `DPtoLP`, `Ellipse`, `EndDoc`, `EndPage`, `EnumFontFamiliesExA`, `EnumMetaFile`, `Escape`, `ExcludeClipRect`, `ExtCreatePen`, `ExtSelectClipRgn`, `ExtTextOutA`, `GetBkColor`, `GetBkMode`, `GetCharWidthA`, `GetClipBox`, `GetClipRgn`, `GetCurrentPositionEx`, `GetDCOrgEx`, `GetNearestColor`, `GetObjectType`, `GetPixel`, `GetPolyFillMode`, `GetRgnBox`, `GetROP2`, `GetStockObject`, `GetStretchBltMode`, `GetTextAlign`, `GetTextColor`, `GetTextExtentPoint32A`, `GetTextFaceA`, `GetTextMetricsA`, `GetViewportExtEx`, `GetViewportOrgEx`, `GetWindowExtEx`, `GetWindowOrgEx`, `IntersectClipRect`, `LineTo`, `LPtoDP`, `MoveToEx`, `OffsetClipRgn`, `OffsetRgn`, `OffsetViewportOrgEx`, `OffsetWindowOrgEx`, `PatBlt`, `PlayMetaFile`, `PlayMetaFileRecord`, `PolyBezierTo`, `PolyDraw`, `PolylineTo`, `PtVisible`, `Rectangle`, `RectVisible`, `RestoreDC`, `SaveDC`, `ScaleViewportExtEx`, `ScaleWindowExtEx`, `SelectClipPath`, `SelectClipRgn`, `SelectPalette`, `SetAbortProc`, `SetArcDirection`, `SetBrushOrgEx`, `SetColorAdjustment`, `SetMapperFlags`, `SetPixel`, `SetPolyFillMode`, `SetRectRgn`, `SetROP2`, `SetStretchBltMode`, `SetTextAlign`, `SetTextCharacterExtra`, `SetTextJustification`, `SetViewportExtEx`, `SetViewportOrgEx`, `SetWindowExtEx`, `SetWindowOrgEx`, `StartDocA`, `StartPage`, `StretchBlt`, `StretchDIBits`, `TextOutA`, `UnrealizeObject`

### `KERNEL32.DLL` (55)

`Beep`, `ConvertDefaultLocale`, `CreateDirectoryW`, `CreatePipe`, `CreateProcessA`, `CreateProcessW`, `DebugBreak`, `DeleteFileW`, `DuplicateHandle`, `EnumResourceLanguagesA`, `ExitThread`, `FindResourceExA`, `FreeResource`, `GetConsoleCP`, `GetConsoleOutputCP`, `GetDateFormatA`, `GetEnvironmentVariableW`, `GetExitCodeProcess`, `GetNumberOfConsoleInputEvents`, `GetPrivateProfileIntA`, `GetPrivateProfileStringA`, `GetProfileIntA`, `GetStringTypeExW`, `GetSystemInfo`, `GetTempFileNameA`, `GetTimeFormatA`, `GetWindowsDirectoryA`, `GlobalDeleteAtom`, `GlobalFindAtomA`, `GlobalGetAtomNameA`, `HeapWalk`, `IsDBCSLeadByteEx`, `IsDebuggerPresent`, `lstrcmpiW`, `lstrcmpW`, `lstrcpynW`, `lstrcpyW`, `MoveFileA`, `MoveFileW`, `OpenFileMappingA`, `OpenProcess`, `PeekConsoleInputA`, `PeekNamedPipe`, `ReadConsoleA`, `ReadConsoleInputA`, `ReadConsoleInputW`, `ReadConsoleW`, `ReadProcessMemory`, `SetCurrentDirectoryW`, `SetLocalTime`, `VirtualQuery`, `WriteConsoleA`, `WriteConsoleW`, `WritePrivateProfileStringA`, `WriteProcessMemory`

### `SHELL32.DLL` (6)

`DragAcceptFiles`, `DragFinish`, `DragQueryFileA`, `ExtractIconA`, `ShellExecuteExA`, `SHGetFileInfoA`

### `SHLWAPI.DLL` (6)

`PathFindExtensionA`, `PathFindFileNameA`, `PathIsUNCA`, `PathRemoveExtensionA`, `PathStripToRootA`, `UrlUnescapeA`

### `USER32.DLL` (130)

`AppendMenuA`, `BeginDeferWindowPos`, `BeginPaint`, `ChangeDisplaySettingsA`, `CharLowerA`, `CharLowerBuffA`, `CharLowerW`, `CharToOemA`, `CharUpperA`, `CharUpperW`, `CheckDlgButton`, `CheckMenuItem`, `CheckRadioButton`, `ChildWindowFromPoint`, `ClipCursor`, `CopyAcceleratorTableA`, `CopyRect`, `CountClipboardFormats`, `CreateDialogIndirectParamA`, `CreateMenu`, `CreatePopupMenu`, `DeferWindowPos`, `DefFrameProcA`, `DefMDIChildProcA`, `DeleteMenu`, `DestroyCursor`, `DestroyIcon`, `DestroyMenu`, `DrawEdge`, `DrawFocusRect`, `DrawIcon`, `DrawMenuBar`, `DrawTextExA`, `EnableMenuItem`, `EndDeferWindowPos`, `EndDialog`, `EndPaint`, `EnumChildWindows`, `EqualRect`, `FindWindowExA`, `GetClassInfoExA`, `GetDCEx`, `GetDialogBaseUnits`, `GetDlgItem`, `GetDlgItemInt`, `GetDlgItemTextA`, `GetMenu`, `GetMenuCheckMarkDimensions`, `GetMenuItemCount`, `GetMenuItemID`, `GetMenuItemInfoA`, `GetMenuState`, `GetMenuStringA`, `GetMessagePos`, `GetMessageTime`, `GetNextDlgGroupItem`, `GetNextDlgTabItem`, `GetScrollInfo`, `GetScrollPos`, `GetScrollRange`, `GetShellWindow`, `GetSubMenu`, `GetSystemMenu`, `GetTabbedTextExtentA`, `GetTopWindow`, `GetWindowDC`, `GetWindowModuleFileNameA`, `GetWindowPlacement`, `GetWindowThreadProcessId`, `GrayStringA`, `InflateRect`, `InSendMessage`, `InsertMenuA`, `InsertMenuItemA`, `IntersectRect`, `InvalidateRgn`, `IsClipboardFormatAvailable`, `IsDialogMessageA`, `IsDlgButtonChecked`, `IsRectEmpty`, `IsZoomed`, `LoadBitmapA`, `LoadMenuA`, `LockWindowUpdate`, `MapDialogRect`, `MapVirtualKeyA`, `MenuItemFromPoint`, `MessageBeep`, `ModifyMenuA`, `MsgWaitForMultipleObjects`, `OemKeyScan`, `OemToCharA`, `OffsetRect`, `PtInRect`, `RemoveMenu`, `ReuseDDElParam`, `ScrollWindow`, `ScrollWindowEx`, `SendDlgItemMessageA`, `SendMessageTimeoutA`, `SendMessageTimeoutW`, `SendNotifyMessageA`, `SetCursorPos`, `SetDlgItemInt`, `SetDlgItemTextA`, `SetMenu`, `SetMenuItemBitmaps`, `SetRect`, `SetRectEmpty`, `SetScrollInfo`, `SetScrollPos`, `SetScrollRange`, `SetWindowContextHelpId`, `SetWindowPlacement`, `SetWindowRgn`, `ShowCursor`, `ShowOwnedPopups`, `ShowScrollBar`, `TabbedTextOutA`, `TrackPopupMenu`, `TrackPopupMenuEx`, `TranslateMDISysAccel`, `UnionRect`, `UnpackDDElParam`, `ValidateRect`, `VkKeyScanA`, `WaitMessage`, `WindowFromDC`, `WindowFromPoint`, `WinHelpA`

### `WINMM.DLL` (9)

`waveOutClose`, `waveOutOpen`, `waveOutPause`, `waveOutPrepareHeader`, `waveOutReset`, `waveOutRestart`, `waveOutSetVolume`, `waveOutUnprepareHeader`, `waveOutWrite`

## MFC-only providers (low priority)

These bring in OLE, ODBC, WinINet, COMCTL32, common dialogs and WinSock from MFC71.
The game's own code does not import them; they are reachable only from MFC paths
the port does not use. They stay as stubs until a call proves otherwise.

- `COMCTL32.DLL`: 17 (#13, #14, #17, CreatePropertySheetPageA, DestroyPropertySheetPage, ImageList_Create, ImageList_Destroy, ImageList_Draw, ImageList_DrawIndirect, ImageList_Duplicate, ImageList_GetImageInfo, ImageList_LoadImageA, …)
- `COMDLG32.DLL`: 11 (ChooseColorA, ChooseFontA, CommDlgExtendedError, FindTextA, GetFileTitleA, GetOpenFileNameA, GetSaveFileNameA, PageSetupDlgA, PrintDlgA, PrintDlgExA, ReplaceTextA)
- `ODBC32.DLL`: 32 (#1, #10, #11, #12, #13, #14, #15, #16, #17, #18, #19, #2, …)
- `OLE32.DLL`: 80 (CLSIDFromProgID, CLSIDFromString, CoCreateInstance, CoDisconnectObject, CoFreeUnusedLibraries, CoGetClassObject, CoGetMalloc, CoInitialize, CoLockObjectExternal, CoMarshalInterface, CoRegisterClassObject, CoRegisterMessageFilter, …)
- `OLEAUT32.DLL`: 52 (#10, #104, #110, #113, #114, #12, #146, #148, #149, #15, #150, #16, …)
- `OLEDLG.DLL`: 10 (#1, #11, #12, #3, #4, #5, #6, #7, #8, #9)
- `URLMON.DLL`: 4 (CreateAsyncBindCtx, CreateURLMoniker, IsAsyncMoniker, RegisterBindStatusCallback)
- `WININET.DLL`: 39 (FtpCommandA, FtpCreateDirectoryA, FtpDeleteFileA, FtpFindFirstFileA, FtpGetCurrentDirectoryA, FtpGetFileA, FtpOpenFileA, FtpPutFileA, FtpRemoveDirectoryA, FtpRenameFileA, FtpSetCurrentDirectoryA, GopherCreateLocatorA, …)
- `WINSPOOL.DRV`: 4 (ClosePrinter, DocumentPropertiesA, GetJobA, OpenPrinterA)
- `WS2_32.DLL`: 23 (#1, #101, #11, #111, #112, #115, #116, #12, #15, #16, #17, #18, …)
- `WSOCK32.DLL`: 14 (#1, #111, #115, #116, #13, #151, #16, #18, #19, #2, #21, #23, …)


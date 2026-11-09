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
| `COMCTL32.DLL` | 4 | 0 | 13 |
| `COMDLG32.DLL` | 0 | 0 | 11 |
| `DINPUT.DLL` | 1 | 0 | 0 |
| `DSOUND.DLL` | 1 | 0 | 0 |
| `GDI32.DLL` | 57 | 0 | 59 |
| `KERNEL32.DLL` | 201 | 12 | 30 |
| `ODBC32.DLL` | 0 | 0 | 32 |
| `OLE32.DLL` | 7 | 0 | 73 |
| `OLEAUT32.DLL` | 0 | 0 | 52 |
| `OLEDLG.DLL` | 0 | 0 | 10 |
| `SHELL32.DLL` | 0 | 0 | 6 |
| `SHLWAPI.DLL` | 6 | 0 | 0 |
| `URLMON.DLL` | 0 | 0 | 4 |
| `USER32.DLL` | 156 | 0 | 64 |
| `WININET.DLL` | 0 | 0 | 39 |
| `WINMM.DLL` | 1 | 0 | 9 |
| `WINSPOOL.DRV` | 0 | 0 | 4 |
| `WS2_32.DLL` | 0 | 0 | 23 |
| `WSOCK32.DLL` | 0 | 0 | 14 |
| **total** | **447** | **12** | **446** |

## Startup-critical gaps

Missing symbols outside the MFC-only providers, sorted by provider. These are the
ones to implement first; the list is the work queue for the next bring-up run.

### `ADVAPI32.DLL` (3)

`GetFileSecurityA`, `IsTextUnicode`, `SetFileSecurityA`

### `GDI32.DLL` (59)

`AbortDoc`, `ArcTo`, `CloseMetaFile`, `CombineRgn`, `CopyMetaFileA`, `CreateBitmap`, `CreateDCA`, `CreateDIBPatternBrushPt`, `CreateEllipticRgn`, `CreateHatchBrush`, `CreateMetaFileA`, `CreatePatternBrush`, `DPtoLP`, `EndDoc`, `EndPage`, `EnumFontFamiliesExA`, `Escape`, `ExcludeClipRect`, `ExtCreatePen`, `ExtSelectClipRgn`, `GetClipRgn`, `GetCurrentPositionEx`, `GetNearestColor`, `GetObjectType`, `GetRgnBox`, `GetStockObject`, `GetViewportExtEx`, `GetViewportOrgEx`, `GetWindowExtEx`, `GetWindowOrgEx`, `IntersectClipRect`, `LPtoDP`, `OffsetClipRgn`, `OffsetRgn`, `OffsetViewportOrgEx`, `OffsetWindowOrgEx`, `PlayMetaFileRecord`, `PolyBezierTo`, `PolyDraw`, `PolylineTo`, `ScaleViewportExtEx`, `ScaleWindowExtEx`, `SelectClipPath`, `SelectClipRgn`, `SelectPalette`, `SetAbortProc`, `SetArcDirection`, `SetColorAdjustment`, `SetMapperFlags`, `SetRectRgn`, `SetTextCharacterExtra`, `SetTextJustification`, `SetViewportExtEx`, `SetViewportOrgEx`, `SetWindowExtEx`, `SetWindowOrgEx`, `StartDocA`, `StartPage`, `UnrealizeObject`

### `KERNEL32.DLL` (30)

`Beep`, `CreatePipe`, `CreateProcessA`, `CreateProcessW`, `DuplicateHandle`, `ExitThread`, `GetConsoleCP`, `GetConsoleOutputCP`, `GetEnvironmentVariableW`, `GetExitCodeProcess`, `GetNumberOfConsoleInputEvents`, `GetStringTypeExW`, `GetTempFileNameA`, `GlobalDeleteAtom`, `HeapWalk`, `IsDBCSLeadByteEx`, `IsProcessorFeaturePresent`, `OpenFileMappingA`, `OpenProcess`, `PeekConsoleInputA`, `PeekNamedPipe`, `ReadConsoleA`, `ReadConsoleInputA`, `ReadConsoleInputW`, `ReadConsoleW`, `ReadProcessMemory`, `SetLocalTime`, `WriteConsoleA`, `WriteConsoleW`, `WriteProcessMemory`

### `SHELL32.DLL` (6)

`DragAcceptFiles`, `DragFinish`, `DragQueryFileA`, `ExtractIconA`, `ShellExecuteExA`, `SHGetFileInfoA`

### `USER32.DLL` (64)

`ChangeDisplaySettingsA`, `CharLowerA`, `CharLowerBuffA`, `CharLowerW`, `CharToOemA`, `CharUpperA`, `CharUpperW`, `CheckRadioButton`, `ChildWindowFromPoint`, `CopyAcceleratorTableA`, `CountClipboardFormats`, `DefFrameProcA`, `DefMDIChildProcA`, `DeleteMenu`, `DestroyCursor`, `DestroyIcon`, `DrawEdge`, `DrawFocusRect`, `DrawIcon`, `DrawTextExA`, `EnumChildWindows`, `FindWindowExA`, `GetMenuCheckMarkDimensions`, `GetMessagePos`, `GetMessageTime`, `GetNextDlgGroupItem`, `GetNextDlgTabItem`, `GetScrollPos`, `GetScrollRange`, `GetShellWindow`, `GetTabbedTextExtentA`, `GetWindowModuleFileNameA`, `GrayStringA`, `InSendMessage`, `IsClipboardFormatAvailable`, `IsDialogMessageA`, `IsZoomed`, `LoadBitmapA`, `LoadMenuA`, `LockWindowUpdate`, `MenuItemFromPoint`, `ModifyMenuA`, `MsgWaitForMultipleObjects`, `OemKeyScan`, `OemToCharA`, `RemoveMenu`, `ReuseDDElParam`, `ScrollWindow`, `ScrollWindowEx`, `SendMessageTimeoutA`, `SendMessageTimeoutW`, `SendNotifyMessageA`, `SetMenuItemBitmaps`, `SetScrollPos`, `SetScrollRange`, `SetWindowContextHelpId`, `ShowOwnedPopups`, `TabbedTextOutA`, `TranslateMDISysAccel`, `UnpackDDElParam`, `VkKeyScanA`, `WaitMessage`, `WindowFromDC`, `WinHelpA`

### `WINMM.DLL` (9)

`waveOutClose`, `waveOutOpen`, `waveOutPause`, `waveOutPrepareHeader`, `waveOutReset`, `waveOutRestart`, `waveOutSetVolume`, `waveOutUnprepareHeader`, `waveOutWrite`

## MFC-only providers (low priority)

These bring in OLE, ODBC, WinINet, COMCTL32, common dialogs and WinSock from MFC71.
The game's own code does not import them; they are reachable only from MFC paths
the port does not use. They stay as stubs until a call proves otherwise.

- `COMCTL32.DLL`: 13 (#13, #14, #17, CreatePropertySheetPageA, DestroyPropertySheetPage, ImageList_DrawIndirect, ImageList_Duplicate, ImageList_GetImageInfo, ImageList_LoadImageA, ImageList_Merge, ImageList_Read, ImageList_Write, …)
- `COMDLG32.DLL`: 11 (ChooseColorA, ChooseFontA, CommDlgExtendedError, FindTextA, GetFileTitleA, GetOpenFileNameA, GetSaveFileNameA, PageSetupDlgA, PrintDlgA, PrintDlgExA, ReplaceTextA)
- `ODBC32.DLL`: 32 (#1, #10, #11, #12, #13, #14, #15, #16, #17, #18, #19, #2, …)
- `OLE32.DLL`: 73 (CLSIDFromProgID, CLSIDFromString, CoDisconnectObject, CoFreeUnusedLibraries, CoGetClassObject, CoGetMalloc, CoLockObjectExternal, CoMarshalInterface, CoRegisterClassObject, CoRegisterMessageFilter, CoRevokeClassObject, CoTreatAsClass, …)
- `OLEAUT32.DLL`: 52 (#10, #104, #110, #113, #114, #12, #146, #148, #149, #15, #150, #16, …)
- `OLEDLG.DLL`: 10 (#1, #11, #12, #3, #4, #5, #6, #7, #8, #9)
- `URLMON.DLL`: 4 (CreateAsyncBindCtx, CreateURLMoniker, IsAsyncMoniker, RegisterBindStatusCallback)
- `WININET.DLL`: 39 (FtpCommandA, FtpCreateDirectoryA, FtpDeleteFileA, FtpFindFirstFileA, FtpGetCurrentDirectoryA, FtpGetFileA, FtpOpenFileA, FtpPutFileA, FtpRemoveDirectoryA, FtpRenameFileA, FtpSetCurrentDirectoryA, GopherCreateLocatorA, …)
- `WINSPOOL.DRV`: 4 (ClosePrinter, DocumentPropertiesA, GetJobA, OpenPrinterA)
- `WS2_32.DLL`: 23 (#1, #101, #11, #111, #112, #115, #116, #12, #15, #16, #17, #18, …)
- `WSOCK32.DLL`: 14 (#1, #111, #115, #116, #13, #151, #16, #18, #19, #2, #21, #23, …)


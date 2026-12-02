# .NET desktop apps (WPF, WinForms)

## Recognise it

`.csproj` with `UseWPF` or `UseWindowsForms`, `.xaml` files, a tray icon class, a `Program.cs` that
sets up a mutex or a global exception handler. The scaffold reports windows (XAML class and title),
UI strings from XAML and code (menu headers, message boxes, tray tips), settings keys and data files.

## Where the proof is

- Most small apps write **no log**. Say so in "Before you start" and use the screen, the settings
  file, and Event Viewer > Windows Logs > Application for crashes.
- A global handler usually shows a dialog. Quote its text exactly as the expected failure message.
- Settings file location: from `data_locations`, usually under `%APPDATA%`. Back it up; deleting it
  gives a first run. A hand-edited bad file tests the repair path.

## Checks worth including

- Second launch while running (single-instance mutex): shows the first copy, starts no second.
- Tray menu: every item by exact label; each toggle takes effect and survives restart.
- Every window: opens, title as written, closes, reopens, remembers its position if it should.
- Autostart: registry value written and removed; check after reboot.
- Full-screen, multi-monitor and DPI changes if the app places windows.
- Quit from the tray: process ends, settings saved.
- Run as a normal user, not administrator, unless the app needs it.

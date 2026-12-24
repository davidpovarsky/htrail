# Pureline for Windows

A small window and an icon near the clock (WPF with the Windows 11 theme) in front of a background service.
What it must do is in `docs/PLATFORM_APPS.md`. Pictures are filtered on the server; the PC only sends its traffic there.

One program, four roles (`Program.cs`): the window; `--service`, which holds the membership and controls the tunnel;
`/service FILE`, WireGuard's own tunnel service; `--install` and `--uninstall`, which ask Windows for approval.

- `Device.cs`: membership and connection. `JoinClient.cs`: the join service. `Health.cs`: the filter's own answer.
- `WindowsParts.cs`: protected files, certificate, tunnel. `Background.cs`: the service and its pipe to the window.
- `Sentence.cs`: the sentence on screen. `Texts/`: Hebrew and English.

Build: `./build_native.ps1` once (WireGuard's library and driver), then `dotnet publish Pureline -c Release -r win-x64 --self-contained`.
Tests: `dotnet test Tests`; they start the real join service with Python (`PURELINE_PYTHON` when `python` is not it).
Pictures of every state, without installing: a Debug build with `--preview FOLDER`.
Real connection: `Tests/check_live.ps1`, only on the throwaway machine of `.github/workflows/pureline-windows.yml`.
Its build has `LimitedRoutes`: just Wikipedia goes through the tunnel. That build does not filter the PC and must never be given to anyone.

Known limit: programs that insist on a revocation list (Windows' own `curl` without `--ssl-no-revoke`) refuse the filter's certificates.

Not done yet: a signed installer, automatic updates, and a lock against turning filtering off.

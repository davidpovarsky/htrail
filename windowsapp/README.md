# Pureline for Windows

A small window and an icon near the clock (WPF with the Windows 11 theme) in front of a background service.
What it must do is in `docs/PLATFORM_APPS.md`. Pictures are filtered on the server; the PC only sends its traffic there.

One program, four roles (`Program.cs`): the window; `--service`, which holds the membership and controls the tunnel;
`/service FILE`, WireGuard's own tunnel service; `--install` and `--uninstall`, which ask Windows for approval.

- `Device.cs`: membership and connection. `JoinClient.cs`: the join service. `Health.cs`: the filter's own answer.
- `WindowsParts.cs`: protected files, certificate, tunnel. `Background.cs`: the service and its pipe to the window.
- `Outside.cs`: asks the account around the tunnel, from the tunnel's own process. `Lock.cs`: the code that keeps filtering on.
- `Setup.cs`: one folder for each version, and going back when a new one does not answer. `Update.cs`: signed updates.
- `Revocations.cs`: the filter's list of revoked certificates, without which curl and similar programs refuse every page.
- `home_network.go`: our one rule in WireGuard's firewall, for printers and other devices at home.
- `Sentence.cs`: the sentence on screen. `Texts/`: Hebrew and English.

Build: `./build_native.ps1` once (WireGuard's library and driver), then `dotnet publish Pureline -c Release -r win-x64 --self-contained`.
Tests: `dotnet test Tests`; they start the real join service with Python (`PURELINE_PYTHON` when `python` is not it).
Pictures of every state, without installing: a Debug build with `--preview FOLDER`.
Both checks take over a machine's traffic and run only on the throwaway machines of `.github/workflows/pureline-windows.yml`:
`Tests/check_local.ps1` (installer, lock, update, going back, removal; no live server) and `Tests/check_live.ps1` (all browsing
through the live server; needs a one-time code in the secret `PURELINE_JOIN_CODE`).

## A release

`./release.ps1 -Version 1.0.1 -DownloadFolder https://...` makes `Pureline-Setup.exe`, the update package and `latest.json`.
- Code signature: set `PURELINE_SIGN` to the signing command. Until there is a certificate, Windows warns about the installer.
- Updates: put `PURELINE_UPDATE_PRIVATE_KEY` in the environment, its public half in `PurelineUpdateKey`, and the address of
  `latest.json` in `PurelineUpdateUrl`. Both are empty now, so the app does not look for updates. Losing the private key means
  installed apps can never be updated again; anyone who has it can install programs on every customer's PC. Never in Git.

The lock stops people without administrator rights. An administrator of the PC can always remove a program, so a child needs
an ordinary Windows account. A forgotten code: remove the PC from the account, which opens the lock.

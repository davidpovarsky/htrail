# htrail · מפת קוד וקטלוג מאגר

<!-- code-atlas-live-sync-20261221 -->
## קטלוג חי לענף הנוכחי (`codex/pureline-remote-wireguard-poc-20261111`)

- **מאגר:** `davidpovarsky/htrail` · **ענף:** `codex/pureline-remote-wireguard-poc-20261111` · **בסיס מסונכרן:** `5ed2445769a4` · **תאריך סנכרון:** `2026-12-21`
- **סה״כ נתיבים במעקב (אחרי ניקיון):** `235` · **תיקיות קוד:** `31`
- **קבצי הקטלוג החי:** [תיקיות מימוש](.github/code-atlas/current/MODULES.md) · [עץ מלא](.github/code-atlas/current/TREE.txt) · [מפתח נתיבים](.github/code-atlas/current/paths.tsv) · [הצהרות קוד](.github/code-atlas/current/symbols.tsv)
- **כללי נקיות וראיות:** [`EVIDENCE_ARCHIVE.md`](EVIDENCE_ARCHIVE.md) · [`.github/workflows/evidence-hygiene-guard.yml`](.github/workflows/evidence-hygiene-guard.yml)

### עץ ברמה העליונה (codex/pureline-remote-wireguard-poc-20261111)

```text
  .github/  (6)
  .gitignore
  .gitmodules
  .serena/  (2)
  AGENTS.md
  CLAUDE.md
  EVIDENCE_ARCHIVE.md
  HTTrail-redesign-brief.md
  PROJECT_AGENT_GUIDANCE.md
  PROJECT_BOARD.md
  Package.resolved
  Package.swift
  README.md
  Resources/  (38)
  Sources/  (58)
  Tests/  (26)
  branding/  (3)
  docs/  (10)
  experiments/  (18)
  ios/  (1)
  iosapp/  (39)
  logo.svg
  scripts/  (9)
  site/  (13)
```

### התפלגות נתיבים (codex/pureline-remote-wireguard-poc-20261111)

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| משאבים ונכסים | 62 | `.gitignore` · `.gitmodules` |
| מימוש | 48 | `Sources/HTTrail/HTTrailApp.swift` · `Sources/HTTrailCore/AppGroup.swift` |
| שירותים וליבה | 28 | `Sources/HTTrailCore/APIClient/BodyEncoding.swift` · `Sources/HTTrailCore/APIClient/CodeGenerator.swift` |
| בדיקות | 28 | `Tests/HTTrailCoreTests/AppModelPairingTests.swift` · `Tests/HTTrailCoreTests/BodyEncodingTests.swift` |
| תיעוד | 24 | `AGENTS.md` · `CLAUDE.md` |
| מסכים וממשק | 23 | `Sources/HTTrail/Views/CaptureView.swift` · `Sources/HTTrail/Views/ComposeView.swift` |
| בנייה וכלים | 16 | `.github/workflows/build-ios-testflight.yml` · `.github/workflows/build-ios-unsigned.yml` |
| מודלים וחוזים | 6 | `Sources/HTTrailCore/Model/CaptureSession.swift` · `Sources/HTTrailCore/Model/Flow.swift` |
<!-- /code-atlas-live-sync-20261221 -->

## לפני כתיבה ובדיקות

1. בדקו את הענף ואת השינויים המקומיים (`git status --short --branch` ו־`git rev-parse HEAD`).
2. קראו את `AGENTS.md` / `CLAUDE.md` ואת `EVIDENCE_ARCHIVE.md` לפני הוספת קבצים.
3. שמרו על הפרדת Upstream/Downstream; אל תשמרו ראיות, לוגים או `.xcresult` בתוך המאגר (שמרו תחת `/mnt/development/projects/agent-evidence/htrail/` או `.reports/`).
4. ודאו שכל קובץ קוד חדש רשום ב־`Package.swift` / `.xcodeproj` / מניפסט הבנייה המתאים.

# htrail · מפת קוד וקטלוג מאגר

<!-- code-atlas-live-sync-20261221 -->
## קטלוג חי לענף הנוכחי (`feature/integrated-image-filter`)

- **מאגר:** `davidpovarsky/htrail` · **ענף:** `feature/integrated-image-filter` · **בסיס מסונכרן:** `09dfa21d5b27` · **תאריך סנכרון:** `2026-12-21`
- **סה״כ נתיבים במעקב (אחרי ניקיון):** `217` · **תיקיות קוד:** `29`
- **קבצי הקטלוג החי:** [תיקיות מימוש](.github/code-atlas/current/MODULES.md) · [עץ מלא](.github/code-atlas/current/TREE.txt) · [מפתח נתיבים](.github/code-atlas/current/paths.tsv) · [הצהרות קוד](.github/code-atlas/current/symbols.tsv)
- **כללי נקיות וראיות:** [`EVIDENCE_ARCHIVE.md`](EVIDENCE_ARCHIVE.md) · [`.github/workflows/evidence-hygiene-guard.yml`](.github/workflows/evidence-hygiene-guard.yml)

### עץ ברמה העליונה (feature/integrated-image-filter)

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
  ios/  (1)
  iosapp/  (39)
  logo.svg
  scripts/  (9)
  site/  (13)
```

### התפלגות נתיבים (feature/integrated-image-filter)

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| משאבים ונכסים | 58 | `.gitignore` · `.gitmodules` |
| מימוש | 41 | `Sources/HTTrail/HTTrailApp.swift` · `Sources/HTTrailCore/AppGroup.swift` |
| בדיקות | 28 | `Tests/HTTrailCoreTests/AppModelPairingTests.swift` · `Tests/HTTrailCoreTests/BodyEncodingTests.swift` |
| שירותים וליבה | 25 | `Sources/HTTrailCore/APIClient/BodyEncoding.swift` · `Sources/HTTrailCore/APIClient/CodeGenerator.swift` |
| מסכים וממשק | 23 | `Sources/HTTrail/Views/CaptureView.swift` · `Sources/HTTrail/Views/ComposeView.swift` |
| תיעוד | 20 | `AGENTS.md` · `CLAUDE.md` |
| בנייה וכלים | 16 | `.github/workflows/build-ios-testflight.yml` · `.github/workflows/build-ios-unsigned.yml` |
| מודלים וחוזים | 6 | `Sources/HTTrailCore/Model/CaptureSession.swift` · `Sources/HTTrailCore/Model/Flow.swift` |
<!-- /code-atlas-live-sync-20261221 -->

## לפני כתיבה ובדיקות

1. בדקו את הענף ואת השינויים המקומיים (`git status --short --branch` ו־`git rev-parse HEAD`).
2. קראו את `AGENTS.md` / `CLAUDE.md` ואת `EVIDENCE_ARCHIVE.md` לפני הוספת קבצים.
3. שמרו על הפרדת Upstream/Downstream; אל תשמרו ראיות, לוגים או `.xcresult` בתוך המאגר (שמרו תחת `/mnt/development/projects/agent-evidence/htrail/` או `.reports/`).
4. ודאו שכל קובץ קוד חדש רשום ב־`Package.swift` / `.xcodeproj` / מניפסט הבנייה המתאים.

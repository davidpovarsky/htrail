# HTTrail · יישום וכלי ליבה

<!-- code-atlas-live-sync-20261221 -->
## קטלוג חי לענף הנוכחי (`codex/pureline-profile-error-presentation-20261215`)

- **מאגר:** `davidpovarsky/htrail` · **ענף:** `codex/pureline-profile-error-presentation-20261215` · **בסיס מסונכרן:** `55d8f802e9d9` · **תאריך סנכרון:** `2026-12-21`
- **סה״כ נתיבים במעקב (אחרי ניקיון):** `3,258` · **תיקיות קוד:** `138`
- **קבצי הקטלוג החי:** [תיקיות מימוש](.github/code-atlas/current/MODULES.md) · [עץ מלא](.github/code-atlas/current/TREE.txt) · [מפתח נתיבים](.github/code-atlas/current/paths.tsv) · [הצהרות קוד](.github/code-atlas/current/symbols.tsv)
- **כללי נקיות וראיות:** [`EVIDENCE_ARCHIVE.md`](EVIDENCE_ARCHIVE.md) · [`.github/workflows/evidence-hygiene-guard.yml`](.github/workflows/evidence-hygiene-guard.yml)

### עץ ברמה העליונה (codex/pureline-profile-error-presentation-20261215)

```text
  .github/  (7)
  .gitignore
  .gitmodules
  .serena/  (2)
  AGENTS.md
  CLAUDE.md
  CODE_ATLAS.md
  EVIDENCE_ARCHIVE.md
  HTTrail-redesign-brief.md
  PROJECT_AGENT_GUIDANCE.md
  PROJECT_BOARD.md
  Package.resolved
  Package.swift
  Packages/  (10)
  README.md
  Resources/  (38)
  Sources/  (61)
  Tests/  (29)
  branding/  (3)
  deploy/  (25)
  docs/  (45)
  ios/  (1)
  iosapp/  (107)
  logo.svg
  scripts/  (29)
  site/  (13)
  tools/  (2875)
```

### התפלגות נתיבים (codex/pureline-profile-error-presentation-20261215)

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| משאבים ונכסים | 1770 | `.gitignore` · `.gitmodules` |
| מודלים וחוזים | 467 | `Sources/HTTrailCore/Model/CaptureSession.swift` · `Sources/HTTrailCore/Model/Flow.swift` |
| מימוש | 422 | `Packages/PurelineWireGuard/Sources/WireGuardKitC/WireGuardKitC.h` · `Packages/PurelineWireGuard/Sources/WireGuardKitC/key.c` |
| שירותים וליבה | 242 | `Sources/HTTrailCore/APIClient/BodyEncoding.swift` · `Sources/HTTrailCore/APIClient/CodeGenerator.swift` |
| מסכים וממשק | 142 | `Sources/HTTrail/Views/CaptureView.swift` · `Sources/HTTrail/Views/ComposeView.swift` |
| תיעוד | 107 | `AGENTS.md` · `CLAUDE.md` |
| בדיקות | 68 | `Tests/HTTrailCoreTests/AppModelPairingTests.swift` · `Tests/HTTrailCoreTests/BodyEncodingTests.swift` |
| בנייה וכלים | 40 | `.github/workflows/build-ios-testflight.yml` · `.github/workflows/build-ios-unsigned.yml` |
<!-- /code-atlas-live-sync-20261221 -->

[תיקיות מימוש](.github/code-atlas/MODULES.md) · [עץ מלא](.github/code-atlas/TREE.txt) · [מפתח נתיבים](.github/code-atlas/paths.tsv) · [הצהרות נבחרות](.github/code-atlas/symbols.tsv)

**בחירת גרסה** · המדריך להלן מתייחס לענף ברירת המחדל `main`. לפני עריכה השוו את ענף העבודה ואת מזהה הגרסה. המפה מתעדת את מבנה הפרויקט ואינה מעניקה הרשאות כתיבה.

**davidpovarsky/htrail** · [עץ הגרסה](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/) · 186 נתיבים

`main` · `3080871a39489ce7f2c0ca4d6356991640788a90`

מקור ההשוואה — [anusoft/htrail](https://github.com/anusoft/htrail/tree/53b2e1e9a4d6e3995ffa70a046cff28276d61fa1) · 53b2e1e9a4d6e3995ffa70a046cff28276d61fa1

## משימה לדוגמה · הצגת פריט קיים בממשק

| תפקיד | מקום בעץ | דוגמה או הצהרה | השוואת הדוגמה |
|---|---|---|---|
| מודל | [`Sources/HTTrailCore/Model`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Model) | [`Sources/HTTrailCore/Model/Flow.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Model/Flow.swift) [Flow](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Model/Flow.swift#L118) | זהה למקור |
| אחסון | [`Sources/HTTrailCore/Persistence`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Persistence) | [`Sources/HTTrailCore/Persistence/JSONStore.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Persistence/JSONStore.swift) [JSONStore](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Persistence/JSONStore.swift#L4) | זהה למקור |
| רכיבים | [`Sources/HTTrailCore/UI`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI) | [`Sources/HTTrailCore/UI/Theme.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI/Theme.swift) [Theme](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI/Theme.swift#L43) | זהה למקור |
| מסכי iOS | [`iosapp/Sources`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources) | [`iosapp/Sources/App.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources/App.swift) [HTTrailiOSApp](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources/App.swift#L6) | זהה למקור |
| בדיקות | [`Tests/HTTrailCoreTests`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests) | [`Tests/HTTrailCoreTests/FeatureTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/FeatureTests.swift) [ProfileGeneratorTests](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/FeatureTests.swift#L4) | זהה למקור |

הפרידו טקסט תצוגה ממבנה הנתונים. השתמשו בדוגמה סינתטית לבדיקת רשימה ריקה ופריט שמור.

## איפה משלבים שינוי

| תפקיד | מקום בעץ | דוגמה או הצהרה | השוואת הדוגמה |
|---|---|---|---|
| ייצוא | [`Sources/HTTrailCore/Export`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Export) | [`Sources/HTTrailCore/Export/HARExporter.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Export/HARExporter.swift) [HARExporter](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Export/HARExporter.swift#L5) | זהה למקור |
| כלי שורת פקודה | [`Sources/HTTrail`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrail) | [`Sources/HTTrail/HTTrailApp.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrail/HTTrailApp.swift) [HTTrailApp](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrail/HTTrailApp.swift#L6) | זהה למקור |
| אתר ותיעוד | [`site`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/site) | [`site/404.html`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/site/404.html)  | זהה למקור |

הטבלה מתארת סדר בדיקה מומלץ. הדוגמאות בתיקיות הן נקודות עיון. התאימו את השינוי למחלקה או לממשק הקיימים לאחר בדיקת הקריאות והבעלות.

## לפני כתיבה ובדיקות

1. בדקו את הענף ואת השינויים המקומיים. קראו את הוראות המאגר והוראות התיקיות החלות על הקובץ. [`AGENTS.md`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/AGENTS.md)
2. השוו את שורות היעד למקור ולהיסטוריה. שמרו את קוד המקור ואת החוזים הקיימים. הרחבה מקומית שייכת לשכבת הפורק. נתיב חדש או שונה אינו הוכחת בעלות.
3. ודאו שהקובץ נכלל ביעד, בחבילה או ברישום הנכון. [`Package.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Package.swift)
4. התחילו בבדיקה הקרובה לפעולה, שחזרו את המקרה המקורי והוסיפו מקרה גבול. [`Tests/HTTrailCoreTests`](https://github.com/davidpovarsky/htrail/tree/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests) · [`Tests/HTTrailCoreTests/FeatureTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/FeatureTests.swift) · [`Tests/HTTrailCoreTests/BodyEncodingTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/BodyEncodingTests.swift) · [`Tests/HTTrailCoreTests/ImageSnifferTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/ImageSnifferTests.swift) · [`Tests/HTTrailCoreTests/ResourceTypeTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/ResourceTypeTests.swift)
5. ודאו שההפרש כולל רק את השינוי שלכם. תעדו גרסה, קבצים ובדיקות בפועל.

```sh
git status --short --branch
git rev-parse HEAD
git log -5 --oneline -- "Sources/HTTrailCore/Model"
git diff --check
```

## עץ ברמה העליונה

```text
  .github/  (5)
  .serena/  (2)
  AGENTS.md
  Package.swift
  Resources/  (38)
  Sources/  (55)
  Tests/  (25)
  branding/  (3)
  docs/  (9)
  ios/  (1)
  iosapp/  (19)
  scripts/  (6)
  site/  (13)
```

## אינדקס לפי שמות ונתיבים

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| בנייה וכלים | 19 | [`Package.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Package.swift) · [`Package.resolved`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Package.resolved) |
| מימוש נוסף | 27 | [`iosapp/Sources/App.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources/App.swift) · [`Sources/HTTrail/HTTrailApp.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrail/HTTrailApp.swift) |
| מסכים ותצוגה | 15 | [`iosapp/Sources/RulesView.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources/RulesView.swift) · [`iosapp/Sources/SetupView.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/iosapp/Sources/SetupView.swift) |
| שירותים וגישור | 14 | [`Sources/HTTrailCore/LocalNetwork.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/LocalNetwork.swift) · [`Sources/HTTrailCore/ProfileHTTPServer.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/ProfileHTTPServer.swift) |
| מודלים וחוזים | 6 | [`Sources/HTTrailCore/Model/Flow.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Model/Flow.swift) · [`Sources/HTTrailCore/UI/AppModel.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI/AppModel.swift) |
| מצב ובקרים | 7 | [`Sources/HTTrailCore/Persistence/JSONStore.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Persistence/JSONStore.swift) · [`Sources/HTTrailCore/Persistence/CaptureSessionStore.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/Persistence/CaptureSessionStore.swift) |
| רכיבי ממשק | 4 | [`Sources/HTTrailCore/UI/Theme.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI/Theme.swift) · [`Sources/HTTrailCore/UI/SharedComponents.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Sources/HTTrailCore/UI/SharedComponents.swift) |
| בדיקות | 25 | [`Tests/HTTrailCoreTests/FeatureTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/FeatureTests.swift) · [`Tests/HTTrailCoreTests/BodyEncodingTests.swift`](https://github.com/davidpovarsky/htrail/blob/3080871a39489ce7f2c0ca4d6356991640788a90/Tests/HTTrailCoreTests/BodyEncodingTests.swift) |

העץ משקף את גרסת המקור שלפני הוספת המדריך. הסיווג האוטומטי הוא כלי איתור. סימוני ההצהרות נלקחו מסריקה טקסטואלית של קובצי מפתח לפי מזהה Git. היקף הבדיקות במדריך הוא המלצה בלבד.

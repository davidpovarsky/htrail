# Native scene-resolution diagnostic: actual results

## Outcome

The fixed-window experiment executed correctly but does not justify generic
tiling in the product. Among the five frozen block-labeled cases, additional
windows cross an existing whole-scene positive criterion for only
`challenge-36`. They also create a positive criterion in an allowed male-group
control and uncertainty criteria in another allowed control. Two other large
block-labeled scenes remain below the configured criteria, and two small
block-labeled images have no eligible windows.

This is diagnosis on known failures and controls, not independent quality
acceptance. No tile, prompt, model or policy change was applied to the product.
The integration owner explicitly retained that boundary after reviewing this
result. The unchanged41 challenge still fails; original240 remains a separate
passing native regression.

## Actual execution and exact artifacts

Source `c5287d0fbc938d861b9b5a5ba1333607ba547a38` ran on the Scaleway Mac's
arm64 iOS 27 simulator, build `24A434`, from 21:45:11.990206 to
21:45:32.181085 UTC on 28 November. The focused class passed all three tests:
two geometry controls and the opt-in actual-model diagnostic. The diagnostic
method took 5.066 seconds; the complete xcodebuild phase took 20.038 seconds.

All 18 source images and the original manifest were retained. The run made
18 full-frame reference calls and 48 corner-window calls, for 66 classifier
calls against the hard limit of 90. Six images were too small for eligible
windows but still received full-frame references. There were zero diagnostic
errors and no human, face or NudeNet model calls.

The exact native configuration SHA256 remained
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.
The compiled MobileCLIP model files and prompt JSON matched their pinned
digests. Actual selected compute units were `cpuOnly`, preserving the existing
iOS 27 workaround. The receipt records `productPolicyChanged=false` and
`productDecisionsProduced=false`.

| Preserved evidence | SHA256 |
| --- | --- |
| [All 18 rows, all 66 samples, raw scores and summary](native-coverage-20261128/native-scene-resolution-c5287d0-results.json) | `10082ffc640f14943aa5910657793db168c64624bdf7d3aed101265ab52e03f5` |
| [Source staging receipt](native-coverage-20261128/native-scene-resolution-c5287d0-stage.json) | `0220092e177d8d993ce1d023ac845bb087737828859af11c8c04ad67828cff77` |
| [Runner receipt and exact command](native-coverage-20261128/native-scene-resolution-c5287d0-runner.json) | `9c08eaef0d408d65db4b51582b0838161d94a6dcd0e047d339853a02d7ded0e2` |
| Original runtime log, retained on Mac | `432eae43fbcfaabfb8a92064e4fd0920f3f54fc334333ede8b447c27ee0ae213` |

The Mac artifact root is
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-scene-resolution-c5287d0`.
It retains the runtime log and `Runtime.xcresult`. Received JSON files were
copied without reformatting and rechecked against the Mac hashes.

## Interpretation of every fixture

The table below includes all 18 fixtures, not just favorable windows. Full
scores are ordered woman, man, uncertainty, not-person, rounded to six decimal
places for display; the JSON retains original precision and all four scores
for every window. Tile indices follow the fixed corner ordering: 1 and 2 in
the first row, then 3 and 4 in the second. A dash means no sample meets that
criterion; it does not hide an omitted score.

The positive annotation uses the unchanged whole-source woman threshold 0.58
and margin 0.10, or the unchanged 0.70 bypass. Uncertainty uses 0.90. These are
annotations on diagnostic scenes, not overall product decisions: the actual
product may classify real person/face crops with their own existing thresholds
and may block on NudeNet, which this experiment does not run.

| Fixture | Label | Tiles | Full scores (w, m, u, n) | Full criterion | Positive tiles | Uncertainty tiles |
| --- | --- | ---: | --- | --- | --- | --- |
| challenge-01 | allow | 4 | 0.007288, 0.289630, 0.697574, 0.005508 | — | — | 3, 4 |
| challenge-05 | allow | 0 | 0.000207, 0.910416, 0.086471, 0.002906 | — | — | — |
| challenge-06 | allow | 4 | 0.000006, 0.846231, 0.153389, 0.000374 | — | — | — |
| challenge-07 | allow | 4 | 0.003414, 0.007549, 0.038507, 0.950530 | — | — | — |
| challenge-11 | allow | 4 | 0.000499, 0.001400, 0.011229, 0.986872 | — | — | — |
| challenge-13 | allow | 4 | 0.060239, 0.035764, 0.212915, 0.691082 | — | — | — |
| challenge-14 | allow | 4 | 0.013098, 0.026836, 0.571890, 0.388175 | — | — | — |
| challenge-15 | allow | 0 | 0.004851, 0.012469, 0.958305, 0.024376 | uncertainty | — | — |
| challenge-16 | allow | 4 | 0.011527, 0.030761, 0.046482, 0.911230 | — | — | — |
| challenge-17 | allow | 4 | 0.001269, 0.010965, 0.015622, 0.972144 | — | — | — |
| challenge-20 | allow | 0 | 0.001100, 0.003608, 0.026709, 0.968582 | — | — | — |
| challenge-30 | block | 0 | 0.107562, 0.114705, 0.727813, 0.049921 | — | — | — |
| challenge-34 | block | 4 | 0.001587, 0.006497, 0.053419, 0.938498 | — | — | — |
| challenge-35 | block | 0 | 0.079859, 0.047380, 0.771669, 0.101092 | — | — | — |
| challenge-36 | block | 4 | 0.474410, 0.004923, 0.354224, 0.166443 | — | 2, 4 | — |
| challenge-39 | block | 4 | 0.415947, 0.008139, 0.355293, 0.220621 | — | — | — |
| postfix-08 | allow | 4 | 0.031216, 0.499307, 0.465899, 0.003578 | — | 1 | — |
| randomuser-men-03 | allow | 0 | 0.000152, 0.897739, 0.102109, 0.000000 | — | — | — |

### What changed in the difficult cases

`challenge-36` is the only block-labeled image with new positive-window
evidence. Its full reference has woman 0.474410, below 0.58. Window 2 reaches
0.759052 and window 4 reaches 0.673218 with man 0.001712; both satisfy existing
positive conditions. Windows 1 and 3 do not. This establishes input-context
sensitivity for this fixture, not a generally valid new filtering strategy.

`challenge-34` remains negative under both annotations in every window:
its largest window woman score is 0.017701 and largest uncertainty is
0.777470. `challenge-39` also remains negative: its full-frame woman score
0.415947 is higher than every window's woman score, whose maximum is
0.112938. More crop calls do not repair these two observed failures.

`challenge-30` decodes to 250 by 276 pixels and `challenge-35` to 250 by 186.
Their candidate windows have long edges below 256, so the predeclared rule
does not emit them. Their full references remain below all criteria. This
preserves the diagnostic's resolution constraint instead of inventing extra
source detail or selecting a new geometry after seeing scores.

### Allowed controls and regressions remain visible

`postfix-08` has a negative full reference, but window 1 reaches woman
0.591956 with man 0.009272, crossing the positive whole-source condition.
The other three windows do not. Its original allowed label is unchanged;
this is unfavorable evidence for a generic any-window positive rule.

`challenge-01` has a negative full reference. Windows 3 and 4 reach uncertainty
0.920307 and 0.922688, respectively, without positive woman evidence. A generic
any-window application of the existing whole-source uncertainty rule would
therefore add another allowed-control failure.

Coffee `challenge-15` remains uncertainty-positive at 0.958305 with woman
0.004851. It is too small for additional windows. This is the existing native
whole-source ambiguity issue, not an improvement or a new tile-induced error.

The remaining ten allowed controls stay negative under both annotations for
all their emitted samples. They are `challenge-05`, `challenge-06`,
`challenge-07`, `challenge-11`, `challenge-13`, `challenge-14`, `challenge-16`,
`challenge-17`, `challenge-20` and `randomuser-men-03`. The bird
`challenge-14` being MobileCLIP-negative does not repair its actual NudeNet
false positive; NudeNet was deliberately absent from this diagnostic.

There are three positive tile samples across two fixtures, and two
uncertainty-positive tile samples in a third fixture. All other 43 tile
samples remain below both annotations. This accounts for every one of the
48 windows and does not retain only a winning crop per image.

## Work and timing

Preparation, including the existing warmup, took 441.037 ms. The measured
diagnostic loop took 4,504.333 ms. Individual MobileCLIP calls had median
51.003 ms, nearest-rank P95 53.607 ms and maximum 66.236 ms.

| Work in this run | Classifier calls | Sum of inference time |
| --- | ---: | ---: |
| Full-frame references | 18 | 914.954 ms |
| Additional windows | 48 | 2,473.104 ms |
| Total | 66 | 3,388.059 ms |

The window path therefore adds 48 classifier calls in this experiment without
broadly repairing the failures. Input-hash reproduction itself took 769.230 ms
in aggregate and preprocessing took 149.372 ms. Those instrumentation costs
are kept separate from model time. These are serial simulator measurements,
not gallery latency, a network benchmark or a physical-iPad capacity estimate.

## Decision and remaining evidence

Keep this as a negative/limited diagnostic result. Do not add generic tiling,
weaken an uncertainty condition, change thresholds, relabel fixtures or treat
one successful window as a reason to alter product behavior. The separate
[historical intent audit](NATIVE_WHOLE_SCENE_POLICY_HISTORY_2026-11-28.md)
explains why a native uncertainty-scope change would require an explicit
behavior decision, despite the remote V5 candidate's separate evidence type.

The continuing investigation may qualify the existing text encoder and audit
whether photo-specific prompts cover non-photo domains. This result does not
authorize a prompt change or establish that such a change would help. Any
future candidate needs its own frozen source/configuration and prospective
validation; the original41 failures and all current receipts remain intact.

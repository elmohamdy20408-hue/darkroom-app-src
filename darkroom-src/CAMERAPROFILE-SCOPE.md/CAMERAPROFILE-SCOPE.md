# CameraProfile: what the engine does today, and what a real stage would cost

Written 2026-12-08, after the fidelity audit. Short version: the key is ignored,
that is a limit rather than a bug, and this note exists so a real colour mismatch
on a real photo starts from numbers instead of a re-derivation.

## What the presets ask for

51 of the 300 presets in the imported packs name a camera profile:

| value | presets |
|---|---|
| `Embedded` | 30 |
| `Default Color` | 8 |
| `Adobe Standard` | 7 |
| `ACR 2.4` / `3.3` / `4.4` / `4.6` | 5 |
| `Camera Standard v4` | 1 |

The Darkroom Originals (118 presets in `presets_lib/`) name none.

## What the renderer does

`lrrender.render()` calls `colorlab.camera_profile_v2()` only when `ColorEngine`
is not `v1` **and** the name is one of six profiles we model (`Neutral`,
`Standard`, `Vivid`, `Portrait`, `Landscape`, `Flat`). Those six are
approximations - a contrast term, a chroma gain and a hue-band table - not camera
measurements. Every other name, including all 51 above, falls through to sRGB
unchanged.

That used to be silent. `lrrender.unapplied_profile_notes(settings)` now returns
one line per unhonoured key naming the requested value, and the app prints it and
shows it in the status bar when a preset is applied. It touches no pixels: all
300 presets render byte-identical with and without it.

## What a real stage would take

1. **A stage between raw decode and base tone**, on linear camera RGB, ordered
   camera matrix -> white balance -> base tone. The engine has no such stage.
2. **Inputs it would read**: from the raw file, the DNG/TIFF colour tags
   (`ColorMatrix1/2`, `ForwardMatrix1/2`, `CalibrationIlluminant`,
   `AsShotNeutral`) or an embedded `.dcp`; from the preset, its `CameraProfile`
   value.
3. **Cost**: the stage plus matrix/tone application, tested against the full
   300-preset sweep - about 2 days. A `.dcp` parser (TIFF container: matrices,
   `HueSatMap`, `ToneCurve`) - about 1 day.
4. **The part that decides it**: Adobe's `.dcp` files cannot be redistributed and
   we have no colour-chart shots of the user's cameras. Either we build our own
   per camera (about an hour each, plus a chart), or we let a user drop their own
   `.dcp` in at runtime (no licensing problem, nothing works out of the box), or
   we honour the ACR number as a label only - cosmetic, and not support.

Building the stage without profiles would ship a partial, which is worse than an
honest limit. The trigger to commission it: a real photo where the preset colour
is wrong and the profile is the cause.

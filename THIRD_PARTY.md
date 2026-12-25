# Third-party software and models

PROJECT STARK is MIT-licensed. The original A.D.A V2 copyright remains
Copyright (c) 2025 Nazir Louis. See [LICENSE](LICENSE).

This file records redistribution terms for bundled assets and for runtime
dependencies that are installed separately or packaged with the application.

## Bundled in this repository

| Asset | Origin | License | Redistribution notes |
|-------|--------|---------|----------------------|
| `public/hand_landmarker.task` | Google MediaPipe Hand Landmarker | Apache License 2.0 | Unmodified model bundle. License copy: `third_party/mediapipe/LICENSE`. Notice: `third_party/mediapipe/NOTICE`. |
| `backend/face_landmarker.task` | Google MediaPipe Face Landmarker float16/1 | Apache License 2.0 | Unmodified model bundle. Same MediaPipe license and notice files. |
| `build/icon.png`, `build/icon.icns` | PROJECT STARK application icon | Same MIT license as this repository | Original PROJECT STARK artwork created for this application. |
| `docs/screenshots/*.png` | Packaged-app captures | Same MIT license as this repository | Sanitized documentation images. |

Apache 2.0 redistribution requires giving recipients a copy of the license and
retaining attribution notices. Those files are included.

## Packaged application runtime

The installer `JARVIS-v1.0.0-beta.1-macOS-arm64.dmg` bundles a Python 3.11
runtime and the application dependencies required to launch without a separate
Python, Conda, or Node.js install. Unused test and audit tools such as
`pytest` and `pip-audit` are removed from that bundled runtime.

| Component | How it is obtained | License |
|-----------|--------------------|---------|
| `@mediapipe/tasks-vision` and other npm packages | `npm install` | See each package. MediaPipe Tasks Vision is Apache 2.0. |
| Python packages in `requirements.txt` | `pip install -r requirements.txt` | See each package. |
| openWakeWord 0.6.0 code | Installed with the Python dependencies and bundled in the DMG | Apache License 2.0. License copy: `third_party/openwakeword/LICENSE`. |
| openWakeWord pretrained models | Source installs may receive them with the openWakeWord package. The packaged DMG does **not** redistribute these restricted model files. | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International. These model files are not committed to the source repository. See the wake-word section below. |
| python-kasa 0.13.0 | Optional source dependency. The packaged Python runtime does **not** include this GPL library. | GPL-3.0-or-later. License copy: `third_party/python-kasa/LICENSE`. |
| zeroconf 0.154.1 | Bundled with the packaged Python runtime; also installed from `requirements.txt` | LGPL-2.1-or-later. License copy: `third_party/zeroconf/LICENSE`. |
| ocpsvg 0.7.0 | Bundled as a CAD dependency | Apache License 2.0. License copy: `third_party/ocpsvg/LICENSE`. |
| Open CASCADE Technology 8.0.1 | Dynamic libraries inside the bundled `cadquery-ocp-novtk` wheel | LGPL-2.1 with the Open CASCADE exception. See `third_party/opencascade/`. |
| FFmpeg 9.0.2 | Dynamic libraries inside the bundled OpenCV wheels. The binaries report an LGPL build with no GPL or nonfree components. | LGPL-2.1-or-later. License copy: `LICENSE-3RD-PARTY.txt` in the bundled OpenCV package. |
| GCC runtime libraries | Dynamic libraries inside the bundled SciPy wheel | GPL-3.0 with the GCC Runtime Library Exception; `libquadmath` is LGPL-2.1-or-later. License copy: the bundled SciPy license file. |
| GNU Readline | Removed from the packaged Python runtime. Not used by the application. | GPL-3.0; not redistributed |
| ONNX Runtime | Installed with the Python dependencies | MIT License |
| Google Gemini API | User-supplied API key | Google API terms. No Gemini model weights are bundled. |

Most other bundled Python packages use permissive licenses such as MIT, BSD,
Apache 2.0, PSF, or ISC. MPL-2.0 packages such as `certifi` remain under MPL
for those files only.

## openWakeWord pretrained models

The Hey Jarvis model is a separate work from the openWakeWord source code.

- openWakeWord **code** is Apache License 2.0.
- openWakeWord states that **all included pretrained models** are licensed
  under [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-nc-sa/4.0/).
  That includes `hey_jarvis_v0.1.onnx`, `hey_jarvis_v0.1.tflite`, and the
  accompanying `embedding_model`, `melspectrogram`, and `silero_vad` files
  shipped with the package.
- This source repository does **not** commit those model files.
- Redistribution rights for unrestricted public installer distribution were
  **not verified**. The packaged `v1.0.0-beta.1` application therefore
  **excludes** the pretrained `.onnx` and `.tflite` model files.
- Wake-word detection is optional. Normal Gemini Live voice conversation does
  not need those models. If a user later places the required ONNX files in
  the application data folder under `wakeword-models/`, or sets
  `JARVIS_WAKE_MODEL_DIR`, the application can load them locally.
- The application does not download the restricted models. See
  `backend/wake_word.py`.

Anyone who separately obtains or redistributes the pretrained models must
follow CC BY-NC-SA 4.0 separately from this project's MIT license:

1. **Attribution.** Credit openWakeWord / David Scripka and identify the
   CC BY-NC-SA 4.0 license.
2. **NonCommercial.** Do not use or redistribute the pretrained models for
   commercial purposes without a separate grant from the rights holder.
3. **ShareAlike.** If a model is adapted and redistributed, the adapted model
   must use the same CC BY-NC-SA 4.0 license.

The MIT license on PROJECT STARK does not relicense these model files.

## python-kasa and zeroconf

Inherited smart-home controls remain disabled by feature flag. The public
packaged runtime excludes `python-kasa`. `backend/kasa_agent.py` imports that
library only when it is present, so startup and the rest of the application
continue without it.

`zeroconf` remains bundled because local printer discovery uses it.

Because the packaged installer redistributes `zeroconf`:

- The LGPL license text is included.
- The library is unmodified.
- Corresponding source is identified in [third_party/SOURCE_OFFER.md](third_party/SOURCE_OFFER.md).
- Recipients may replace or relink the LGPL `zeroconf` library in the bundled
  runtime.

`python-kasa` is GPL-3.0-or-later. It is not redistributed in the public
installer, so the packaged application does not create a GPL combined-work
question for that library.

## Remaining packaging-tool security advisories

These advisories apply to local Electron packaging tools installed by
`npm install`. They are not runtime dependencies of the JARVIS application.
`npm audit --omit=dev` reports no runtime npm vulnerabilities.

Compatible updates already applied in this snapshot:

- `electron-builder` `26.0.12` → `26.18.1`
- `tar` `6.2.1` → `7.5.24`
- `builder-util-runtime` `9.3.1` → `9.7.0`

After those updates, `npm audit` still reports 8 packaging-tool advisories:
7 moderate and 1 high. The earlier critical `tar` 6.2.1 finding is gone.

| Package | Severity | Why it remains |
|---------|----------|----------------|
| `tar` `7.5.24` | high | Remaining node-tar advisories are fixed in `tar` 8. `electron-builder` 26 still depends on `tar` 7. `tar` 7.5.24 is the latest 7.x release. |
| `minimatch` | moderate | Transitive packaging dependency. A full clear currently requires a breaking packaging change or an override. |
| `semver` | moderate | Nested under `app-builder-lib`. The nested `7.7.4` copy is older than the patched `7.8.6` already present elsewhere. |
| `@electron/universal`, `app-builder-lib`, `dmg-builder`, `electron-builder`, `electron-builder-squirrel-windows` | moderate | These packaging packages inherit the remaining `minimatch` / `semver` findings. |

`npm audit fix` currently changes no packages. `npm audit fix --force` is not
used. It would install a breaking `electron-builder` change. The suggested
audit downgrade to `electron-builder` 25.1.0 is also rejected. `electron-builder`
27 is still a pre-release. A `tar` 8 override is deferred because `tar` 8
changes extraction APIs used by native rebuild tools.

These remaining advisories affect archive extraction and packaging on the
build machine. They do not change the MIT license, the runtime approval
gates, or the decision to keep application builds and DMG files out of Git.

## Runtime Python advisory

`pip-audit` reports one advisory in the bundled runtime:

- `pillow` `13.0.0`: CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9. The fix is Pillow
  `13.1.0`, which is not yet published. PROJECT STARK uses Pillow for image
  conversion and does not call `ImageMath` divide or modulo. No compatible
  patched release is available to install.

## Not included

This source snapshot does not contain `node_modules`, a bundled Python runtime,
compiled helpers, `JARVIS Beta.app`, DMG files, owner credentials, memory databases,
transcripts, browser profiles, or face-enrollment photographs.

The separate packaged installer `JARVIS-v1.0.0-beta.1-macOS-arm64.dmg` does
bundle the Python runtime and compiled helpers. It does not bundle the
openWakeWord pretrained model files or `python-kasa`. That installer is a
release asset and is not stored in Git.

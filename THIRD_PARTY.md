# Third-party software and models

PROJECT STARK is MIT-licensed. The original A.D.A V2 copyright remains
Copyright (c) 2025 Nazir Louis. See [LICENSE](LICENSE).

This file records redistribution terms for bundled assets and for runtime
dependencies that are installed separately.

## Bundled in this repository

| Asset | Origin | License | Redistribution notes |
|-------|--------|---------|----------------------|
| `public/hand_landmarker.task` | Google MediaPipe Hand Landmarker | Apache License 2.0 | Unmodified model bundle. License copy: `third_party/mediapipe/LICENSE`. Notice: `third_party/mediapipe/NOTICE`. |
| `backend/face_landmarker.task` | Google MediaPipe Face Landmarker float16/1 | Apache License 2.0 | Unmodified model bundle. Same MediaPipe license and notice files. |
| `build/icon.png`, `build/icon.icns` | PROJECT STARK application icon | Same MIT license as this repository | Original PROJECT STARK artwork created for this application. |
| `docs/screenshots/*.png` | Packaged-app captures | Same MIT license as this repository | Sanitized documentation images. |

Apache 2.0 redistribution requires giving recipients a copy of the license and
retaining attribution notices. Those files are included.

## Installed at runtime, not stored in this repository

| Component | How it is obtained | License |
|-----------|--------------------|---------|
| `@mediapipe/tasks-vision` and other npm packages | `npm install` | See each package. MediaPipe Tasks Vision is Apache 2.0. |
| Python packages in `requirements.txt` | `pip install -r requirements.txt` | See each package. |
| openWakeWord 0.6.0 code | `pip install openwakeword==0.6.0` | Apache License 2.0. License copy: `third_party/openwakeword/LICENSE`. |
| openWakeWord pretrained models, including Hey Jarvis | Downloaded or installed with the openWakeWord package | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International. These model files are not committed here. See the Hey Jarvis section below. |
| ONNX Runtime | Installed with the Python dependencies | MIT License |
| Google Gemini API | User-supplied API key | Google API terms. No Gemini model weights are bundled. |

## Hey Jarvis wake-word model

The Hey Jarvis model is a separate work from the openWakeWord source code.

- openWakeWord **code** is Apache License 2.0.
- The official pretrained **Hey Jarvis** model, including `hey_jarvis_v0.1.onnx`
  and `hey_jarvis_v0.1.tflite`, is licensed under
  [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-nc-sa/4.0/).
- This repository does **not** bundle, vendor, or commit those model files.
  `pip install openwakeword==0.6.0` installs them later on the user's machine.
- The application loads the model by name at runtime from the installed
  openWakeWord package. See `backend/wake_word.py`.

Anyone who later redistributes a packaged application that includes the
pretrained model must follow CC BY-NC-SA 4.0 separately from this project's MIT
license:

1. **Attribution.** Credit openWakeWord / David Scripka and identify the
   CC BY-NC-SA 4.0 license.
2. **NonCommercial.** Do not use or redistribute the pretrained model for
   commercial purposes without a separate grant from the rights holder.
3. **ShareAlike.** If the model is adapted and redistributed, the adapted model
   must use the same CC BY-NC-SA 4.0 license.

The MIT license on PROJECT STARK does not relicense the Hey Jarvis model.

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
| `tar` `7.5.24` | high | Remaining node-tar advisories are fixed in `tar` 8. `electron-builder` 26 still depends on `tar` 7. |
| `minimatch` | moderate | Transitive packaging dependency. A full clear currently requires a breaking packaging change or an override. |
| `semver` | moderate | Nested under `app-builder-lib`. |
| `@electron/universal`, `app-builder-lib`, `dmg-builder`, `electron-builder`, `electron-builder-squirrel-windows` | moderate | These packaging packages inherit the remaining `minimatch` / `semver` findings. |

`npm audit fix --force` is not used. It would install a breaking
`electron-builder` change. `electron-builder` 27 is still a pre-release.
A `tar` 8 override is also deferred because `tar` 8 changes extraction APIs
used by native rebuild tools.

These remaining advisories affect archive extraction and packaging on the
build machine. They do not change the MIT license, the runtime approval
gates, or the decision to keep application builds and DMG files out of Git.

## Not included

This snapshot does not contain `node_modules`, a bundled Python runtime,
compiled helpers, `JARVIS.app`, DMG files, owner credentials, memory databases,
transcripts, browser profiles, or face-enrollment photographs.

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
| openWakeWord pretrained models, including Hey Jarvis | Downloaded or installed with the openWakeWord package | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International. These model files are not committed here. |
| ONNX Runtime | Installed with the Python dependencies | MIT License |
| Google Gemini API | User-supplied API key | Google API terms. No Gemini model weights are bundled. |

The Hey Jarvis wake-word model is **not** Apache 2.0. openWakeWord documents
that its included pretrained models are CC BY-NC-SA 4.0 because of training-data
restrictions. A public source release may depend on that package, but this
repository does not relicense or redistribute those model files.

## Not included

This snapshot does not contain `node_modules`, a bundled Python runtime,
compiled helpers, `JARVIS.app`, DMG files, owner credentials, memory databases,
transcripts, browser profiles, or face-enrollment photographs.

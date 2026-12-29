# PROJECT STARK — J.A.R.V.I.S.

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python)
![React](https://img.shields.io/badge/React-18.2-61DAFB?logo=react)
![Electron](https://img.shields.io/badge/Electron-45-47848F?logo=electron)
![Gemini](https://img.shields.io/badge/Google%20Gemini-Native%20Audio-4285F4?logo=google)
![License](https://img.shields.io/badge/License-MIT-green)

**Project Developer: Subhan Mammadov**  
Computer Science Student | George Mason University

PROJECT STARK was designed, extended, integrated, and tested by Subhan Mammadov using AI-assisted development tools, building upon the original A.D.A V2 foundation by Nazir Louis.

> **J.A.R.V.I.S.** = **J**ust **A** **R**ather **V**ery **I**ntelligent **S**ystem

PROJECT STARK is a local desktop assistant for macOS. It combines Gemini Live native audio, camera and screen understanding, approval-gated computer control, an Engineering Lab, and a standalone Apple Silicon application.

## Promotional film

https://github.com/user-attachments/assets/d60829e7-2943-4099-ae99-5b09c0efb62c

<p align="center">
  <a href="https://github.com/mammadovsubhan97-ui/PROJECT-STARK/releases/download/v1.0.0-beta.1/JARVIS-PROJECT-STARK-web.mp4">
    <img src="docs/promo/JARVIS-PROJECT-STARK-thumbnail.png" alt="PROJECT STARK — J.A.R.V.I.S. promotional film thumbnail" width="100%" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/mammadovsubhan97-ui/PROJECT-STARK/releases/download/v1.0.0-beta.1/JARVIS-PROJECT-STARK-web.mp4">Download the 1080p 60 FPS film</a>
  · JARVIS Beta v1.0.0-beta.1
</p>

PROJECT STARK — J.A.R.V.I.S. is a local desktop assistant for Apple Silicon Macs. The film shows the current public beta: Gemini Live voice conversation, one-shot camera and screen understanding after Allow, approval-gated computer control, Coding Lab, the Engineering Lab, and local control of memory and permissions.

| Area | What the current beta does |
|------|----------------------------|
| **Voice** | Gemini Live conversation with the Erinome voice, spoken interruption, optional local “Hey Jarvis” wake word, and macOS Echo Cancellation |
| **Vision** | One camera frame or one screen frame per request, only after a separate Allow |
| **Computer control** | Open applications, public websites, approved folders, and allowlisted documents after CTRL; pointer actions need INPUT |
| **Coding Lab** | Read-only project inspection, proposed edits, sandboxed runs, debugging, and tests |
| **Engineering Lab** | Trusted millimetre CAD, measured solids, version history, STL export, and an optional Engineering Display |
| **Privacy** | Sensitive grants default to Deny. Memory, keys, and settings stay on this Mac. Speech, and content used in an answer, is sent to the Gemini API |

This is a beta. The packaged app is ad-hoc signed and not notarized. The “Hey Jarvis” wake word needs model files you add yourself. Blender control is not included in the v1.0.0-beta.1 installer.

The film uses simulated sequences. The Engineering Lab in the current beta builds simple solids such as boxes, cylinders, holes, cutouts, and phone stands. Gears and multi-part assemblies are not in the current beta; the exploded gearbox in the film is labeled as a concept. The J.A.R.V.I.S. voice in the film is a stand-in. The application itself uses Gemini’s Erinome voice.

The film is based on A.D.A V2 by Nazir Louis (MIT).

## Download

### [Download JARVIS Beta for macOS](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/releases/download/v1.0.0-beta.1/JARVIS-v1.0.0-beta.1-macOS-arm64.dmg)

**v1.0.0-beta.1** · Apple Silicon · macOS 15 or later · 638 MB · [Release notes](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/releases/tag/v1.0.0-beta.1)

1. Open the DMG and drag **JARVIS Beta** to Applications.
2. Open it once. macOS blocks it, because this beta is not notarized by Apple.
3. Go to System Settings > Privacy & Security and choose **Open Anyway**.
4. Enter your own [Gemini API key](https://aistudio.google.com/app/apikey) when asked.

You do not need Python, Conda, or Node.js. Do not disable Gatekeeper or SIP.

> **This is a beta.** The app has only an ad-hoc signature, so macOS cannot confirm who made it. Check the SHA-256 before opening it:
>
> `98c70222c9733c3c701afcd048aaf1093de2d0a187db5a7c676d8338a634d1f5`
>
> The "Hey Jarvis" wake word needs model files you add yourself, and Blender control does not work in this build. See the [known limitations and security advisories](docs/RELEASE-v1.0.0-beta.1.md#known-limitations).

---

This repository is a modified and extended version of [A.D.A V2](https://github.com/nazirlouis/ada_v2) by Nazir Louis. The original MIT copyright notice is preserved in [LICENSE](LICENSE). See [CONTRIBUTIONS.md](CONTRIBUTIONS.md) for the inherited foundation and the later PROJECT STARK work. Bundled models, runtime dependencies, and remaining packaging-tool advisories are listed in [THIRD_PARTY.md](THIRD_PARTY.md).

This tree is a clean publication snapshot. It does not include the private development Git history.

Development of PROJECT STARK was AI-assisted. Design decisions, physical tests, permission grants, and publication approval remain with the owner.

---

## Overview

J.A.R.V.I.S. runs as an Electron application with a React HUD and a local FastAPI / Socket.IO backend. Voice uses Google Gemini Live (`models/gemini-2.5-flash-native-audio-preview-12-2025`) and the Erinome voice. On macOS, Echo Cancellation is the preferred audio mode for the built-in microphone and speakers.

Sensitive actions stay behind explicit grants. Camera, screen capture, computer control, pointer input, Coding Lab, Blender, and printer access default to Deny. The assistant cannot approve its own writes, prints, or permission changes.

The packaged application is an Apple Silicon build with an ad-hoc signature. It is not notarized. Owner settings, memory, credentials, and projects live in `~/Library/Application Support/JARVIS Beta` and are not part of this repository.

The public beta is named **JARVIS Beta**. It has its own bundle identifier, data folder, browser profiles, keychain item, and local port, and it never imports data from another J.A.R.V.I.S. build.

---

## Screenshots

These images were captured from the packaged application. They contain no API keys, transcripts of private conversations, printer credentials, or personal memory.

![J.A.R.V.I.S. HUD in standby](docs/screenshots/hud.png)

![STARK Engineering Display showing a saved phone-stand model](docs/screenshots/engineering-display.png)

---

## Main features

| Area | What it does |
|------|----------------|
| **Voice** | Low-latency Gemini Live conversation, spoken interruption, optional local “Hey Jarvis” wake word, and macOS Echo Cancellation |
| **Memory** | Local SQLite memory with spoken recall of approved memories |
| **Vision** | One-shot camera and screen understanding after a separate Allow |
| **Computer control** | Open applications, public websites, approved folders, and allowlisted documents after CTRL; pointer actions need INPUT |
| **Browser intelligence** | Isolated Chrome session with public and authorized profiles, research citations, and workflow cancellation |
| **Engineering Lab** | Trusted millimetre CAD, measured solids, version history, STL export, and an optional independent Engineering Display |
| **Blender** | Trusted local add-on for mesh creation, materials, save, and STL export after BLEND. Works from a development setup only; the v1.0.0-beta.1 installer does not include the add-on |
| **3D printing** | Offline Bambu Studio slicing for a P2S, read-only LAN status, and Bambu Connect handoff after PRINT and a separate start approval |
| **Coding Lab** | Read-only project inspection, proposed edits, sandboxed runs, debugging, tests, and bounded development plans |
| **Interface** | Dark cyan HUD, living core, movable panels, camera-gated internal gestures, and optional workstation mode |
| **Standalone app** | Ad-hoc signed `JARVIS Beta.app` and DMG with a bundled Python runtime and loopback backend |

Inherited A.D.A V2 capabilities that remain in the tree but are disabled or unused for live control include face authentication, the legacy Playwright web agent, Kasa smart-home control, and OctoPrint / Moonraker printer tools.

---

## Technology stack

- **Desktop:** Electron 45, React 18, Vite, Tailwind CSS, Three.js
- **Backend:** Python 3.11, FastAPI, Socket.IO
- **Voice and audio:** Google Gemini Live native audio, PyAudio, native macOS Voice Processing helper
- **Wake word:** openWakeWord 0.6.0 and ONNX Runtime, scored locally
- **Vision and gestures:** MediaPipe Hand Landmarker, OpenCV, mss
- **CAD:** build123d, trusted local builders, STL viewer
- **Browser:** Google Chrome with Playwright, isolated profiles, Chromium sandbox enabled
- **Printing:** Bambu Studio CLI, Bambu Connect, read-only LAN status
- **Memory:** SQLite on this Mac
- **Packaging:** electron-builder, bundled conda runtime

---

## System architecture

```mermaid
graph TB
    subgraph Desktop ["Electron + React HUD"]
        UI[HUD, panels, Engineering Display]
        GESTURE[Camera-gated gestures]
        SOCKET_C[Socket.IO client]
    end

    subgraph Local ["Local backend on 127.0.0.1"]
        SERVER[server.py]
        ADA[ada.py Gemini Live]
        AUDIO[Echo Cancellation helper]
        MEM[SQLite memory]
        LAB[Engineering Lab]
        CODE[Coding Lab sandbox]
        BROWSER[Isolated Chrome]
        PRINT[Bambu Studio / Connect]
    end

    UI --> SOCKET_C
    SOCKET_C <--> SERVER
    SERVER --> ADA
    ADA --> AUDIO
    ADA --> MEM
    ADA --> LAB
    ADA --> CODE
    ADA --> BROWSER
    ADA --> PRINT
```

The renderer talks only to the local backend. The packaged app authenticates that loopback session. Gemini receives tool requests; trusted local code decides whether a grant, confirmation, or sandbox is required.

---

## Installation

### Packaged application requirements

- A Mac with Apple Silicon and macOS 15 or later
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey)
- Optional: Google Chrome, Bambu Studio, Bambu Connect

The packaged application does not require Terminal, Conda, Python, or Node.js.

### Development requirements

- macOS on Apple Silicon for the packaged app and Echo Cancellation
- Python 3.11
- Node.js 18+ and npm
- PortAudio (`brew install portaudio`)
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey)
- Optional: Google Chrome, Blender, Bambu Studio, Bambu Connect

### Development setup

```bash
git clone <this-repository-url>
cd PROJECT-STARK

conda create -n jarvis python=3.11 -y
conda activate jarvis
pip install -r requirements.txt
playwright install chromium

npm install
cp .env.example .env
```

Edit `.env` and set `GEMINI_API_KEY`. Never commit `.env`.

Copy `backend/settings.example.json` to `backend/settings.json` if you want a local settings file. The real settings file is gitignored.

The assistant uses generic owner-name defaults. Set `JARVIS_OWNER_NAME` and `JARVIS_OWNER_GIVEN_NAME` if you want different spoken names.

### Run the development app

```bash
conda activate jarvis
npm run dev
```

That starts Vite and Electron. Electron starts `backend/server.py`. Quit Electron completely after a backend or main-process change.

### Packaged local build

```bash
npm run pack:mac
```

The application is `release/dist/mac-arm64/JARVIS Beta.app`. The DMG is `release/dist/JARVIS-v1.0.0-beta.1-macOS-arm64.dmg`. It has only an ad-hoc signature and is not notarized. Signing options are in [docs/SIGNING-v1.0.0-beta.1.md](docs/SIGNING-v1.0.0-beta.1.md).

Do not commit `release/`, `dist/`, `node_modules/`, or the bundled Python runtime.

---

## Configuration

| Item | Location | Notes |
|------|----------|--------|
| Gemini API key | `.env` in development, or the first-launch prompt in the packaged app | Never commit the key |
| Owner names | `JARVIS_OWNER_NAME`, `JARVIS_OWNER_GIVEN_NAME`, or `backend/personality.py` | Generic defaults: `the owner` and `Owner` |
| Local settings | `backend/settings.json` | Gitignored; example file is tracked |
| Folder aliases | `backend/folder_aliases.json` | Gitignored |
| Printer LAN credentials | `backend/printer_credentials.json` | Gitignored, mode 0600 |
| Memory database | `backend/memory/` | Gitignored |
| Packaged browser profiles and backups | `~/Library/Caches/JARVIS Beta` | Created when first needed |
| Packaged owner data | `~/Library/Application Support/JARVIS Beta` | Created on first packaged launch |

Wake word STANDBY starts off and is not saved. Headphones and AirPods stay on Standard Audio when that mode is chosen. Echo Cancellation uses the built-in microphone and speakers.

---

## Security and privacy

- API keys, printer credentials, memory, transcripts, screenshots, and browser profiles are stored on this Mac and are gitignored. Speech, and any image, memory, or project content used in an answer, is sent to the Gemini API.
- The packaged backend listens on loopback only and requires launch authentication.
- Camera and screen capture happen only after an in-app Allow, and only as one frame per request.
- Computer control, pointer input, Coding Lab, Blender, and printing each need their own grant, default Deny.
- CODE is read-only. CODE WRITE and RUN need exact approval. Programs run only inside `sandbox-exec` and cannot modify the installed application.
- Isolated Chrome does not use the owner’s Chrome profile. Password, purchase, download, and login actions stay blocked unless separately approved.
- A print starts only after PRINT, a prepared job, Bambu Connect handoff, and a separate final approval. Developer Mode is not required and is not enabled by this project.
- Internal gestures cannot approve a write, start a print, finish a login, or grant a permission.
- Face authentication from A.D.A V2 is present in the tree and is disabled.

Do not publish `.env`, `backend/.env`, `backend/settings.json`, printer credentials, memory databases, `projects/`, diagnostic captures, or packaged owner data.

---

## Testing

Safe local checks, with no hardware and no network:

```bash
node --test electron/bambu_connect_policy.test.js electron/screen_choice.test.js electron/launch_policy.test.js electron/input_policy.test.js electron/chrome_browser.test.js electron/visual_target.test.js electron/calculator_input.test.js electron/app_focus.test.js electron/runtime_paths.test.js electron/app_data.test.js electron/csp_packaged.test.js electron/beta_identity.test.js electron/workstation.test.js src/transcript_links.test.mjs src/hud/panelLayout.test.mjs src/hud/workspace.test.mjs src/hud/coreState.test.mjs src/hud/viewportLayout.test.mjs src/gestures/calibration.test.mjs src/gestures/engine.test.mjs src/workstation/hardware.test.mjs
PYTHONPATH=backend python -m pytest tests/test_screen_safe.py -q
PYTHONPATH=backend python -m unittest tests.test_api_key tests.test_audio_turn tests.test_path_guard tests.test_runner tests.test_security_policy tests.test_memory_db tests.test_voice_processing tests.test_vision_session tests.test_screen_session tests.test_launch tests.test_system tests.test_internet tests.test_latency tests.test_wake_word tests.test_kasa_optional tests.test_input_control tests.test_pointer_grant tests.test_visual_ocr tests.test_visual_target tests.test_visual_workflow tests.test_python_workspace tests.test_cad_lab tests.test_cad_agent tests.test_blender tests.test_model_export tests.test_print_agent tests.test_bambu_lan tests.test_print_job tests.test_bambu_tunnel tests.test_bambu_connect tests.test_live_session tests.test_calculator_input tests.test_app_focus tests.test_browser_intelligence tests.test_internet_research tests.test_website_integrations tests.test_browser_workflows tests.test_browser_stabilization tests.test_project_intelligence tests.test_code_generation tests.test_code_execution tests.test_code_debug tests.test_code_testing tests.test_code_dev tests.test_code_stabilize tests.test_app_paths tests.test_hardware_control -q
```

Use the project Python 3.11 environment for those commands. Tests that need a local coding fixture, a saved Engineering Lab model, or previously sliced print jobs skip when those local files are absent.

Live Gemini, camera, printer, browser, and hardware tests are not part of that safe suite. The owner has separately verified packaged launch, Echo Cancellation, workstation mode, and the Engineering Display on this Mac.

---

## Development roadmap

Completed software work includes voice, memory, vision, screen understanding, approval-gated computer control, browser intelligence, Engineering Lab, Blender, Bambu print preparation, Coding Lab, the futuristic HUD, the standalone macOS app, workstation mode, and the Gemini Live playback repair.

Intentionally not started or still pending:

- Phase 16 Offline AI, skipped by the owner
- Physical holographic display and physical controller hardware
- Developer ID signing and notarization
- Calculator focus, overlap, and display-verification repairs from earlier work
- Additional website integrations and Git writes from the coding workspace

---

## Original project attribution

A.D.A V2 was created by **Nazir Louis**:

- Repository: [https://github.com/nazirlouis/ada_v2](https://github.com/nazirlouis/ada_v2)
- Author: Nazir Louis
- License: MIT License, Copyright (c) 2025 Nazir Louis

The MIT License permits use, modification, publication, and redistribution, provided the copyright notice and permission notice are included in all copies or substantial portions of the software. Those notices remain in [LICENSE](LICENSE).

PROJECT STARK keeps that license. Later work does not remove Nazir Louis’s copyright.

---

## AI-assisted development

PROJECT STARK was developed with AI coding assistance. The assistant inspected logs, proposed and edited code, ran local tests, and drafted documentation. The owner set the requirements, granted hardware and permission tests, and decides whether this repository is published.

Generated or assisted code was checked against the local safe suite and, where noted, against packaged-app runs on this Mac. AI assistance does not replace the MIT attribution, the approval gates, or the owner’s review.

---

## License

This project is licensed under the **MIT License**. See [LICENSE](LICENSE).

Original work: Copyright (c) 2025 Nazir Louis.

---

## Acknowledgments

- **[Nazir Louis](https://github.com/nazirlouis)** — A.D.A V2 foundation
- **[Google Gemini](https://deepmind.google/technologies/gemini/)** — Native Audio API
- **[build123d](https://github.com/gumyr/build123d)** — Parametric CAD
- **[MediaPipe](https://developers.google.com/mediapipe)** — Hand tracking
- **[Playwright](https://playwright.dev/)** — Isolated browser sessions
- **[openWakeWord](https://github.com/dscripka/openWakeWord)** — Local wake word. Code is Apache 2.0. The pretrained Hey Jarvis model is CC BY-NC-SA 4.0, is not stored in this source repository, and is not redistributed in the packaged beta. Wake-word detection stays optional. Normal voice conversation does not need those model files. See [THIRD_PARTY.md](THIRD_PARTY.md).

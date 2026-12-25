# Contributions

This file records the original A.D.A V2 foundation and the later PROJECT STARK work. It is not a Git commit log.

This publication snapshot starts a new Git history. It does not import the private development history.

## Original foundation

PROJECT STARK began from **A.D.A V2 (Advanced Design Assistant)** by **Nazir Louis**.

- Original repository: [https://github.com/nazirlouis/ada_v2](https://github.com/nazirlouis/ada_v2)
- Original author: Nazir Louis
- Original license: MIT License, Copyright (c) 2025 Nazir Louis
- Local upstream remote: `origin` → `https://github.com/nazirlouis/ada_v2.git`

The MIT License allows modification, publication, and redistribution when the copyright notice and permission notice are kept. Those notices remain in `LICENSE`.

### Inherited from A.D.A V2

These parts came from the original project and remain in the tree, even where later work changed or disabled them:

- Electron + React desktop shell and Socket.IO connection to a Python backend
- Gemini Live native-audio conversation loop
- MediaPipe hand tracking and the original gesture vocabulary
- MediaPipe face authentication and `reference.jpg` enrollment flow
- build123d CAD generation and STL viewing
- Playwright browser agent
- TP-Link Kasa smart-home helpers
- OctoPrint / Moonraker printer discovery and slicing helpers
- File-based project memory
- FastAPI server, tool declarations, and the original settings model

## PROJECT STARK work

The later work kept the MIT license and the original copyright notice, then changed the product into a local macOS assistant named J.A.R.V.I.S.

### Modified inherited functionality

| Area | Original behaviour | PROJECT STARK change |
|------|--------------------|----------------------|
| Voice | Gemini native audio conversation | Erinome voice, latency work, spoken interruption, ordered playback buffering, macOS Echo Cancellation |
| CAD | Model-written build123d Python | Trusted millimetre builders, measurement checks, version history; model Python execution stays disabled |
| Memory | File-based JSON memory | Local SQLite memory with approval and spoken recall |
| Browser | Legacy Playwright web agent | Isolated Chrome profiles, sandbox kept on, legacy `run_web_agent` refused |
| Printing | OrcaSlicer + Moonraker / OctoPrint | Offline Bambu Studio P2S slicing, read-only LAN status, Bambu Connect handoff |
| Gestures | Window dragging “Minority Report” controls | Camera-gated internal HUD gestures that cannot grant approvals |
| Settings and tools | Optional confirmations | Default-Deny grants for camera, screen, control, input, code, Blender, and printing |
| Face authentication | Local biometric lock | Code remains; feature flag stays off |

### Newly developed functionality

These capabilities were added for PROJECT STARK and were not part of the original A.D.A V2 application:

- Local “Hey Jarvis” wake word with on-device scoring
- One-shot camera vision and screen understanding
- Approval-gated application, website, folder, and document launching
- Pointer, click, and typing control with target preview
- Isolated browser research, website integrations, and cancellable workflows
- STARK Engineering Lab and optional independent Engineering Display
- Trusted Blender bridge
- Coding Lab: inspection, proposed edits, sandboxed execution, debugging, tests, and bounded development plans
- Futuristic HUD, living core, movable panels, and workstation mode
- Standalone unsigned `JARVIS Beta.app` with bundled runtime, Keychain-backed Gemini key, and Application Support owner data
- Native macOS Voice Processing helper and Echo Cancellation startup repair
- Gemini Live playback repair: ordered chunks, 32-second native ring, adaptive lead, mute-safe helper

## What this repository does not contain

Owner API keys, printer credentials, memory databases, conversation transcripts, browser profiles, face photographs, packaged builds, and `node_modules` stay off Git. See `.gitignore`.

Public defaults replace personal owner names and machine-specific display aliases. Bundled MediaPipe models, runtime dependency licenses, and remaining packaging-tool advisories are listed in [THIRD_PARTY.md](THIRD_PARTY.md). The pretrained Hey Jarvis model is not committed; its CC BY-NC-SA 4.0 terms are documented there.

## AI-assisted development

PROJECT STARK implementation, tests, and documentation were produced with AI coding assistance under the owner’s direction. The owner remains responsible for publication, hardware tests, and permission grants.

## License

MIT License. Original copyright: Copyright (c) 2025 Nazir Louis. See [LICENSE](LICENSE).

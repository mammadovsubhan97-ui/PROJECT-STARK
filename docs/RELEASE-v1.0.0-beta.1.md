# JARVIS Beta v1.0.0-beta.1

The first public beta of PROJECT STARK — J.A.R.V.I.S., a voice-driven desktop assistant for Apple Silicon Macs.

Developed by **Subhan Mammadov** with AI-assisted development tools, building on [A.D.A V2](https://github.com/nazirlouis/ada_v2) by **Nazir Louis** (MIT License).

**This is a pre-release.** It has been tested on one Mac, including downloading it from GitHub and opening it through macOS Privacy & Security. It has not been tested on a second Mac.

## Requirements

- A Mac with Apple Silicon. Intel Macs are not supported.
- macOS 15 or later. Bundled components are built for macOS 15, even though the app's own metadata says 13. Tested on macOS 15.5 only.
- **Your own Gemini API key** from [Google AI Studio](https://aistudio.google.com/app/apikey). No key is included. Google's terms, limits, and charges apply to your key.
- An internet connection for conversation.

Optional: Google Chrome for browser research, Bambu Studio and Bambu Connect for printing, and a second display for the Engineering Display.

## Install

1. Download `JARVIS-v1.0.0-beta.1-macOS-arm64.dmg` (638,050,964 bytes) and `SHA256SUMS` into the same folder.
2. Check the download in Terminal, from that folder:

   ```bash
   shasum -a 256 -c SHA256SUMS
   ```

   It should print `JARVIS-v1.0.0-beta.1-macOS-arm64.dmg: OK`. The expected SHA-256 is:

   ```text
   98c70222c9733c3c701afcd048aaf1093de2d0a187db5a7c676d8338a634d1f5
   ```

3. Open the DMG and drag **JARVIS Beta** to Applications.
4. Open **JARVIS Beta**. macOS blocks the first open.
5. Go to System Settings > Privacy & Security and choose **Open Anyway**.
6. Enter your Gemini API key in the setup window.
7. Allow the microphone, camera, screen recording, or Accessibility only when you want the feature that needs it.

Python, Conda, and Node.js are not required.

**Signing.** This beta has only an ad-hoc signature. It is not signed with an Apple Developer ID and Apple has not notarized it, so macOS cannot confirm who made it. Do not disable Gatekeeper or SIP to run it. After an update, macOS may ask for permissions and keychain access again.

**Your data** stays in `~/Library/Application Support/JARVIS Beta` and `~/Library/Caches/JARVIS Beta`. What you say, and any image, memory, or project content JARVIS uses to answer, is sent to the Gemini API under your key.

## What's included

- Gemini Live voice conversation with the Erinome voice, spoken interruption, and macOS Echo Cancellation
- Persistent local memory
- One-shot camera and screen understanding, after you allow each
- Approval-gated computer control, browser research, and workflows
- Engineering Lab: CAD models, measurements, version history, and STL export
- Engineering Display, which opens only when you ask for it or create a new model with workstation mode on
- Bambu print preparation. A print never starts without a separate final approval.
- Coding Lab with sandboxed runs, tests, and debugging
- Hand gestures inside the app

## Known limitations

- **"Hey Jarvis" wake word: optional, and off until you add its models.** They are licensed CC BY-NC-SA 4.0 (non-commercial) and are not included. Get `hey_jarvis_v0.1.onnx`, `embedding_model.onnx`, and `melspectrogram.onnx` from [openWakeWord](https://github.com/dscripka/openWakeWord) and put them in `~/Library/Application Support/JARVIS Beta/wakeword-models/`. Everything else works without them.
- **Blender control does not work in this installer.** The add-on it needs was left out of the package. It is in the source repository, for development setups.
- **On-device window list and screen text reader do not start.** Calculator result checks and local text targeting are unavailable. Pointer actions rely on macOS Accessibility and the window screenshot you approve.
- Opening a new Python file in Thonny is unavailable.
- Kasa smart-home support is not included, and face authentication is disabled.
- There is no offline AI mode, system-wide gesture control, or support for physical workstation controls.
- There are no automatic updates.

## Security advisories

Checked December 25, 2026.

- **Pillow 13.0.0, in the app:** CVE-2026-137940. The fix, Pillow 13.1.0, is not published yet. JARVIS does not call the affected `ImageMath` divide and modulo operations.
- **Electron 45.7.0, in the app:** versions 45.8.0 to 45.8.2 are available and carry newer Chromium and Node.js versions with upstream fixes. This beta does not have them.
- **Build tools, not in the app:** `npm audit` reports 8 advisories in the packaging tools (1 high, 7 moderate). It reports none in the runtime npm packages. Details are in [THIRD_PARTY.md](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/THIRD_PARTY.md).

## Testing status

| Check | Status |
|-------|--------|
| Automated safe test suite | Passed: 56 Node and 345 Python tests, 6 skipped |
| Installer checksum, disk image, and ad-hoc signature | Verified |
| Initial manual test by the developer, macOS 15.5 | Passed |
| Full [manual checklist](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/docs/MANUAL_TESTING-v1.0.0-beta.1.md) | Not recorded item by item |
| Downloaded from GitHub on the developer's Mac: SHA-256 check, approval in Privacy & Security, and main dashboard launch | Passed |
| Installing on a second Mac | **Not tested** |
| macOS versions other than 15.5 | **Not tested** |

## Licenses

PROJECT STARK is released under the [MIT License](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/LICENSE), Copyright (c) 2025 Nazir Louis. The inherited foundation and later work are described in [CONTRIBUTIONS.md](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/CONTRIBUTIONS.md).

The installer also contains third-party software under its own licenses, including Electron and Chromium, MediaPipe models (Apache 2.0), openWakeWord code (Apache 2.0), and the LGPL libraries zeroconf, FFmpeg, and Open CASCADE Technology. See [THIRD_PARTY.md](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/THIRD_PARTY.md) and the [source offer](https://github.com/mammadovsubhan97-ui/PROJECT-STARK/blob/v1.0.0-beta.1/third_party/SOURCE_OFFER.md). The license texts are inside the app.

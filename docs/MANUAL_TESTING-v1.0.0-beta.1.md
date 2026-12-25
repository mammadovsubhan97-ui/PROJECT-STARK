# Manual testing procedure for v1.0.0-beta.1

JARVIS Beta is a separate application. It can be installed beside another
J.A.R.V.I.S. build and does not read or import that build's data.

| Item | JARVIS Beta uses |
|------|------------------|
| Bundle identifier | `com.projectstark.jarvis.beta` |
| Data and Electron profile | `~/Library/Application Support/JARVIS Beta` |
| Browser profiles and backups | `~/Library/Caches/JARVIS Beta` |
| Keychain item | `JARVIS Beta Safe Storage` |
| Accessibility helper | JARVIS Beta Input |
| Local port | 8642 |

## 1. Install and open

1. Open `JARVIS-v1.0.0-beta.1-macOS-arm64.dmg`.
2. Drag **JARVIS Beta** to Applications.
3. Double-click **JARVIS Beta**. The icon has a BETA badge.
4. Enter a separate test Gemini API key in the setup window.

## 2. Checklist

Startup and shutdown

- [ ] Cancelling the setup window stops the app. Entering the key opens the dashboard.
- [ ] macOS does not ask for a keychain item that belongs to another app.
- [ ] The dashboard opens first and the Engineering Display does not open.
- [ ] WORKSTATION opens the Engineering Display.
- [ ] Quit with the Engineering Display open, then reopen. Only the dashboard opens.
- [ ] One click on WORKSTATION opens the Engineering Display again, with the saved model.
- [ ] Asking by voice to show the model in the lab opens the Engineering Display.
- [ ] Closing the Engineering Display, then changing a setting, does not reopen it.

Voice

- [ ] Conversation works with the Erinome voice, with no choppy or missing words.
- [ ] Speaking over J.A.R.V.I.S. interrupts it.
- [ ] Echo Cancellation is active on the built-in microphone and speakers.
- [ ] STANDBY reports that the wake-word models are not installed and stays off.
- [ ] A conversation still works after that message.
- [ ] Stopping the conversation turns the microphone off.

Permissions. Leave each one denied until its step.

- [ ] Camera vision and screen understanding work only after Allow.
- [ ] Computer control works after CTRL and stops when revoked.
- [ ] Browser research opens Chrome with no signed-in accounts.
- [ ] Purchase, login, and download actions need separate approval.

Engineering and coding

- [ ] Engineering Lab creates a simple model and exports STL.
- Blender control is not testable in this build. The installer does not include the add-on.
- [ ] A print job can be prepared. **Do not approve the final start.**
- [ ] Coding Lab needs exact approval for WRITE and RUN.
- [ ] Hand gestures stay inside J.A.R.V.I.S. and cannot approve anything.
- [ ] Fullscreen and workstation mode display correctly.

## 3. Download test

Local builds are not quarantined, so the steps above do not test the first open
of a download. On a second Apple Silicon Mac with macOS 15 or later:

- [ ] Transfer the DMG with AirDrop or a private download, then check its SHA-256.
- [ ] macOS blocks the first open but does not say the app is damaged.
- [ ] **Open Anyway** in System Settings > Privacy & Security opens it.
- [ ] It starts without Python, Conda, or Node.js installed.

## 4. Remove the beta

1. Quit JARVIS Beta and move it to the Trash.
2. Move the two `JARVIS Beta` folders in the table above to the Trash.
3. In Keychain Access, delete only `JARVIS Beta Safe Storage`.
4. Revoke the test Gemini key.

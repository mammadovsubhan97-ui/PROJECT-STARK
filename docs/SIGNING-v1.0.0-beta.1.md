# Code signing and notarization options

This beta is a local Apple Silicon build with an ad-hoc signature. macOS Gatekeeper
blocks the first open. Try to open the app once, then choose **Open Anyway** in
System Settings > Privacy & Security. Do not disable Gatekeeper or SIP.

The ad-hoc signature only keeps the bundle internally valid. Without it, macOS
can report a downloaded copy as damaged. It does not identify the developer.

No Developer ID identity is installed on the current build machine, so signing
and notarization cannot be completed yet.

## Options

### 1. Keep the ad-hoc signed beta

This is the current state. Users can open the app through the steps above. This is acceptable for a private or limited beta, but it
is a weaker public-download experience.

### 2. Developer ID signing only

Requires an Apple Developer Program membership and a **Developer ID
Application** certificate. The app and helpers would be signed, but Gatekeeper
can still warn because the build is not notarized.

### 3. Developer ID signing plus notarization

This is the recommended public macOS option.

Required items:

- Apple Developer Program membership
- Developer ID Application certificate in the login keychain
- Hardened Runtime enabled
- App entitlements for microphone, camera, network, and JIT as already listed
- `notarytool` credentials, either an app-specific password or an App Store Connect API key
- Stapling the notarization ticket to the DMG

`notarytool` is already available on this Mac. The missing pieces are the
Developer ID certificate and notarization credentials.

### 4. Mac App Store distribution

Not recommended for this application. JARVIS uses local helpers, Accessibility,
screen capture, a bundled Python runtime, and approval-gated computer control
that do not fit a standard Mac App Store sandbox.

## What this project will not do

- It will not bypass Gatekeeper, SIP, or notarization.
- It will not present the ad-hoc signature as Developer ID signing or notarization.
- It will not weaken permission or approval safeguards to make signing easier.

## Current status

| Item | Status |
|------|--------|
| Codesigning identities | None installed |
| Current app signature | Ad-hoc, sealed over the whole bundle |
| Hardened Runtime | Off in the current pack |
| Notarization | Not available without Developer ID credentials |
| `notarytool` | Present |

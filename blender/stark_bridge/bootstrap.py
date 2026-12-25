"""Start the trusted STARK bridge inside Blender. This file is not model-written."""

import os
import sys
import time

import bpy

ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ADDON_ROOT not in sys.path:
    sys.path.insert(0, ADDON_ROOT)

import stark_bridge

stark_bridge.register()
if not os.environ.get("STARK_BLENDER_TOKEN"):
    raise SystemExit("STARK_BLENDER_TOKEN is required.")
stark_bridge.start_server()

# Background Blender exits when the startup script returns. Keep the trusted
# bridge alive and run bpy operations on the main thread.
if bpy.app.background:
    while stark_bridge._server:
        stark_bridge._process_inbox()
        time.sleep(0.05)

"""Isolated screen rules. No hardware, network, camera, or Gemini client."""

from feature_flags import SCREEN_CAPTURE_ENABLED
from screen_session import SCREEN_TOOL, ScreenSession, is_screen_stop


def test_screen_capture_flag_stays_off():
    assert SCREEN_CAPTURE_ENABLED is False


def test_unauthorized_capture_is_refused():
    screen = ScreenSession()
    assert screen.begin_capture() == 0
    screen.grant()
    assert screen.begin_capture() > 0


def test_stop_phrase_is_specific_to_the_screen():
    assert is_screen_stop("stop watching my screen")
    assert not is_screen_stop("stop looking")
    assert SCREEN_TOOL["name"] == "analyze_current_screen"

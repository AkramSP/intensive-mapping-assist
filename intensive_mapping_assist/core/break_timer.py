# -*- coding: utf-8 -*-
"""Ergonomic eye-rest break timer with 8 original cute SVG avatars & custom image support."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import random
from typing import Any, Callable, Dict, Optional, Tuple

try:
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
    from qgis.PyQt.QtWidgets import QWidget
except ImportError:  # pragma: no cover
    from PyQt5 import sip  # type: ignore[no-redef]
    from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal  # type: ignore[no-redef]
    from PyQt5.QtWidgets import QWidget  # type: ignore[no-redef]

try:
    from qgis.core import QgsApplication

    _HAS_QGIS_APP = True
except ImportError:  # pragma: no cover
    QgsApplication = None  # type: ignore[assignment]
    _HAS_QGIS_APP = False

LOGGER = logging.getLogger("intensive_mapping_assist.break_timer")

AVATARS_DIR: Path = Path(__file__).resolve().parent.parent / "resources" / "avatars"
DEFAULT_BREAK_MINUTES: int = 30
MIN_BREAK_MINUTES: int = 5
MAX_BREAK_MINUTES: int = 120
DEFAULT_SNOOZE_MINUTES: int = 5
AUTO_SAVE_INTERVAL_SECONDS: int = 20


@dataclass(frozen=True)
class AvatarSpec:
    """Metadata for a bundled original GPL-safe SVG avatar."""

    key: str
    display_name: str
    filename: str
    quips: Tuple[str, ...]
    save_quips: Tuple[str, ...]

    @property
    def svg_path(self) -> Path:
        return AVATARS_DIR / self.filename


AVATAR_CATALOG: Tuple[AvatarSpec, ...] = (
    AvatarSpec(
        key="cat",
        display_name="Glasses Cat",
        filename="cat.svg",
        quips=(
            "Purr-fect timing: gaze 6 m past your monitor for 20 seconds. Those polygons are not running away!",
            "Time to paws the panning! Roll your shoulders and sip your tea before the next feature.",
            "Even sharp cat eyes need a 20-20-6 reset: blink slowly and relax your focus.",
        ),
        save_quips=(
            "Before chasing the next vertex, give Ctrl+S a tiny paw-tap!",
            "A saved project makes for a happy cat nap. Lock in your latest edits now.",
        ),
    ),
    AvatarSpec(
        key="dog",
        display_name="Ergo Pup",
        filename="dog.svg",
        quips=(
            "Good human! Time for a shoulder stretch, a drink break, and a 6 m eye rest.",
            "Paws off the mouse! Shake out your wrists and let your eyes focus across the room.",
            "Fetch a glass of water; your digitizing accuracy loves a hydrated mapper!",
        ),
        save_quips=(
            "Woof! You have unsaved map edits. Fetch a quick save before they wander off!",
            "Good mapper saves often! One click keeps all those hard-earned polygons safe.",
        ),
    ),
    AvatarSpec(
        key="sponge_buddy",
        display_name="Bubbly Sponge",
        filename="sponge_buddy.svg",
        quips=(
            "Ready for a quick bubble break? Stretch your back and sip some water!",
            "Even the happiest square buddy needs to blink away from the screen for 20 seconds.",
            "Soak in a deep breath, roll your neck, and let those tired eyes rest.",
        ),
        save_quips=(
            "I'm ready... to SAVE! Don't let those crispy edits float away.",
            "Quick pit stop! Press Save so your map stays squeaky clean and safe.",
        ),
    ),
    AvatarSpec(
        key="bears_stack",
        display_name="Trio Bears",
        filename="bears_stack.svg",
        quips=(
            "All three bears agree: stand up, stretch tall, and give your eyes a breather!",
            "From bottom bear to top bear, posture check! Uncurl those shoulders right now.",
            "Stacking polygons is fun, but stacking fatigue is not. Take a quick 20-second gaze away.",
        ),
        save_quips=(
            "Team huddle! Three bears say it's time to save your QGIS project.",
            "Don't make the panda cry. Lock in your unsaved edits with one quick click!",
        ),
    ),
    AvatarSpec(
        key="twin_kids",
        display_name="Cheerful Twins",
        filename="twin_kids.svg",
        quips=(
            "Double check-in! Time to rest your eyes for 20 seconds and grab a quick sip.",
            "Two thumbs up for stretching your shoulders and loosening your wrists!",
            "Take a mini pause. The map layers will wait patiently right where you left them.",
        ),
        save_quips=(
            "Hey friend, save first! Future-you will be super grateful.",
            "Double-click your peace of mind and save your project edits right now!",
        ),
    ),
    AvatarSpec(
        key="capybara",
        display_name="Chill Capybara",
        filename="capybara.svg",
        quips=(
            "Okay, pull up to a calm pause. Unclench your jaw, drop your shoulders, exhale.",
            "Balance mode: rest your gaze on something far away while breathing slowly.",
            "No rush. Great cartography comes from calm eyes and relaxed hands.",
        ),
        save_quips=(
            "Inner peace begins with a freshly saved .qgz file.",
            "Stay chill and hit Save now so unexpected crashes can't disturb your vibe.",
        ),
    ),
    AvatarSpec(
        key="red_panda",
        display_name="Red Panda",
        filename="red_panda.svg",
        quips=(
            "Big arms-up stretch! Give your spine and neck a happy little reset.",
            "Look away from the bright screen for 20 seconds; your eyes deserve a fluffy break.",
            "Refill your mug, smile, and come back with laser-sharp mapping focus!",
        ),
        save_quips=(
            "Hold up, tiny paws spotted unsaved changes! Let's save them now.",
            "Keep your streak safe and cozy by saving your latest edits.",
        ),
    ),
    AvatarSpec(
        key="owl",
        display_name="Carto Owl",
        filename="owl.svg",
        quips=(
            "Wise owl advice: even sharp map eyes need 20 seconds gazing at the horizon.",
            "Take off the zoom lens for a moment, roll your wrists, and stretch up tall.",
            "A short pause keeps every contour, vertex, and boundary crisp and accurate.",
        ),
        save_quips=(
            "Hoo saved their project recently? Make sure it's you!",
            "Wisdom of the night cartographer: save early, save often.",
        ),
    ),
)

AVATAR_MAP: Dict[str, AvatarSpec] = {spec.key: spec for spec in AVATAR_CATALOG}
AVATAR_KEYS: Tuple[str, ...] = tuple(spec.key for spec in AVATAR_CATALOG)
VALID_AVATAR_MODES: Tuple[str, ...] = AVATAR_KEYS + ("rotate", "random", "custom")


def _alive(obj: Any) -> bool:
    if obj is None:
        return False
    try:
        if isinstance(obj, sip.simplewrapper):
            return not sip.isdeleted(obj)
        return True
    except Exception:
        return False


def clamp_minutes(value: int, lo: int = MIN_BREAK_MINUTES, hi: int = MAX_BREAK_MINUTES) -> int:
    return max(lo, min(hi, int(value)))


def normalize_avatar_theme(theme: Optional[str]) -> str:
    cleaned = str(theme or "").strip().lower()
    if cleaned in VALID_AVATAR_MODES:
        return cleaned
    return "rotate"


def format_mmss(total_seconds: int) -> str:
    rem = max(0, int(total_seconds))
    return f"{rem // 60:02d}:{rem % 60:02d}"


def format_hhmm(total_seconds: int) -> str:
    clamped = max(0, int(total_seconds))
    total_mins = clamped // 60
    hours = min(99, total_mins // 60)
    mins = total_mins % 60 if hours < 99 else 59
    return f"{hours:02d}:{mins:02d}"


def resolve_avatar_spec_and_path(
    theme: str,
    *,
    custom_path: str = "",
    rotation_index: int = 0,
) -> Tuple[AvatarSpec, Path, bool]:
    """Resolve ``(AvatarSpec, image_path, is_custom_image)`` safely with SVG fallback."""
    norm = normalize_avatar_theme(theme)
    if norm == "custom" and custom_path:
        cand = Path(custom_path)
        if cand.is_file():
            fallback_spec = AVATAR_MAP["cat"]
            custom_spec = AvatarSpec(
                key="custom",
                display_name=cand.stem or "Custom Avatar",
                filename=cand.name,
                quips=fallback_spec.quips,
                save_quips=fallback_spec.save_quips,
            )
            return custom_spec, cand, True
        norm = "cat"

    if norm == "random":
        spec = random.choice(AVATAR_CATALOG)
        return spec, spec.svg_path, False
    if norm == "rotate":
        spec = AVATAR_CATALOG[abs(int(rotation_index)) % len(AVATAR_CATALOG)]
        return spec, spec.svg_path, False
    spec = AVATAR_MAP.get(norm, AVATAR_CATALOG[0])
    return spec, spec.svg_path, False


def _default_log_path() -> Path:
    if _HAS_QGIS_APP and QgsApplication is not None:
        try:
            base = QgsApplication.qgisSettingsDirPath()
            if base:
                return Path(base) / "intensive_mapping_assist_timer.json"
        except Exception:
            pass
    return Path.home() / ".intensive_mapping_assist" / "timer.json"


class BreakTimerManager(QObject):
    """Manages ergonomic eye-rest break countdowns, avatars, and daily persistence."""

    tick_updated = pyqtSignal(int, int, str)
    break_due = pyqtSignal(int)
    break_recorded = pyqtSignal(int)
    state_changed = pyqtSignal(bool)

    def __init__(
        self,
        interval_minutes: int = DEFAULT_BREAK_MINUTES,
        snooze_minutes: int = DEFAULT_SNOOZE_MINUTES,
        avatar_theme: str = "rotate",
        custom_avatar_path: str = "",
        log_path: Optional[Path] = None,
        now_provider: Optional[Callable[[], datetime]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._now_provider = now_provider or datetime.now
        self._log_path: Path = Path(log_path) if log_path is not None else _default_log_path()

        self._interval_seconds: int = clamp_minutes(interval_minutes) * 60
        self._remaining_seconds: int = self._interval_seconds
        self._snooze_seconds: int = clamp_minutes(snooze_minutes, 1, 30) * 60
        self._avatar_theme: str = normalize_avatar_theme(avatar_theme)
        self._custom_avatar_path: str = str(custom_avatar_path or "").strip()
        self._auto_popup: bool = True
        self._auto_pause_minimize: bool = True

        self._active_seconds: int = 0
        self._breaks_taken: int = 0
        self._reminders_triggered: int = 0
        self._rotation_index: int = 0
        self._is_paused: bool = True
        self._modal_open: bool = False
        self._paused_by_minimize: bool = False
        self._ticks_since_save: int = 0
        self._daily_logs: Dict[str, Dict[str, int]] = {}
        self._watched_window: Optional[QWidget] = None

        self._load_daily_state()

        self._timer: Optional[QTimer] = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def log_path(self) -> Path:
        return self._log_path

    @property
    def interval_minutes(self) -> int:
        return self._interval_seconds // 60

    @property
    def snooze_minutes(self) -> int:
        return self._snooze_seconds // 60

    @property
    def avatar_theme(self) -> str:
        return self._avatar_theme

    @property
    def custom_avatar_path(self) -> str:
        return self._custom_avatar_path

    @property
    def auto_popup(self) -> bool:
        return self._auto_popup

    @property
    def auto_pause_minimize(self) -> bool:
        return self._auto_pause_minimize

    @property
    def remaining_seconds(self) -> int:
        return self._remaining_seconds

    @property
    def active_seconds(self) -> int:
        return self._active_seconds

    @property
    def breaks_taken(self) -> int:
        return self._breaks_taken

    @property
    def reminders_triggered(self) -> int:
        return self._reminders_triggered

    @property
    def is_running(self) -> bool:
        return _alive(self._timer) and self._timer.isActive() and not self._is_paused

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def daily_logs(self) -> Dict[str, Dict[str, int]]:
        return {k: dict(v) for k, v in self._daily_logs.items()}

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _today_key(self) -> str:
        return self._now_provider().strftime("%Y-%m-%d")

    def _record_daily(self, delta_seconds: int = 0, delta_breaks: int = 0) -> None:
        key = self._today_key()
        entry = self._daily_logs.setdefault(key, {"active_seconds": 0, "breaks_taken": 0})
        entry["active_seconds"] = int(entry.get("active_seconds", 0)) + int(delta_seconds)
        entry["breaks_taken"] = int(entry.get("breaks_taken", 0)) + int(delta_breaks)

    def _load_daily_state(self) -> None:
        if not self._log_path.is_file():
            return
        try:
            raw = json.loads(self._log_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        daily = raw.get("daily_logs")
        if isinstance(daily, dict):
            for k, v in daily.items():
                if isinstance(v, dict):
                    self._daily_logs[str(k)] = {
                        "active_seconds": max(0, int(v.get("active_seconds", 0))),
                        "breaks_taken": max(0, int(v.get("breaks_taken", 0))),
                    }
        today = self._daily_logs.get(self._today_key())
        if today is not None:
            self._active_seconds = int(today.get("active_seconds", 0))
            self._breaks_taken = int(today.get("breaks_taken", 0))

    def save_state(self) -> Optional[Path]:
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": 1,
                "last_updated": self._now_provider().isoformat(timespec="seconds"),
                "daily_logs": self._daily_logs,
            }
            tmp = self._log_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(str(tmp), str(self._log_path))
            self._ticks_since_save = 0
            return self._log_path
        except Exception as exc:
            LOGGER.debug("Break timer save skipped: %s", exc)
            return None

    # ------------------------------------------------------------------
    # Configuration & Controls
    # ------------------------------------------------------------------
    def apply_settings(self, settings: object) -> None:
        self.set_interval_minutes(int(getattr(settings, "break_interval_minutes", DEFAULT_BREAK_MINUTES)))
        self._snooze_seconds = (
            clamp_minutes(int(getattr(settings, "break_snooze_minutes", DEFAULT_SNOOZE_MINUTES)), 1, 30) * 60
        )
        self._auto_popup = bool(getattr(settings, "break_auto_popup", True))
        self._auto_pause_minimize = bool(getattr(settings, "break_auto_pause_minimize", True))
        self._avatar_theme = normalize_avatar_theme(getattr(settings, "avatar_theme", "rotate"))
        self._custom_avatar_path = str(getattr(settings, "custom_avatar_path", "") or "").strip()

    def set_interval_minutes(self, minutes: int) -> int:
        clamped = clamp_minutes(minutes)
        self._interval_seconds = clamped * 60
        self._remaining_seconds = min(self._remaining_seconds, self._interval_seconds)
        self._emit_tick()
        return clamped

    def set_avatar_theme(self, theme: str, custom_path: Optional[str] = None) -> str:
        self._avatar_theme = normalize_avatar_theme(theme)
        if custom_path is not None:
            self._custom_avatar_path = str(custom_path).strip()
        return self._avatar_theme

    def next_avatar(self) -> Tuple[AvatarSpec, Path, bool]:
        spec, path, is_custom = resolve_avatar_spec_and_path(
            self._avatar_theme,
            custom_path=self._custom_avatar_path,
            rotation_index=self._rotation_index,
        )
        self._rotation_index += 1
        return spec, path, is_custom

    def start(self) -> None:
        if not _alive(self._timer):
            return
        self._paused_by_minimize = False
        self._is_paused = False
        if not self._timer.isActive():
            self._timer.start()
        self.state_changed.emit(True)
        self._emit_tick()

    def pause(self) -> None:
        self._is_paused = True
        self.save_state()
        self.state_changed.emit(False)
        self._emit_tick()

    def toggle_running(self) -> bool:
        if self.is_running:
            self.pause()
            return False
        self.start()
        return True

    def reset_session(self) -> None:
        self._active_seconds = 0
        self._breaks_taken = 0
        self._reminders_triggered = 0
        self._remaining_seconds = self._interval_seconds
        self._daily_logs[self._today_key()] = {"active_seconds": 0, "breaks_taken": 0}
        self.save_state()
        self.break_recorded.emit(0)
        self._emit_tick()

    def reset_breaks(self) -> int:
        self._breaks_taken = 0
        entry = self._daily_logs.setdefault(self._today_key(), {"active_seconds": 0, "breaks_taken": 0})
        entry["breaks_taken"] = 0
        self.save_state()
        self.break_recorded.emit(0)
        self._emit_tick()
        return 0

    def advance_seconds(self, seconds: int) -> None:
        delta = max(0, int(seconds))
        if delta == 0:
            return
        self._active_seconds += delta
        self._remaining_seconds = max(0, self._remaining_seconds - delta)
        self._record_daily(delta_seconds=delta)
        self._emit_tick()
        if self._remaining_seconds == 0:
            self._trigger_due()

    def record_break_taken(self) -> int:
        self._breaks_taken += 1
        self._remaining_seconds = self._interval_seconds
        self._modal_open = False
        self._record_daily(delta_breaks=1)
        self.save_state()
        self.break_recorded.emit(self._breaks_taken)
        self._emit_tick()
        return self._breaks_taken

    def snooze_break(self, minutes: Optional[int] = None) -> None:
        secs = self._snooze_seconds if minutes is None else max(60, int(minutes) * 60)
        self._remaining_seconds = secs
        self._modal_open = False
        self._emit_tick()

    # ------------------------------------------------------------------
    # MainWindow Auto-Pause on Minimize / Close
    # ------------------------------------------------------------------
    def attach_main_window(self, main_window: Optional[QWidget]) -> None:
        if main_window is self._watched_window:
            return
        self.detach_main_window()
        if _alive(main_window):
            try:
                main_window.installEventFilter(self)
                self._watched_window = main_window
            except Exception:
                pass

    def detach_main_window(self) -> None:
        win = self._watched_window
        self._watched_window = None
        self._paused_by_minimize = False
        if _alive(win):
            try:
                win.removeEventFilter(self)
            except Exception:
                pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is not self._watched_window or not _alive(watched):
            return False
        etype = event.type()
        if etype == QEvent.WindowStateChange and self._auto_pause_minimize:
            try:
                minimized = bool(watched.windowState() & Qt.WindowMinimized)
            except Exception:
                minimized = False
            if minimized:
                if self.is_running:
                    self._paused_by_minimize = True
                    self.pause()
                else:
                    self.save_state()
            elif self._paused_by_minimize:
                self._paused_by_minimize = False
                self.start()
        elif etype == QEvent.Close:
            self._paused_by_minimize = False
            if self.is_running:
                self.pause()
            else:
                self.save_state()
        return False

    # ------------------------------------------------------------------
    # Tick & Dialog
    # ------------------------------------------------------------------
    def _on_tick(self) -> None:
        if self._is_paused or self._modal_open:
            return
        self._active_seconds += 1
        if self._remaining_seconds > 0:
            self._remaining_seconds -= 1
        self._record_daily(delta_seconds=1)
        self._ticks_since_save += 1
        if self._ticks_since_save >= AUTO_SAVE_INTERVAL_SECONDS:
            self.save_state()
        self._emit_tick()
        if self._remaining_seconds == 0:
            self._trigger_due()

    def _emit_tick(self) -> None:
        self.tick_updated.emit(
            self._remaining_seconds,
            self._active_seconds,
            format_hhmm(self._active_seconds),
        )

    def _trigger_due(self) -> None:
        self._reminders_triggered += 1
        self.save_state()
        self.break_due.emit(self._reminders_triggered)
        if self._auto_popup:
            self.show_break_dialog()

    def create_break_dialog(self, parent: Optional[QWidget] = None) -> Any:
        from ..ui.break_dialog import BreakReminderDialog

        spec, img_path, is_custom = self.next_avatar()
        return BreakReminderDialog(
            avatar_spec=spec,
            image_path=img_path,
            is_custom_image=is_custom,
            break_minutes=self.interval_minutes,
            snooze_minutes=self.snooze_minutes,
            active_hhmm=format_hhmm(self._active_seconds),
            breaks_taken=self._breaks_taken,
            quip_index=self._reminders_triggered + self._breaks_taken,
            parent=parent,
        )

    def show_break_dialog(self, parent: Optional[QWidget] = None) -> str:
        self._modal_open = True
        dlg = None
        try:
            dlg = self.create_break_dialog(parent=parent)
            choice = dlg.exec_choice()
        finally:
            self._modal_open = False
            if _alive(dlg):
                dlg.deleteLater()
        if choice == "break":
            self.record_break_taken()
        else:
            self.snooze_break()
        return choice

    def teardown(self) -> None:
        self._is_paused = True
        self.save_state()
        self.detach_main_window()
        if _alive(self._timer):
            self._timer.stop()
            try:
                self._timer.timeout.disconnect(self._on_tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.deleteLater()
        self._timer = None
        self._modal_open = False

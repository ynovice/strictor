"""Windows media playback detection and control.

Media is detected independently of the foreground window so playback started in
any application (Telegram Desktop, browsers, music players, video players, …)
is classified and accounted for.  Two sources are combined:

* Windows SMTC (GlobalSystemMediaTransportControlsSessionManager, via a small
  persistent Windows PowerShell helper) gives the authoritative playback state
  and track metadata (title/artist/album/app id).
* WASAPI audio sessions (pycaw) give the actual process producing sound, which
  also covers players that do not publish SMTC metadata and lets us attach a
  real process/window to a playing SMTC session.  Helper processes without a
  window of their own (browsers' audio service) are mapped to the owning app
  window through their same-executable parent process.

Only actively playing media is returned: paused/stopped media sessions and
silent audio sessions are ignored, so non-playing media never consumes limits.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterable

log = logging.getLogger("strictor.media")

IS_WINDOWS = os.name == "nt"

# GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing
_SMTC_PLAYING = 4
# AUDIO_SESSION_STATE_ACTIVE
_AUDIO_STATE_ACTIVE = 1


@dataclass
class MediaPlaybackInfo:
    app_id: str = ""
    process: str = ""
    pid: int = 0
    hwnd: int = 0
    title: str = ""
    artist: str = ""
    album: str = ""
    window_title: str = ""
    source: str = "smtc"  # "smtc" or "audio"

    @property
    def display_title(self) -> str:
        parts = [p.strip() for p in (self.artist, self.title) if (p or "").strip()]
        if parts:
            return " — ".join(parts)[:200]
        if self.window_title.strip():
            return self.window_title.strip()[:200]
        return (self.app_id or self.process or "Медиа")[:200]

    @property
    def display_name(self) -> str:
        return (self.process or self.app_id or "media").strip()[:120]

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_id": self.app_id, "process": self.process, "pid": self.pid, "hwnd": self.hwnd,
            "title": self.title, "artist": self.artist, "album": self.album,
            "window_title": self.window_title, "source": self.source,
            "display_title": self.display_title, "display_name": self.display_name,
        }


def _clean_text(value: Any, limit: int = 200) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _process_stem(process: str) -> str:
    name = (process or "").strip().strip("\"'")
    name = re.split(r"[\\/]", name)[-1]
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name


def app_id_matches_process(app_id: str, process: str) -> bool:
    """True when a Windows AUMID plausibly belongs to the given process name."""
    stem = _norm_key(_process_stem(process))
    aid = _norm_key(app_id)
    if not stem or not aid:
        return False
    if stem == aid or stem in aid or aid in stem:
        return True
    for token in re.split(r"[^a-z0-9]+", (app_id or "").lower()):
        nt = _norm_key(token)
        if len(nt) >= 4 and (nt in stem or stem in nt):
            return True
        if len(nt) >= 4 and len(stem) >= 4 and (stem.startswith(nt) or nt.startswith(stem)):
            return True
    return False


def pretty_app_process(app_id: str) -> str:
    """Best-effort process/display name when the AUMID cannot be matched to a PID."""
    base = (app_id or "").strip()
    if not base:
        return ""
    base = base.split("!", 1)[0].split("_", 1)[0]
    parts = [p for p in base.split(".") if p]
    # Telegram.TelegramDesktop.<hash> -> TelegramDesktop is more descriptive than the company token,
    # but for Microsoft.ZuneMusic the app token is ZuneMusic. Prefer the first token that isn't a vendor.
    if len(parts) >= 2:
        vendor = parts[0].lower()
        if vendor in ("microsoft", "windows", "google", "apple", "meta", "spotifyab"):
            return parts[1] + ".exe"
        return parts[0] + ".exe"
    return parts[0] + ".exe" if parts else ""


def _audio_by_pid(processes_fn: Any | None = None) -> list[Any]:
    """Currently active audible WASAPI sessions: [{pid, process, peak}]."""
    if not IS_WINDOWS:
        return []
    try:
        import comtypes  # type: ignore
        from pycaw.api.endpointvolume import IAudioMeterInformation  # type: ignore
        from pycaw.utils import AudioUtilities  # type: ignore
    except Exception as exc:  # noqa: BLE001
        log.debug("pycaw unavailable: %s", exc)
        return []
    try:
        comtypes.CoInitialize()
    except Exception:  # noqa: BLE001
        pass
    out: list[dict[str, Any]] = []
    try:
        sessions = AudioUtilities.GetAllSessions()
    except Exception as exc:  # noqa: BLE001
        log.debug("audio session enumeration failed: %s", exc)
        return []
    for sess in sessions:
        try:
            pid = int(sess.ProcessId or 0)
            if pid <= 0:
                continue
            if int(sess.State) != _AUDIO_STATE_ACTIVE:
                continue
            meter = sess._ctl.QueryInterface(IAudioMeterInformation)
            peak = float(meter.GetPeakValue())
            if peak <= 0.0:
                continue
            proc = sess.Process
            name = proc.name() if proc is not None else ""
            if not name:
                try:
                    import psutil
                    name = psutil.Process(pid).name()
                except Exception:  # noqa: BLE001
                    name = ""
            out.append({"pid": pid, "process": name, "peak": peak})
        except Exception:  # noqa: BLE001
            continue
    return out


def _resolve_process_by_app_id(app_id: str) -> tuple[int, str]:
    if not app_id:
        return 0, ""
    try:
        import psutil
        matches = []
        for p in psutil.process_iter(["pid", "name"]):
            info = p.info or {}
            name = str(info.get("name") or "")
            if name and app_id_matches_process(app_id, name):
                matches.append((int(info.get("pid") or 0), name))
        if matches:
            matches.sort(key=lambda x: x[0])
            return matches[0]
    except Exception:  # noqa: BLE001
        pass
    return 0, ""


def merge_media_sources(
    smtc: Iterable[dict[str, Any]],
    audio: list[dict[str, Any]],
    *,
    resolve_pid: Any | None = None,
    window_lookup: Any | None = None,
) -> list[MediaPlaybackInfo]:
    """Merge SMTC playing sessions with active audible processes into playing media.

    Pure helper (apart from optional process/window lookups) used by the detector
    and covered by unit tests.
    """
    audio_items = [a for a in audio if int(a.get("pid") or 0) > 0 and a.get("process")]
    used_audio: set[int] = set()
    result: list[MediaPlaybackInfo] = []
    seen: set[tuple[str, str, str]] = set()
    own_pid = os.getpid()

    def attach_window(info: MediaPlaybackInfo) -> MediaPlaybackInfo:
        if window_lookup is not None and info.pid:
            try:
                win = window_lookup(info.pid)
            except Exception:  # noqa: BLE001
                win = None
            if win is not None:
                info.hwnd = int(getattr(win, "hwnd", 0) or (win.get("hwnd") if isinstance(win, dict) else 0) or 0)
                if not info.window_title:
                    info.window_title = _clean_text(getattr(win, "title", "") if not isinstance(win, dict) else win.get("title", ""), 180)
        return info

    def best_audio_index(app_id: str, *, allow_fallback: bool) -> int | None:
        candidates = [i for i in range(len(audio_items)) if i not in used_audio]
        if not candidates:
            return None
        matches = [i for i in candidates if app_id_matches_process(app_id, str(audio_items[i].get("process") or ""))]
        if matches:
            matches.sort(key=lambda i: float(audio_items[i].get("peak") or 0.0), reverse=True)
            return matches[0]
        if allow_fallback:
            candidates.sort(key=lambda i: float(audio_items[i].get("peak") or 0.0), reverse=True)
            return candidates[0]
        return None

    for raw in smtc:
        try:
            if int(raw.get("status") if raw.get("status") is not None else raw.get("Status") or 0) != _SMTC_PLAYING:
                continue
        except (TypeError, ValueError):
            continue
        app_id = _clean_text(raw.get("app_id") or raw.get("appId") or raw.get("SourceAppUserModelId"), 240)
        title = _clean_text(raw.get("title"), 200)
        artist = _clean_text(raw.get("artist"), 160)
        album = _clean_text(raw.get("album"), 160)
        aidx = best_audio_index(app_id, allow_fallback=True)
        pid, process = 0, ""
        if aidx is not None:
            a = audio_items[aidx]
            used_audio.add(aidx)
            pid = int(a.get("pid") or 0)
            process = _clean_text(a.get("process"), 120)
        if not process:
            pid, process = _resolve_process_by_app_id(app_id) if resolve_pid is None else resolve_pid(app_id)
        if not process:
            process = pretty_app_process(app_id)
        if pid == own_pid or _norm_key(_process_stem(process)) == "strictor":
            continue
        info = MediaPlaybackInfo(
            app_id=app_id, process=process, pid=int(pid or 0), title=title,
            artist=artist, album=album, source="smtc",
        )
        info = attach_window(info)
        k = (_norm_key(info.process or info.app_id), _clean_text(info.title, 120).lower(), _clean_text(info.artist, 120).lower())
        if k in seen:
            continue
        seen.add(k)
        result.append(info)

    for idx, a in enumerate(audio_items):
        if idx in used_audio:
            continue
        pid = int(a.get("pid") or 0)
        process = _clean_text(a.get("process"), 120)
        if not process or pid == own_pid or _norm_key(_process_stem(process)) == "strictor":
            continue
        info = MediaPlaybackInfo(process=process, pid=pid, source="audio")
        info = attach_window(info)
        if info.window_title:
            info.title = info.window_title
        k = (_norm_key(info.process), _clean_text(info.title, 120).lower(), "")
        if k in seen:
            continue
        seen.add(k)
        result.append(info)
    return result


_SMTC_HELPER_SCRIPT = r"""$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$mt = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
$mp = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
while ($true) {
  $out = @()
  try {
    $mgrTask = $asTask.MakeGenericMethod($mt).Invoke($null, @($mt::RequestAsync()))
    $mgrTask.Wait(1500) | Out-Null
    $mgr = $mgrTask.Result
    foreach ($s in $mgr.GetSessions()) {
      $status = [int]$s.GetPlaybackInfo().PlaybackStatus
      $title = ''; $artist = ''; $album = ''
      if ($status -eq 4) {
        try {
          $propsTask = $asTask.MakeGenericMethod($mp).Invoke($null, @($s.TryGetMediaPropertiesAsync()))
          $propsTask.Wait(1000) | Out-Null
          $props = $propsTask.Result
          $title = [string]$props.Title; $artist = [string]$props.Artist; $album = [string]$props.AlbumTitle
        } catch {}
      }
      $out += [pscustomobject]@{ app_id = [string]$s.SourceAppUserModelId; status = $status; title = $title; artist = $artist; album = $album }
    }
  } catch {
    # Keep the helper alive across transient WinRT failures.
  }
  try {
    $json = ConvertTo-Json -InputObject $out -Compress -Depth 4
    [Console]::Out.WriteLine($json)
    [Console]::Out.Flush()
  } catch {}
  Start-Sleep -Milliseconds 350
}
"""

_SMTC_PAUSE_SCRIPT = r"""$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$mt = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$target = [string]$env:STRICTOR_PAUSE_APP_ID
$paused = 0
try {
  $mgrTask = $asTask.MakeGenericMethod($mt).Invoke($null, @($mt::RequestAsync()))
  $mgrTask.Wait(1500) | Out-Null
  $mgr = $mgrTask.Result
  foreach ($s in $mgr.GetSessions()) {
    if ([string]$s.SourceAppUserModelId -ne $target) { continue }
    $status = [int]$s.GetPlaybackInfo().PlaybackStatus
    if ($status -ne 4) { continue }
    $task = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TryPauseAsync()))
    $task.Wait(1500) | Out-Null
    if ($task.IsCompleted -and $task.Result) { $paused++ }
  }
} catch {}
[Console]::Out.WriteLine($paused)
"""

_POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def _encoded_command(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _run_powershell(script: str, *, env: dict[str, str] | None = None, timeout: float = 3.0) -> tuple[int, str]:
    if not IS_WINDOWS:
        return 1, ""
    cmd = [_POWERSHELL, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", _encoded_command(script)]
    proc_env = os.environ.copy()
    if env:
        proc_env.update(env)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, env=proc_env, creationflags=flags)
        return int(r.returncode), r.stdout.decode("utf-8", "replace").strip()
    except Exception as exc:  # noqa: BLE001
        log.debug("PowerShell helper failed: %s", exc)
        return 1, ""


class _SmtcCollector:
    """Runs the persistent PowerShell SMTC polling helper and stores its latest snapshot."""

    def __init__(self, *, max_age: float = 3.0):
        self.max_age = float(max_age)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._sessions: list[dict[str, Any]] = []
        self._updated = 0.0
        self._next_start = 0.0
        self._closed = False

    def ensure_started(self) -> None:
        if not IS_WINDOWS:
            return
        now = time.monotonic()
        with self._lock:
            if self._closed:
                return
            if self._proc is not None and self._proc.poll() is None:
                return
            if now < self._next_start:
                return
            self._next_start = now + 2.0
            try:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.Popen(
                    [_POWERSHELL, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", _encoded_command(_SMTC_HELPER_SCRIPT)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
                )
            except Exception as exc:  # noqa: BLE001
                log.debug("Cannot start SMTC helper: %s", exc)
                self._next_start = now + 10.0
                return
            self._proc = proc
            threading.Thread(target=self._read_loop, args=(proc,), name="strictor-smtc", daemon=True).start()

    def _read_loop(self, proc: subprocess.Popen[str]) -> None:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line or not (line.startswith("{") or line.startswith("[")):
                    continue
                try:
                    data = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if isinstance(data, dict):
                    data = [data]
                if not isinstance(data, list):
                    continue
                sessions = [s for s in data if isinstance(s, dict) and not s.get("error")]
                with self._lock:
                    self._sessions = sessions
                    self._updated = time.monotonic()
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                if self._proc is proc:
                    self._proc = None
                    self._next_start = time.monotonic() + 2.0

    def snapshot(self) -> list[dict[str, Any]]:
        self.ensure_started()
        with self._lock:
            if not self._updated or (time.monotonic() - self._updated) > self.max_age:
                return []
            return [dict(s) for s in self._sessions]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            proc = self._proc
            self._proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass


class WindowsMediaDetector:
    """Polls SMTC + WASAPI and returns only currently playing media."""

    def __init__(
        self,
        *,
        peak_threshold: float = 0.001,
        audio_sustain_seconds: float = 0.45,
        audio_hold_seconds: float = 1.0,
        smtc_max_age: float = 3.0,
        audio_source: Any | None = None,
        smtc_source: Any | None = None,
        window_lookup: Any | None = None,
    ):
        self.peak_threshold = float(peak_threshold)
        self.audio_sustain_seconds = float(audio_sustain_seconds)
        self.audio_hold_seconds = float(audio_hold_seconds)
        self._collector = _SmtcCollector(max_age=smtc_max_age) if smtc_source is None else None
        self._smtc_source = smtc_source
        self._audio_source = audio_source or _audio_by_pid
        self._window_lookup = window_lookup
        self._audio_state: dict[tuple[int, str], dict[str, float]] = {}

    def _active_audio(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        try:
            raw = self._audio_source() or []
        except Exception:  # noqa: BLE001
            raw = []
        current: dict[tuple[int, str], float] = {}
        current_proc: dict[tuple[int, str], str] = {}
        for item in raw:
            try:
                pid = int(item.get("pid") or 0)
                process = str(item.get("process") or "")
                peak = float(item.get("peak") or 0.0)
            except (TypeError, ValueError):
                continue
            if pid <= 0 or not process:
                continue
            key = (pid, process.lower())
            current_proc[key] = process
            if peak >= self.peak_threshold:
                current[key] = max(current.get(key, 0.0), peak)
        active: list[dict[str, Any]] = []
        # Update state for keys with audible signal this poll.
        for key, peak in current.items():
            entry = self._audio_state.get(key)
            proc_name = current_proc.get(key, key[1])
            if entry is None or (now - entry["last_peak"]) > self.audio_hold_seconds:
                entry = {"first_peak": now, "last_peak": now, "peaks": 1.0, "peak": peak, "process": proc_name, "pid": key[0]}
            else:
                entry["last_peak"] = now
                entry["peaks"] += 1.0
                entry["peak"] = max(peak, entry.get("peak", 0.0))
                entry["process"] = proc_name
            self._audio_state[key] = entry
        # Emit entries that are sustained and still within hold (bridging short silent gaps).
        for key, entry in list(self._audio_state.items()):
            age = now - entry["last_peak"]
            if age > self.audio_hold_seconds:
                self._audio_state.pop(key, None)
                continue
            if entry["peaks"] >= 2.0 and (now - entry["first_peak"]) >= self.audio_sustain_seconds:
                active.append({
                    "pid": int(entry["pid"]), "process": str(entry.get("process") or key[1]),
                    "peak": float(entry.get("peak") or 0.0),
                })
        active.sort(key=lambda a: float(a.get("peak") or 0.0), reverse=True)
        return active

    def _smtc(self) -> list[dict[str, Any]]:
        if self._smtc_source is not None:
            try:
                return list(self._smtc_source() or [])
            except Exception:  # noqa: BLE001
                return []
        if self._collector is None:
            return []
        return self._collector.snapshot()

    def active_media(self) -> list[MediaPlaybackInfo]:
        audio = self._active_audio()
        smtc = self._smtc()
        lookup = self._window_lookup
        if lookup is None:
            try:
                from .runtime_win import find_app_window_for_pid
                lookup = find_app_window_for_pid
            except Exception:  # noqa: BLE001
                lookup = None
        return merge_media_sources(smtc, audio, window_lookup=lookup)

    def close(self) -> None:
        if self._collector is not None:
            self._collector.close()


def _send_media_appcommand(hwnd: int) -> bool:
    """Fallback for players without SMTC: deliver the media play/pause app-command."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        WM_APPCOMMAND = 0x0319
        APPCOMMAND_MEDIA_PLAY_PAUSE = 14
        SMTO_ABORTIFHUNG = 0x0002
        lparam = ctypes.c_size_t(APPCOMMAND_MEDIA_PLAY_PAUSE << 16)
        result = ctypes.c_size_t(0)
        user32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
        user32.SendMessageTimeoutW.restype = wt.LPARAM
        ok = user32.SendMessageTimeoutW(wt.HWND(hwnd), WM_APPCOMMAND, wt.WPARAM(hwnd), wt.LPARAM(lparam.value), SMTO_ABORTIFHUNG, 400, ctypes.byref(result))
        return bool(ok)
    except Exception:  # noqa: BLE001
        return False


def pause_media(info: MediaPlaybackInfo) -> bool:
    """Pause the given playing media stream. Safe to call repeatedly."""
    if info is None:
        return False
    if info.app_id and IS_WINDOWS:
        rc, out = _run_powershell(_SMTC_PAUSE_SCRIPT, env={"STRICTOR_PAUSE_APP_ID": info.app_id}, timeout=3.5)
        try:
            paused = int(out.strip().splitlines()[-1]) if out.strip() else 0
        except ValueError:
            paused = 0
        if rc == 0 and paused > 0:
            return True
    hwnd = int(info.hwnd or 0)
    if not hwnd and info.pid:
        try:
            from .runtime_win import find_app_window_for_pid
            win = find_app_window_for_pid(info.pid)
            hwnd = int(getattr(win, "hwnd", 0) or 0) if win is not None else 0
        except Exception:  # noqa: BLE001
            hwnd = 0
    if hwnd:
        return _send_media_appcommand(hwnd)
    return False


_detector_lock = threading.Lock()
_default_detector: WindowsMediaDetector | None = None


def get_media_detector() -> WindowsMediaDetector | None:
    global _default_detector
    if not IS_WINDOWS:
        return None
    with _detector_lock:
        if _default_detector is None:
            _default_detector = WindowsMediaDetector()
        return _default_detector


def get_playing_media() -> list[MediaPlaybackInfo]:
    detector = get_media_detector()
    if detector is None:
        return []
    try:
        return detector.active_media()
    except Exception:  # noqa: BLE001
        log.exception("Media detection failed")
        return []


def close_media_detector() -> None:
    global _default_detector
    with _detector_lock:
        detector = _default_detector
        _default_detector = None
    if detector is not None:
        try:
            detector.close()
        except Exception:  # noqa: BLE001
            pass

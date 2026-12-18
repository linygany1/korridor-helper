"""Autopilot (an experiment, NOT part of the releases): runs the helper and walks the hero to the advised spot
by holding A / D, so the lane advisors can be tested over many levels without a player.

    python tools/dev/autopilot.py            # the helper window + overlay as usual, autopilot ready
    F9 in the game: autopilot on / off (starts OFF)
    A / D / arrows while it is on: you drive; half a second after you let go it drives again (stays on)

What it does
  - Reads the game memory exactly like the helper (read-only). Writes nothing into the game: it only presses keys,
    the same ones a player would (A / D, the game's own bindings: <Keyboard>/a, <Keyboard>/d).
  - Corridor only: the target is the helper's advice (green frame; on bosses the lane clear of the next strike).
    Near a gate it keeps to the side the helper recommends.
  - Menus (rune choice, catacombs, shops), pause and death: it lets go of the keys and waits - you choose.
  - Keys are pressed only while the KORRIDOR window is in front; Alt+Tab away and it lets go at once.
  - Log: logs/autopilot_<time>.txt (turns on/off, how close it kept to the advice).
Turn on "Record levels" in Settings to keep recordings of its runs (the test build records both advisors).
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import build_helper as BH  # noqa: E402
import live as L  # noqa: E402
import overlay as O  # noqa: E402
import unitynative as U  # noqa: E402

user32 = ctypes.WinDLL('user32', use_last_error=True)
KEYEVENTF_SCANCODE, KEYEVENTF_KEYUP = 0x0008, 0x0002
SC = {'a': 0x1E, 'd': 0x20}             # scan codes: the game reads keys by position, any layout
VK_F9 = 0x78

DEADBAND = 0.10        # m: close enough to the advised spot
LEAD = 0.06            # s: let go this early (the hero keeps moving a frame or two after the key is released)
STALE = 1.0            # s: advice older than this (menu, pause, the overlay is off) -> hands off
HANDBACK = 0.5         # s: the player let go of the movement keys this long ago -> the autopilot drives again
MOVE_VK = {0x41: 'a', 0x44: 'd', 0x25: 'left', 0x27: 'right'}    # A, D, arrows: the player moves the hero
LLKHF_INJECTED = 0x10


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wt.WORD), ('wScan', wt.WORD), ('dwFlags', wt.DWORD), ('time', wt.DWORD),
                ('dwExtraInfo', ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT), ('pad', ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', wt.DWORD), ('u', _U)]


def send_key(name, down):
    inp = INPUT(type=1)
    inp.u.ki = KEYBDINPUT(0, SC[name], KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP), 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [('vkCode', wt.DWORD), ('scanCode', wt.DWORD), ('flags', wt.DWORD), ('time', wt.DWORD),
                ('dwExtraInfo', ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK


class PlayerKeys:
    """Which movement keys the PLAYER holds. A low-level keyboard hook sees every key with a flag for keys sent by
    a program (LLKHF_INJECTED), so the autopilot's own A / D presses are not taken for the player's."""
    def __init__(self):
        self.down = set()               # vk codes held by the player
        self.last_up = 0.0              # when the player last let go of a movement key
        self.last_down = None           # (vk, time) of the player's last movement key press
        self.ok = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _proc(self, code, wparam, lparam):
        try:
            if code == 0:
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if k.vkCode in MOVE_VK and not (k.flags & LLKHF_INJECTED):
                    if wparam in (0x100, 0x104):                 # WM_KEYDOWN / WM_SYSKEYDOWN
                        if k.vkCode not in self.down:
                            self.last_down = (k.vkCode, time.time())
                        self.down.add(k.vkCode)
                    elif wparam in (0x101, 0x105):               # WM_KEYUP / WM_SYSKEYUP
                        self.down.discard(k.vkCode)
                        self.last_up = time.time()
        except Exception:
            pass
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _loop(self):
        self._cb = HOOKPROC(self._proc)                          # keep a reference: the hook calls it
        hook = user32.SetWindowsHookExW(13, self._cb, None, 0)   # WH_KEYBOARD_LL
        self.ok = bool(hook)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:   # LL hooks need a message loop
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def active(self, now=None):
        """The player drives: a movement key is held, or was let go less than HANDBACK s ago."""
        now = now or time.time()
        return bool(self.down) or now - self.last_up < HANDBACK


class Pilot:
    def __init__(self, app):
        self.app = app
        self.on = False
        self.held = None                    # 'a' / 'd' / None
        self.right = 'd'                    # key that moves the hero toward +x (checked on the first moves)
        self.checked = False
        self.lv, self.nat, self.pm, self.pm_t = None, None, None, 0.0
        os.makedirs(os.path.join(BH.B.ROOT, 'logs'), exist_ok=True)
        self.log = open(os.path.join(BH.B.ROOT, 'logs', time.strftime('autopilot_%Y%m%d_%H%M%S.txt')), 'a',
                        encoding='utf-8')
        self.err_sum, self.err_n = 0.0, 0
        self.f9 = False
        self.keys = PlayerKeys()
        self.player_driving = False

    def say(self, text):
        self.log.write(time.strftime('%H:%M:%S ') + text + '\n')
        self.log.flush()

    def press(self, key):
        if key == self.held:
            return
        if self.held:
            send_key(self.held, False)
        if key:
            send_key(key, True)
        self.held = key

    # the hero's x, read here at ~100 Hz (the overlay's advice comes ~10-20 times a second)
    def player_x(self):
        try:
            if self.lv is None:
                self.lv = L.Live()
                self.lv.attach()
                self.nat = U.Native(self.lv.g)
                self.pm = None
            now = time.time()
            if self.pm is None or now - self.pm_t > 0.5:
                # every new level / boss room makes a new hero object: look it up again twice a second
                # (a stale one keeps reporting the old spot, and the hero stood still - 18.12 run)
                self.pm, self.pm_t = self.lv.singleton('PlayerMovement'), now
                if not self.pm or not (self.nat.lay or self.nat.discover(self.pm)):
                    self.pm = None
                    return None
            p = self.nat.position(self.pm)
            x = p[0] if p else None
            # cross-check with the overlay's own fresh read: far apart means our object is stale -> read again
            d = getattr(self.app.esp, 'drive', None) if self.app.esp else None
            if x is not None and d and time.time() - d['t'] < 0.3 and abs(x - d['px']) > 0.6:
                self.mismatch = getattr(self, 'mismatch', 0) + 1
                if self.mismatch >= 5:
                    self.say('hero position disagrees with the overlay (%.2f vs %.2f): re-reading' % (x, d['px']))
                    self.lv, self.pm, self.mismatch = None, None, 0
                    return d['px']
            else:
                self.mismatch = 0
            return x
        except Exception:
            self.lv = None
            return None

    def target(self, px):
        esp = self.app.esp
        d = getattr(esp, 'drive', None) if esp else None
        if not d or time.time() - d['t'] > STALE or not esp.enabled:
            return None
        state = (getattr(esp, 'state', None) or {}).get('state')
        if state != getattr(self, 'last_state', None):
            self.say('game state: %s%s' % (state, '' if state in (None, 'play', 'boss') else ' (hands off)'))
            self.last_state = state
        # 'boss' too: a boss fight is its own game state (both 18.12 boss fights ran without the autopilot,
        # and the hero stood under the mace)
        if state not in (None, 'play', 'boss'):
            return None
        x = d['x']
        g = d.get('gate')
        if g and 0 < g[1] < 6:                   # a gate just ahead: stay on the recommended half
            side, _ = g
            if side < 0 and x > -0.3:
                x = -0.58
            elif side > 0 and x < 0.3:
                x = 0.58
        return x

    def yield_to_player(self):
        """The player pressed a movement key: let go of ours. If the player pressed the SAME key we hold, do not send
        its key-up (that would cancel the player's own press in the game): the player's key-up releases it."""
        if self.held:
            vk = {'a': 0x41, 'd': 0x44}[self.held]
            if vk in self.keys.down:
                self.held = None
            else:
                self.press(None)

    def poll_f9(self):
        down = bool(user32.GetAsyncKeyState(VK_F9) & 0x8000)
        if down and not self.f9 and O.game_is_foreground():
            self.on = not self.on
            self.say('autopilot ' + ('ON' if self.on else 'OFF'))
            if not self.on:
                self.press(None)
                if self.err_n:
                    self.say('  mean distance to the advice: %.2f m over %d steps' % (self.err_sum / self.err_n,
                                                                                    self.err_n))
                self.err_sum, self.err_n = 0.0, 0
        self.f9 = down

    def run(self):
        last_x, last_t, move_start = None, None, None
        time.sleep(0.5)
        self.say('player keys watch: %s' % ('on (A / D / arrows take over)' if self.keys.ok else 'FAILED'))
        while True:
            try:
                self.poll_f9()
                if not self.on or not O.game_is_foreground():
                    self.press(None)
                    time.sleep(0.02)
                    continue
                if self.keys.active():
                    if not self.player_driving:
                        self.say('player drives (movement key pressed)')
                        self.player_driving = True
                    self.yield_to_player()
                    last_x = last_t = move_start = None
                    time.sleep(0.005)
                    continue
                if self.player_driving:
                    self.say('autopilot drives again')
                    self.player_driving = False
                px = self.player_x()
                tx = self.target(px) if px is not None else None
                if tx is None:
                    self.press(None)
                    time.sleep(0.02)
                    continue
                now = time.time()
                speed = abs(px - last_x) / (now - last_t) if last_x is not None and now > last_t else 0.0
                err = tx - px
                self.err_sum += abs(err)
                self.err_n += 1
                stop_dist = DEADBAND + speed * LEAD
                if abs(err) <= stop_dist:
                    self.press(None)
                else:
                    left = 'a' if self.right == 'd' else 'd'
                    key = self.right if err > 0 else left
                    if key != self.held:
                        move_start = (px, now, key)
                    self.press(key)
                    # first real move: check that the right key moves the hero to +x, swap if the game is mirrored
                    if not self.checked and move_start and now - move_start[1] > 0.25:
                        moved = px - move_start[0]
                        if abs(moved) > 0.15:
                            if (moved > 0) != (move_start[2] == self.right):
                                self.right = 'a' if self.right == 'd' else 'd'
                                self.say('keys are mirrored: %s moves to +x' % self.right)
                            self.checked = True
                if self.held and speed < 0.05:
                    self.stuck = getattr(self, 'stuck', 0.0) + (now - last_t if last_t else 0.0)
                    if self.stuck > 1.5:
                        self.say('holding %s for 1.5 s but the hero does not move (x %.2f, target %.2f)'
                                 % (self.held, px, tx))
                        self.press(None)              # let go and press again: a lost key-down is re-sent
                        self.stuck = 0.0
                else:
                    self.stuck = 0.0
                last_x, last_t = px, now
                time.sleep(0.01)
            except Exception as ex:
                self.press(None)
                self.say('error: %r' % ex)
                time.sleep(0.5)


def main():
    orig = BH.App.__init__
    # a test build for other players (tools/dev/make_autopilot.py): never update itself into the plain helper
    BH.App.check_update = lambda self, channel=None: None

    def init(self, *a, **kw):
        orig(self, *a, **kw)
        if self.esp is None:
            print('autopilot: no overlay (the game is not found?) - autopilot is off')
            return
        pilot = Pilot(self)
        pilot.say('ready; F9 in the game turns it on')
        threading.Thread(target=pilot.run, daemon=True).start()
        import atexit
        atexit.register(lambda: pilot.press(None))
        self.root.title(self.root.title() + '  [AUTOPILOT: F9]')
    BH.App.__init__ = init
    BH.main()


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()      # exe build: the planner's worker processes start through this same exe
    if '--selftest' in sys.argv:
        BH.selftest()
    else:
        main()

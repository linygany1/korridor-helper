"""Transparent, click-through overlay window over the KORRIDOR game window. Draws only; reads nothing itself.

Usage from other modules:
    ov = Overlay(root); ov.follow_game(); ov.draw(shapes)
shapes: list of ('rect', x0, y0, x1, y1, color, width) | ('line', x0, y0, x1, y1, color, width)
        | ('text', x, y, str, color, size) | ('circle', x, y, r, color, width)
        | ('box', x0, y0, x1, y1, fill, outline) a filled panel | ('image', x, y, png_path, size, bg) left-centred
          picture, its edges blended into the colour bg (the panel under it)
A shape may end with a group tag '@name' (see tag()): every group is drawn in its own layer window, so each
can have its own size (text and line width) and opacity: ov.styles = {name: (scale, opacity)}.
"""
import ctypes
import ctypes.wintypes as wt
import tkinter as tk

KEY = '#010101'          # transparent color key
user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000


def game_rect(title='KORRIDOR'):
    """Client area of the game window in screen pixels: (x, y, w, h) or None."""
    hwnd = user32.FindWindowW(None, title)
    if not hwnd or user32.IsIconic(hwnd):
        return None
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


def game_is_foreground(title='KORRIDOR'):
    return user32.GetForegroundWindow() == user32.FindWindowW(None, title)


def group_of(s):
    t = s[-1]
    return t[1:] if isinstance(t, str) and t.startswith('@') else None


def tag(shapes, group, start=0):
    """Mark untagged shapes (from index `start` on) as belonging to `group`; returns the list."""
    for i in range(start, len(shapes)):
        if group_of(shapes[i]) is None:
            shapes[i] = tuple(shapes[i]) + ('@' + group,)
    return shapes


def styled(s, scale):
    """Text size and line width of a shape times `scale` (positions stay: they are anchored to the game)."""
    if scale == 1.0:
        return s
    s = list(s)
    k = s[0]
    if k in ('text', 'textl'):
        s[5] = max(6, int(round(s[5] * scale)))
    elif k in ('rect', 'line'):
        s[6] = max(1, int(round(s[6] * scale)))
    elif k == 'circle':
        s[5] = max(1, int(round(s[5] * scale)))
    elif k == 'poly':
        s[4] = max(0, int(round(s[4] * scale)))
    elif k == 'image':
        s[4] = max(8, int(round(s[4] * scale)))
    return s


_images = {}                 # (path, size, bg) -> PhotoImage (kept alive: tkinter drops images nobody holds)


def photo(path, size, bg):
    key = (path, size, bg)
    im = _images.get(key)
    if im is None:
        try:
            from PIL import Image, ImageTk
            src = Image.open(path).convert('RGBA').resize((size, size), Image.LANCZOS)
            base = Image.new('RGBA', src.size, bg)
            base.alpha_composite(src)
            im = ImageTk.PhotoImage(base.convert('RGB'))
        except Exception:
            im = False                          # missing / broken file: draw nothing
        if len(_images) > 300:
            _images.clear()
        _images[key] = im
    return im or None


def render(c, shapes):
    """Draw shapes on a tkinter canvas (the overlay layers and the 'place the panel' window)."""
    for s in shapes:
        kind = s[0]
        if kind == 'rect':
            c.create_rectangle(s[1], s[2], s[3], s[4], outline=s[5], width=s[6])
        elif kind == 'box':
            c.create_rectangle(s[1], s[2], s[3], s[4], fill=s[5], outline=s[6], width=1)
        elif kind == 'image':
            im = photo(s[3], s[4], s[5])
            if im:
                c.create_image(s[1], s[2], image=im, anchor='w')
        elif kind == 'line':
            c.create_line(s[1], s[2], s[3], s[4], fill=s[5], width=s[6])
        elif kind == 'circle':
            c.create_oval(s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3], outline=s[4], width=s[5])
        elif kind == 'poly':                        # ('poly', [x0,y0,...], fill, outline, width, stipple)
            c.create_polygon(*s[1], fill=s[2], outline=s[3], width=s[4], stipple=s[5])
        elif kind == 'textl':                       # left-aligned text: ('textl', x, y, str, color, size)
            c.create_text(s[1] + 1, s[2] + 1, text=s[3], fill='#111111', font=('Segoe UI', s[5], 'bold'),
                          anchor='w')
            c.create_text(s[1], s[2], text=s[3], fill=s[4], font=('Segoe UI', s[5], 'bold'), anchor='w')
        elif kind == 'text':
            # dark shadow so text reads on any background (pure black would be keyed out)
            c.create_text(s[1] + 1, s[2] + 1, text=s[3], fill='#111111', font=('Segoe UI', s[5], 'bold'))
            c.create_text(s[1], s[2], text=s[3], fill=s[4], font=('Segoe UI', s[5], 'bold'))


class Layer:
    """One transparent click-through window over the game."""
    def __init__(self, master):
        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.configure(bg=KEY)
        self.win.attributes('-transparentcolor', KEY)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.win.update_idletasks()
        hwnd = user32.GetParent(self.win.winfo_id())
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
                              | WS_EX_NOACTIVATE)
        self.alpha = 1.0
        self.empty = True

    def set_alpha(self, a):
        a = max(0.1, min(1.0, a))
        if abs(a - self.alpha) > 1e-3:
            self.alpha = a
            self.win.attributes('-alpha', a)

    def draw(self, shapes):
        self.canvas.delete('all')
        self.empty = not shapes
        render(self.canvas, shapes)


class Overlay:
    """All layers over the game window. The base layer draws untagged shapes; groups get their own layer."""
    def __init__(self, master):
        self.master = master
        self.base = Layer(master)
        self.win, self.canvas = self.base.win, self.base.canvas
        self.layers = {}
        self.styles = {}                 # group -> (scale, opacity)
        self.rect = None
        self.visible = True

    def _all(self):
        return [self.base] + list(self.layers.values())

    def follow_game(self):
        r = game_rect()
        if r and r[2] > 0 and r != self.rect:
            self.rect = r
            for ly in self._all():
                ly.win.geometry('%dx%d+%d+%d' % (r[2], r[3], r[0], r[1]))
        return self.rect

    def show(self, on):
        if on != self.visible:
            self.visible = on
            for ly in self._all():
                (ly.win.deiconify if on else ly.win.withdraw)()

    def layer(self, group):
        if group is None:
            return self.base
        ly = self.layers.get(group)
        if ly is None:
            ly = self.layers[group] = Layer(self.master)
            if self.rect:
                r = self.rect
                ly.win.geometry('%dx%d+%d+%d' % (r[2], r[3], r[0], r[1]))
            if not self.visible:
                ly.win.withdraw()
        return ly

    def draw(self, shapes):
        by = {}
        for s in shapes:
            g = group_of(s)
            scale = self.styles.get(g, (1.0, 1.0))[0] if g else 1.0
            by.setdefault(g, []).append(styled(s, scale))
        for g in set(by) | {None} | set(self.layers):
            items = by.get(g, [])
            if g is not None and not items and g not in self.layers:
                continue
            ly = self.layer(g)
            if items or not ly.empty:
                ly.draw(items)
            if g is not None:
                ly.set_alpha(self.styles.get(g, (1.0, 1.0))[1])


if __name__ == '__main__':
    # visual self-test: frame + crosshair over the game window for 5 seconds
    root = tk.Tk()
    root.withdraw()
    ov = Overlay(root)
    r = ov.follow_game()
    print('game rect', r)
    if r:
        w, h = r[2], r[3]
        ov.draw([('rect', 4, 4, w - 4, h - 4, '#7bd88f', 3), ('line', w / 2 - 30, h / 2, w / 2 + 30, h / 2, '#ffcc66', 2),
                 ('line', w / 2, h / 2 - 30, w / 2, h / 2 + 30, '#ffcc66', 2),
                 ('text', w / 2, 40, 'KORRIDOR overlay test', '#ffcc66', 16)])
    root.after(5000, root.destroy)
    root.mainloop()

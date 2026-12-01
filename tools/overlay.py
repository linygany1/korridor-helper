"""Transparent, click-through overlay window over the KORRIDOR game window. Draws only; reads nothing itself.

Usage from other modules:
    ov = Overlay(root); ov.follow_game(); ov.draw(shapes)
shapes: list of ('rect', x0, y0, x1, y1, color, width) | ('line', x0, y0, x1, y1, color, width)
        | ('text', x, y, str, color, size) | ('circle', x, y, r, color, width)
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


class Overlay:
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
        self.rect = None
        self.visible = True

    def follow_game(self):
        r = game_rect()
        if r and r[2] > 0 and r != self.rect:
            self.rect = r
            self.win.geometry('%dx%d+%d+%d' % (r[2], r[3], r[0], r[1]))
        return self.rect

    def show(self, on):
        if on != self.visible:
            self.visible = on
            (self.win.deiconify if on else self.win.withdraw)()

    def draw(self, shapes):
        c = self.canvas
        c.delete('all')
        for s in shapes:
            kind = s[0]
            if kind == 'rect':
                c.create_rectangle(s[1], s[2], s[3], s[4], outline=s[5], width=s[6])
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

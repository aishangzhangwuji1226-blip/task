"""
倒计时 - Windows 10 桌面倒计时小工具
仅依赖 Python 自带的 tkinter，无需安装任何第三方库。
运行：python countdown.py
打包：pip install pyinstaller  然后  pyinstaller -F -w countdown.py
"""
import ctypes
import math
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta

try:
    import winsound
except ImportError:  # 非 Windows 环境
    winsound = None

# Win10 高分屏下保持清晰
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

# ---------- 配色 ----------
BG = "#0f172a"
CARD = "#1e293b"
BORDER = "#334155"
FG = "#e2e8f0"
MUTED = "#94a3b8"
BLUE = "#38bdf8"
GREEN = "#34d399"
YELLOW = "#fbbf24"
RED = "#f87171"
BTN_MAIN = "#0ea5e9"
BTN_MAIN_H = "#38bdf8"
BTN_PAUSE = "#f59e0b"
BTN_PAUSE_H = "#fbbf24"
BTN_DONE = "#ef4444"
BTN_DONE_H = "#f87171"

UI_FONT = "Microsoft YaHei UI"
SIZE = 300  # 圆环画布大小
RING_W = 14


class FlatButton(tk.Label):
    """带悬停效果的扁平按钮"""

    def __init__(self, master, text, command, bg, hover, fg="#ffffff",
                 font=(UI_FONT, 11, "bold"), padx=18, pady=8):
        super().__init__(master, text=text, bg=bg, fg=fg, font=font,
                         padx=padx, pady=pady, cursor="hand2")
        self._bg, self._hover, self._cmd = bg, hover, command
        self.bind("<Enter>", lambda e: self.config(bg=self._hover))
        self.bind("<Leave>", lambda e: self.config(bg=self._bg))
        self.bind("<Button-1>", lambda e: self._cmd())

    def restyle(self, text, bg, hover):
        self._bg, self._hover = bg, hover
        self.config(text=text, bg=bg)


class CountdownApp:
    def __init__(self, root):
        self.root = root
        root.title("倒计时")
        root.configure(bg=BG)
        root.geometry("400x680")
        root.resizable(False, False)

        self.state = "idle"  # idle / running / paused / done
        self.total = 0.0
        self.remaining = 0.0
        self.end = 0.0
        self.pinned = False

        self.h = tk.StringVar(value="00")
        self.m = tk.StringVar(value="05")
        self.s = tk.StringVar(value="00")

        self.build_ui()
        root.bind("<Return>", lambda e: self.on_main())
        root.bind("<Escape>", lambda e: self.reset())
        self.tick()

    # ---------- 界面 ----------
    def build_ui(self):
        tk.Label(self.root, text="倒 计 时", bg=BG, fg=MUTED,
                 font=(UI_FONT, 13, "bold")).pack(pady=(22, 4))

        self.canvas = tk.Canvas(self.root, width=SIZE, height=SIZE, bg=BG,
                                highlightthickness=0)
        self.canvas.pack(pady=6)

        # 时分秒输入
        box = tk.Frame(self.root, bg=BG)
        box.pack(pady=(14, 6))
        self.spins = []
        for i, (var, hi) in enumerate(((self.h, 99), (self.m, 59), (self.s, 59))):
            sp = tk.Spinbox(
                box, from_=0, to=hi, wrap=True, width=3, textvariable=var,
                format="%02.0f", justify="center", font=("Consolas", 22, "bold"),
                bg=CARD, fg=FG, insertbackground=FG, buttonbackground=CARD,
                disabledbackground=BG, disabledforeground=MUTED,
                relief="flat", highlightthickness=1,
                highlightbackground=BORDER, highlightcolor=BLUE)
            sp.grid(row=0, column=i * 2)
            self.spins.append(sp)
            if i < 2:
                tk.Label(box, text=":", bg=BG, fg=MUTED,
                         font=("Consolas", 22, "bold")).grid(row=0, column=i * 2 + 1, padx=4)
        lab = tk.Frame(box, bg=BG)
        for i, t in enumerate(("时", "分", "秒")):
            tk.Label(box, text=t, bg=BG, fg=MUTED, font=(UI_FONT, 9)).grid(
                row=1, column=i * 2)

        # 快捷预设
        presets = tk.Frame(self.root, bg=BG)
        presets.pack(pady=(12, 4))
        for text, (hh, mm, ss) in (("1分", (0, 1, 0)), ("5分", (0, 5, 0)),
                                   ("10分", (0, 10, 0)), ("25分", (0, 25, 0)),
                                   ("1小时", (1, 0, 0))):
            FlatButton(presets, text, lambda a=(hh, mm, ss): self.set_time(*a),
                       CARD, BORDER, fg=FG, font=(UI_FONT, 10),
                       padx=11, pady=5).pack(side="left", padx=4)

        # 控制按钮
        ctrl = tk.Frame(self.root, bg=BG)
        ctrl.pack(pady=(22, 8))
        self.main_btn = FlatButton(ctrl, "开始", self.on_main, BTN_MAIN, BTN_MAIN_H,
                                   font=(UI_FONT, 13, "bold"), padx=42, pady=10)
        self.main_btn.pack(side="left", padx=8)
        FlatButton(ctrl, "重置", self.reset, CARD, BORDER, fg=FG,
                   font=(UI_FONT, 13), padx=30, pady=10).pack(side="left", padx=8)

        self.pin_lbl = tk.Label(self.root, text="📌 窗口置顶：关", bg=BG, fg=MUTED,
                                font=(UI_FONT, 10), cursor="hand2")
        self.pin_lbl.pack(pady=(14, 0))
        self.pin_lbl.bind("<Button-1>", lambda e: self.toggle_pin())

    # ---------- 逻辑 ----------
    def read_inputs(self):
        def num(v, hi):
            try:
                return max(0, min(hi, int(float(v.get()))))
            except ValueError:
                return 0
        return num(self.h, 99) * 3600 + num(self.m, 59) * 60 + num(self.s, 59)

    def set_time(self, h, m, s):
        self.reset()
        self.h.set(f"{h:02d}")
        self.m.set(f"{m:02d}")
        self.s.set(f"{s:02d}")

    def set_inputs_enabled(self, enabled):
        for sp in self.spins:
            sp.config(state="normal" if enabled else "disabled")

    def on_main(self):
        if self.state == "idle":
            secs = self.read_inputs()
            if secs <= 0:
                return
            self.total = self.remaining = float(secs)
            self.end = time.monotonic() + self.remaining
            self.state = "running"
            self.set_inputs_enabled(False)
        elif self.state == "running":
            self.state = "paused"
        elif self.state == "paused":
            self.end = time.monotonic() + self.remaining
            self.state = "running"
        elif self.state == "done":
            self.reset()
            return
        self.refresh_button()

    def reset(self):
        self.state = "idle"
        self.total = self.remaining = 0.0
        self.set_inputs_enabled(True)
        self.root.title("倒计时")
        self.refresh_button()

    def finish(self):
        self.state = "done"
        self.remaining = 0
        self.refresh_button()
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        if not self.pinned:
            self.root.after(1500, lambda: self.root.attributes("-topmost", False))
        self.root.title("时间到！")
        threading.Thread(target=self.alarm, daemon=True).start()

    @staticmethod
    def alarm():
        if winsound:
            for _ in range(3):
                for f in (880, 1175, 1568):
                    winsound.Beep(f, 180)
                time.sleep(0.35)

    def refresh_button(self):
        if self.state == "running":
            self.main_btn.restyle("暂停", BTN_PAUSE, BTN_PAUSE_H)
        elif self.state == "paused":
            self.main_btn.restyle("继续", BTN_MAIN, BTN_MAIN_H)
        elif self.state == "done":
            self.main_btn.restyle("确定", BTN_DONE, BTN_DONE_H)
        else:
            self.main_btn.restyle("开始", BTN_MAIN, BTN_MAIN_H)

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.root.attributes("-topmost", self.pinned)
        self.pin_lbl.config(text=f"📌 窗口置顶：{'开' if self.pinned else '关'}",
                            fg=BLUE if self.pinned else MUTED)

    # ---------- 绘制 ----------
    @staticmethod
    def fmt(secs):
        secs = int(math.ceil(secs - 1e-9))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def tick(self):
        if self.state == "running":
            self.remaining = self.end - time.monotonic()
            if self.remaining <= 0:
                self.finish()
            else:
                self.root.title(f"{self.fmt(self.remaining)} - 倒计时")
        self.draw()
        self.root.after(50, self.tick)

    def draw(self):
        c = self.canvas
        c.delete("all")
        cx = cy = SIZE / 2
        r = SIZE / 2 - 22
        box = (cx - r, cy - r, cx + r, cy + r)

        if self.state == "idle":
            shown, frac = self.read_inputs(), 1.0
            sub, color = "准备就绪", BLUE
        elif self.state == "done":
            shown, frac = 0, 1.0
            blink = int(time.time() * 2) % 2 == 0
            sub, color = "时间到！", (RED if blink else CARD)
        else:
            shown = self.remaining
            frac = max(0.0, min(1.0, self.remaining / self.total))
            color = GREEN if frac > 0.5 else (YELLOW if frac > 0.2 else RED)
            if self.state == "paused":
                sub = "已暂停"
            else:
                eta = datetime.now() + timedelta(seconds=self.remaining)
                sub = f"预计 {eta:%H:%M:%S} 结束"

        # 底环
        c.create_oval(*box, outline=CARD, width=RING_W)
        # 进度环：从12点方向顺时针
        if frac >= 0.9999:
            c.create_oval(*box, outline=color, width=RING_W)
        elif frac > 0:
            c.create_arc(*box, start=90, extent=-360 * frac, style="arc",
                         outline=color, width=RING_W)

        c.create_text(cx, cy - 12, text=self.fmt(shown) if self.state != "idle"
                      else self.fmt_idle(shown),
                      fill=FG, font=("Consolas", 46, "bold"))
        c.create_text(cx, cy + 40, text=sub, fill=MUTED, font=(UI_FONT, 11))

    def fmt_idle(self, secs):
        # 待机时直接按设置值显示（不做向上取整）
        h, rem = divmod(int(secs), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


if __name__ == "__main__":
    root = tk.Tk()
    CountdownApp(root)
    root.mainloop()

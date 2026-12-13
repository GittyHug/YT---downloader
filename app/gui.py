import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageDraw

from app.downloader import download_media, ffmpeg_available, parse_time
from app.preview import fetch_preview, format_bytes, video_size_estimate
from app.settings import load_settings, save_settings
from app.validators import folder_is_writable, is_youtube_link

# Palette: warm graphite with one vermilion accent. The accent is only used for the
# main button, the progress ticks and the trim switch, so it always means "this is live".
INK = "#16181d"
PANEL = "#1f2228"
RAISED = "#2a2e36"
EDGE = "#343944"
SELECTED = "#3d4350"
TEXT = "#eceff4"
MUTED = "#8c93a1"
ACCENT = "#ff5b3a"
ACCENT_HOVER = "#e84b2b"
ON_ACCENT = "#1b0c08"
TICK_OFF = "#2e323b"
GOOD = "#5fd3a1"
GOOD_BG = "#1b2d27"
GOOD_BG_HOVER = "#23382f"
BAD = "#ff9a8a"

TITLE_FONT = "Bahnschrift"
BODY_FONT = "Segoe UI"

STAGE_W, STAGE_H = 480, 270
RIGHT_W = 330

AUDIO_FORMATS = ["MP3", "M4A", "WAV"]
VIDEO_FORMATS = ["MP4", "MKV"]
AUDIO_QUALITIES = ["128", "192", "320"]
VIDEO_QUALITIES = ["1080p", "720p", "480p", "Best"]

EMPTY_STAGE = "Copy a YouTube link and it appears here."

ctk.set_appearance_mode("dark")


# ---------- small helpers ----------

def clean_error(message: str) -> str:
    """Remove the colour codes yt-dlp puts in its error text."""
    return re.sub(r"\x1b\[[0-9;]*m", "", message).strip()


def format_eta(seconds) -> str:
    """Turn a number of seconds into 45s, 3m 05s, or 1h 02m."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def short_path(path: str) -> str:
    """Show only the last two folders, like ...\\Music\\YT Audio."""
    parts = [p for p in re.split(r"[\\/]+", path) if p]
    if len(parts) <= 2:
        return path
    return "...\\" + "\\".join(parts[-2:])


def rounded(image, radius: int):
    """Give a picture rounded corners."""
    image = image.convert("RGBA")
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, image.width - 1, image.height - 1), radius=radius, fill=255
    )
    image.putalpha(mask)
    return image


def round_rect(canvas, x0, y0, x1, y1, r, **kw):
    """Draw a rounded rectangle on a canvas."""
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    points = [
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
        x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
        x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
    ]
    return canvas.create_polygon(points, smooth=True, **kw)


class ActionButton(tk.Canvas):
    """
    The big button. It starts as Download, turns into the progress display while a
    download runs (what has downloaded, the speed, and a row of ticks that light up),
    and ends as "Saved. Open folder".
    """

    HEIGHT = 70
    TICKS = 46
    SWEEP = 7

    def __init__(self, master, command):
        super().__init__(master, height=self.HEIGHT, bg=INK, highlightthickness=0)
        self.command = command
        self.kind = "idle"  # idle, busy or done
        self.main = "Download"
        self.sub = ""
        self.fraction = None  # None means unknown, so the light sweeps
        self.hover = False
        self.phase = 0
        self._job = None
        self.configure(cursor="hand2")
        self.bind("<Configure>", lambda event: self.draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)

    # --- states ---

    def show_idle(self, text="Download"):
        self.kind, self.main, self.sub, self.fraction = "idle", text, "", None
        self._stop()
        self.configure(cursor="hand2")
        self.draw()

    def show_busy(self, main, sub=""):
        self.kind, self.main, self.sub, self.fraction = "busy", main, sub, None
        self.configure(cursor="arrow")
        self._animate()
        self.draw()

    def show_done(self, text):
        self.kind, self.main, self.sub, self.fraction = "done", text, "", None
        self._stop()
        self.configure(cursor="hand2")
        self.draw()

    def set_texts(self, main, sub=""):
        self.main, self.sub = main, sub
        self.draw()

    def set_fraction(self, fraction):
        self.fraction = fraction
        if fraction is None:
            self._animate()
        self.draw()

    # --- animation for when progress is unknown ---

    def _animate(self):
        if self._job is None:
            self._tick()

    def _tick(self):
        if self.kind != "busy" or self.fraction is not None:
            self._job = None
            return
        self.phase = (self.phase + 1) % (self.TICKS + self.SWEEP)
        self.draw()
        self._job = self.after(45, self._tick)

    def _stop(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    # --- mouse ---

    def _enter(self, event):
        self.hover = True
        self.draw()

    def _leave(self, event):
        self.hover = False
        self.draw()

    def _click(self, event):
        if self.kind in ("idle", "done"):
            self.command(self.kind)

    # --- drawing ---

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 40:
            return

        if self.kind == "idle":
            fill = ACCENT_HOVER if self.hover else ACCENT
            round_rect(self, 1, 1, w - 1, h - 1, 16, fill=fill, outline="")
            self.create_text(
                w / 2, h / 2, text=self.main, fill=ON_ACCENT, font=(BODY_FONT, 17, "bold")
            )
        elif self.kind == "done":
            fill = GOOD_BG_HOVER if self.hover else GOOD_BG
            round_rect(self, 1, 1, w - 1, h - 1, 16, fill=fill, outline=GOOD)
            self.create_text(
                w / 2, h / 2, text=self.main, fill=GOOD, font=(BODY_FONT, 16, "bold")
            )
        else:
            round_rect(self, 1, 1, w - 1, h - 1, 16, fill=PANEL, outline=EDGE)
            if self.sub:
                self.create_text(
                    w / 2, 20, text=self.main, fill=TEXT, font=(BODY_FONT, 14, "bold")
                )
                self.create_text(
                    w / 2, 40, text=self.sub, fill=MUTED, font=(BODY_FONT, 11)
                )
            else:
                self.create_text(
                    w / 2, 28, text=self.main, fill=TEXT, font=(BODY_FONT, 14, "bold")
                )
            self._draw_ticks(w, h)

    def _draw_ticks(self, w, h):
        left, right = 20, w - 20
        gap = 3
        tick = (right - left - gap * (self.TICKS - 1)) / self.TICKS
        if tick < 1:
            return
        if self.fraction is None:
            first = self.phase - self.SWEEP
            lit = set(range(max(first, 0), min(self.phase, self.TICKS)))
        else:
            lit = set(range(int(round(self.fraction * self.TICKS))))
        for i in range(self.TICKS):
            x0 = left + i * (tick + gap)
            colour = ACCENT if i in lit else TICK_OFF
            self.create_rectangle(x0, h - 20, x0 + tick, h - 11, fill=colour, outline="")


# ---------- the window ----------

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("YT Downloader")
        self.geometry("900x620")
        self.minsize(860, 600)
        self.configure(fg_color=INK)
        self.after(250, self.set_icon)

        saved = load_settings()
        self.folder = tk.StringVar(value=saved["folder"])
        self.mode = tk.StringVar(value="Video" if saved.get("mode") == "video" else "Audio")
        self.choices = {
            "Audio": {
                "fmt": str(saved["format"]).upper(),
                "quality": str(saved.get("quality", "192")),
            },
            "Video": {
                "fmt": str(saved.get("video_format", "mp4")).upper(),
                "quality": str(saved.get("video_quality", "1080p")),
            },
        }
        self.fmt = tk.StringVar(value=self.choices[self.mode.get()]["fmt"])
        self.quality = tk.StringVar(value=self.choices[self.mode.get()]["quality"])
        self.trim_on = tk.BooleanVar(value=False)

        self.busy = False
        self.last_clip = None  # the last link auto-filled or downloaded
        self.preview_job = None
        self.preview_url = None
        self.preview_token = 0
        self.preview_data = None
        self.preview_is_playlist = False

        blank = rounded(Image.new("RGBA", (STAGE_W, STAGE_H), PANEL), 16)
        self.blank_stage = ctk.CTkImage(light_image=blank, dark_image=blank, size=(STAGE_W, STAGE_H))
        self.stage_ref = self.blank_stage

        self.build()
        self.bind("<Return>", lambda event: self.start())
        self.bind("<Escape>", lambda event: self.clear_link())
        self.bind("<FocusIn>", self.on_focus)
        self.after(400, self.autofill)

    # ---------- layout ----------

    def build(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=28, pady=26)

        # Link bar
        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x")
        self.url_entry = ctk.CTkEntry(
            top, height=52, corner_radius=14, border_width=1,
            fg_color=PANEL, border_color=EDGE, text_color=TEXT,
            placeholder_text="Paste a YouTube link", font=(BODY_FONT, 15),
        )
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.bind("<KeyRelease>", lambda event: self.schedule_preview(700))
        ctk.CTkButton(
            top, text="Paste", width=92, height=52, corner_radius=14,
            fg_color=PANEL, hover_color=RAISED, border_width=1, border_color=EDGE,
            text_color=TEXT, font=(BODY_FONT, 14), command=self.paste,
        ).pack(side="left", padx=(10, 0))

        body = ctk.CTkFrame(wrap, fg_color="transparent")
        body.pack(fill="both", expand=True, pady=(20, 0))

        # Left: the stage
        left = ctk.CTkFrame(body, fg_color="transparent", width=STAGE_W)
        left.pack(side="left", anchor="n")
        self.stage = ctk.CTkLabel(
            left, text=EMPTY_STAGE, image=self.blank_stage, compound="center",
            width=STAGE_W, height=STAGE_H, fg_color="transparent",
            text_color=MUTED, font=(BODY_FONT, 15),
        )
        self.stage.pack()
        self.card_title = ctk.CTkLabel(
            left, text="", anchor="w", justify="left", wraplength=STAGE_W,
            font=(BODY_FONT, 18, "bold"), text_color=TEXT,
        )
        self.card_title.pack(fill="x", pady=(14, 0))
        self.card_meta = ctk.CTkLabel(
            left, text="", anchor="w", font=(BODY_FONT, 13), text_color=MUTED,
        )
        self.card_meta.pack(fill="x", pady=(2, 0))
        self.card_extra = ctk.CTkLabel(
            left, text="", anchor="w", font=(TITLE_FONT, 15, "bold"), text_color=TEXT,
        )
        self.card_extra.pack(fill="x", pady=(4, 0))

        # Right: controls
        right = ctk.CTkFrame(body, fg_color="transparent", width=RIGHT_W)
        right.pack(side="left", fill="both", expand=True, padx=(28, 0))

        # The button and status sit at the bottom
        bottom = ctk.CTkFrame(right, fg_color="transparent")
        bottom.pack(side="bottom", fill="x")
        self.status = ctk.CTkLabel(
            bottom, text="", anchor="w", justify="left", wraplength=RIGHT_W - 8,
            font=(BODY_FONT, 12), text_color=MUTED,
        )
        self.status.pack(side="bottom", fill="x", pady=(8, 0))
        self.btn = ActionButton(bottom, self.on_action)
        self.btn.pack(side="bottom", fill="x")

        audio = self.mode.get() == "Audio"

        ctk.CTkSegmentedButton(
            right, values=["Audio", "Video"], variable=self.mode, command=self.on_mode,
            height=42, font=(BODY_FONT, 15, "bold"), text_color=TEXT,
            fg_color=PANEL, selected_color=SELECTED, selected_hover_color=SELECTED,
            unselected_color=PANEL, unselected_hover_color=RAISED,
        ).pack(fill="x")

        ctk.CTkLabel(
            right, text="Format", anchor="w", font=(BODY_FONT, 12), text_color=MUTED,
        ).pack(fill="x", pady=(20, 6))
        self.fmt_buttons = ctk.CTkSegmentedButton(
            right, values=AUDIO_FORMATS if audio else VIDEO_FORMATS, variable=self.fmt,
            height=36, font=(BODY_FONT, 13), text_color=TEXT,
            fg_color=PANEL, selected_color=SELECTED, selected_hover_color=SELECTED,
            unselected_color=PANEL, unselected_hover_color=RAISED,
        )
        self.fmt_buttons.pack(fill="x")

        self.quality_label = ctk.CTkLabel(
            right, text="Quality (kbps)" if audio else "Resolution", anchor="w",
            font=(BODY_FONT, 12), text_color=MUTED,
        )
        self.quality_label.pack(fill="x", pady=(16, 6))
        self.quality_buttons = ctk.CTkSegmentedButton(
            right, values=AUDIO_QUALITIES if audio else VIDEO_QUALITIES,
            variable=self.quality, command=lambda value: self.refresh_size(),
            height=36, font=(BODY_FONT, 13), text_color=TEXT,
            fg_color=PANEL, selected_color=SELECTED, selected_hover_color=SELECTED,
            unselected_color=PANEL, unselected_hover_color=RAISED,
        )
        self.quality_buttons.pack(fill="x")

        # Trim: a switch, with the time boxes only shown when it is on
        self.trim_header = ctk.CTkFrame(right, fg_color="transparent")
        self.trim_header.pack(fill="x", pady=(20, 0))
        ctk.CTkSwitch(
            self.trim_header, text="Trim to a section", variable=self.trim_on,
            command=self.toggle_trim, font=(BODY_FONT, 13), text_color=TEXT,
            fg_color=EDGE, progress_color=ACCENT, button_color=TEXT, button_hover_color=TEXT,
        ).pack(side="left")

        self.trim_row = ctk.CTkFrame(right, fg_color="transparent")
        ctk.CTkLabel(
            self.trim_row, text="From", font=(BODY_FONT, 12), text_color=MUTED,
        ).pack(side="left", padx=(0, 8))
        self.start_entry = ctk.CTkEntry(
            self.trim_row, width=84, height=34, corner_radius=10, border_width=1,
            placeholder_text="0:00", fg_color=PANEL, border_color=EDGE,
            text_color=TEXT, font=(BODY_FONT, 13),
        )
        self.start_entry.pack(side="left")
        ctk.CTkLabel(
            self.trim_row, text="to", font=(BODY_FONT, 12), text_color=MUTED,
        ).pack(side="left", padx=(14, 8))
        self.end_entry = ctk.CTkEntry(
            self.trim_row, width=84, height=34, corner_radius=10, border_width=1,
            placeholder_text="end", fg_color=PANEL, border_color=EDGE,
            text_color=TEXT, font=(BODY_FONT, 13),
        )
        self.end_entry.pack(side="left")

        # Where files go
        folder_box = ctk.CTkFrame(right, fg_color="transparent")
        folder_box.pack(fill="x", pady=(20, 0))
        ctk.CTkLabel(
            folder_box, text="Saving to", anchor="w", font=(BODY_FONT, 12), text_color=MUTED,
        ).pack(fill="x")
        path_row = ctk.CTkFrame(folder_box, fg_color="transparent")
        path_row.pack(fill="x", pady=(4, 0))
        self.folder_label = ctk.CTkLabel(
            path_row, text=short_path(self.folder.get()), anchor="w",
            font=(BODY_FONT, 13), text_color=TEXT,
        )
        self.folder_label.pack(side="left", fill="x", expand=True)
        for label, command in (("Change", self.pick_folder), ("Open", self.open_folder)):
            ctk.CTkButton(
                path_row, text=label, width=64, height=28, corner_radius=8,
                fg_color="transparent", hover_color=RAISED, border_width=1,
                border_color=EDGE, text_color=TEXT, font=(BODY_FONT, 12), command=command,
            ).pack(side="left", padx=(6, 0))

    # ---------- small helpers ----------

    def set_status(self, text: str, colour: str = MUTED) -> None:
        self.status.configure(text=text, text_color=colour)

    def on_action(self, state: str) -> None:
        """The big button was clicked."""
        if state == "done":
            self.open_folder()
        else:
            self.start()

    def on_mode(self, new_mode: str) -> None:
        """Audio or Video was clicked: keep the old mode's picks, load the new mode's."""
        old_mode = "Video" if new_mode == "Audio" else "Audio"
        self.choices[old_mode] = {"fmt": self.fmt.get(), "quality": self.quality.get()}
        self.fmt.set(self.choices[new_mode]["fmt"])
        self.quality.set(self.choices[new_mode]["quality"])

        audio = new_mode == "Audio"
        self.fmt_buttons.configure(values=AUDIO_FORMATS if audio else VIDEO_FORMATS)
        self.fmt_buttons.set(self.fmt.get())
        self.quality_buttons.configure(values=AUDIO_QUALITIES if audio else VIDEO_QUALITIES)
        self.quality_buttons.set(self.quality.get())
        self.quality_label.configure(text="Quality (kbps)" if audio else "Resolution")
        self.refresh_size()

    def toggle_trim(self) -> None:
        if self.trim_on.get():
            self.trim_row.pack(fill="x", pady=(8, 0), after=self.trim_header)
        else:
            self.trim_row.pack_forget()

    def refresh_size(self) -> None:
        """Show the length and the estimated download size for the current mode."""
        data = self.preview_data
        if not data or data["count"]:
            return
        if self.mode.get() == "Video":
            size = video_size_estimate(data, self.quality.get())
        else:
            size = data.get("size")
        extra = data["duration"]
        if size:
            extra += "    About " + format_bytes(size) + " to download"
        self.card_extra.configure(text=extra.strip())

    def set_icon(self) -> None:
        """Use assets/icon.ico for the window, both from source and inside the exe."""
        root = getattr(
            sys, "_MEIPASS",
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        try:
            self.iconbitmap(os.path.join(root, "assets", "icon.ico"))
        except Exception:
            pass

    def autofill(self) -> None:
        """If the box is empty and a new YouTube link is on the clipboard, fill it in."""
        if self.busy or self.url_entry.get().strip():
            return
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return
        if text and text != self.last_clip and is_youtube_link(text):
            self.url_entry.insert(0, text)
            self.last_clip = text
            self.schedule_preview(100)

    def on_focus(self, event) -> None:
        if event.widget is self:
            self.autofill()

    def clear_link(self) -> None:
        if self.busy:
            return
        self.url_entry.delete(0, "end")
        self.reset_preview()
        self.set_status("")

    def paste(self) -> None:
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            text = ""
        if text:
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, text)
            self.last_clip = text
            self.schedule_preview(100)

    def pick_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.folder.get())
        if chosen:
            self.folder.set(chosen)
            self.folder_label.configure(text=short_path(chosen))

    def open_folder(self) -> None:
        folder = self.folder.get().strip()
        if not folder_is_writable(folder):
            self.set_status("That folder can't be opened. Pick another one with Change.", BAD)
            return
        if sys.platform.startswith("win"):
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    # ---------- preview stage ----------

    def schedule_preview(self, delay: int = 700) -> None:
        """Wait until typing or pasting stops, then look the link up."""
        if self.btn.kind == "done":
            self.btn.show_idle("Download")
            self.set_status("")
        if self.preview_job is not None:
            self.after_cancel(self.preview_job)
        self.preview_job = self.after(delay, self.load_preview)

    def show_stage(self, text: str) -> None:
        """Show a message on the empty stage."""
        self.stage_ref = self.blank_stage
        self.stage.configure(image=self.blank_stage, text=text)
        self.card_title.configure(text="")
        self.card_meta.configure(text="")
        self.card_extra.configure(text="")

    def load_preview(self) -> None:
        self.preview_job = None
        url = self.url_entry.get().strip()
        if not url or not is_youtube_link(url):
            if self.preview_url is not None or not url:
                self.reset_preview()
            return
        if url == self.preview_url:
            return

        self.preview_url = url
        self.preview_data = None
        self.preview_is_playlist = False
        self.preview_token += 1
        token = self.preview_token
        self.show_stage("Looking up this link...")
        threading.Thread(target=self.preview_worker, args=(url, token), daemon=True).start()

    def preview_worker(self, url: str, token: int) -> None:
        try:
            data = fetch_preview(url)
        except Exception:
            data = None
        self.after(0, self.show_preview, data, token)

    def show_preview(self, data, token: int) -> None:
        if token != self.preview_token:
            return  # a newer link was pasted while this one was loading

        self.preview_is_playlist = bool(data and data["count"])
        self.preview_data = data

        if data is None:
            self.show_stage("Couldn't load a preview.\nYou can still download this link.")
            return

        if data["image"] is not None:
            picture = data["image"].resize((STAGE_W, STAGE_H), Image.LANCZOS)
            picture = rounded(picture, 16)
            image = ctk.CTkImage(light_image=picture, dark_image=picture, size=(STAGE_W, STAGE_H))
            self.stage_ref = image
            self.stage.configure(image=image, text="")
        else:
            self.stage_ref = self.blank_stage
            self.stage.configure(image=self.blank_stage, text="No picture for this one")

        title = data["title"]
        if len(title) > 100:
            title = title[:97] + "..."
        self.card_title.configure(text=title)
        self.card_meta.configure(text=data["channel"])
        if data["count"]:
            self.card_extra.configure(text=f"{data['count']} videos in this playlist")
        else:
            self.refresh_size()

    def reset_preview(self) -> None:
        self.preview_url = None
        self.preview_data = None
        self.preview_is_playlist = False
        self.preview_token += 1
        self.show_stage(EMPTY_STAGE)

    # ---------- download flow ----------

    def start(self) -> None:
        if self.busy:
            return

        url = self.url_entry.get().strip()
        if not url:
            self.set_status("Paste a YouTube link first.", BAD)
            return
        if not is_youtube_link(url):
            self.set_status(
                "That doesn't look like a YouTube link. Copy it from the video's Share button.", BAD
            )
            return
        folder = self.folder.get().strip()
        if not folder_is_writable(folder):
            self.set_status("Can't save to that folder. Pick another one with Change.", BAD)
            return
        if not ffmpeg_available():
            self.set_status(
                "FFmpeg wasn't found. Put ffmpeg.exe and ffprobe.exe in the same folder "
                "as this app, or install FFmpeg on your PC.",
                BAD,
            )
            return

        mode = self.mode.get().lower()
        fmt = self.fmt.get().lower()
        quality = self.quality.get()

        start = end = None
        if self.trim_on.get():
            if self.preview_is_playlist:
                self.set_status(
                    "Trim works on one video at a time. Use a single video link, or turn Trim off.",
                    BAD,
                )
                return
            start_text = self.start_entry.get().strip()
            end_text = self.end_entry.get().strip()
            start = parse_time(start_text) if start_text else 0.0
            end = parse_time(end_text) if end_text else None
            if start is None or (end_text and end is None):
                self.set_status("Can't read that time. Use minutes:seconds, like 1:30.", BAD)
                return
            if end is not None and end <= start:
                self.set_status("The end time has to come after the start time.", BAD)
                return

        self.choices[self.mode.get()] = {"fmt": self.fmt.get(), "quality": self.quality.get()}
        audio_pick, video_pick = self.choices["Audio"], self.choices["Video"]
        save_settings(
            folder, audio_pick["fmt"].lower(), audio_pick["quality"],
            mode, video_pick["fmt"].lower(), video_pick["quality"],
        )

        trimming = (start or 0) > 0 or end is not None
        self.busy = True
        self.set_status("")
        if trimming:
            self.btn.show_busy("Cutting that section", "Clips have no exact progress, so give it a moment.")
        else:
            self.btn.show_busy("Starting...")
        threading.Thread(
            target=self.worker, args=(url, folder, mode, fmt, quality, start, end), daemon=True
        ).start()

    def worker(self, url, folder, mode, fmt, quality, start=None, end=None) -> None:
        try:
            download_media(
                url, folder, mode, fmt, quality, start=start, end=end,
                on_progress=lambda p: self.after(0, self.show_progress, p),
                on_status=lambda s: self.after(0, self.show_phase, s),
                on_stats=lambda s: self.after(0, self.show_stats, s),
            )
            self.after(0, self.finish, url, None)
        except Exception as e:
            self.after(0, self.finish, url, clean_error(str(e)))

    def show_progress(self, percent: float) -> None:
        self.btn.set_fraction(percent / 100)

    def show_phase(self, text: str) -> None:
        """A step with no exact progress, like converting or joining."""
        self.btn.set_fraction(None)
        self.btn.set_texts(text, "")

    def show_stats(self, stats: dict) -> None:
        """Show how much has downloaded, how much is needed, speed and time left."""
        done = format_bytes(stats["downloaded"])
        if stats["total"]:
            main = f"{done} of {format_bytes(stats['total'])}"
        else:
            main = f"{done} so far"
        bits = []
        if stats.get("count") and stats["count"] > 1 and stats.get("index"):
            bits.append(f"Video {stats['index']} of {stats['count']}")
        if stats.get("speed"):
            bits.append(f"{format_bytes(stats['speed'])}/s")
        if stats.get("eta") is not None:
            bits.append(f"about {format_eta(stats['eta'])} left")
        self.btn.set_texts(main, ", ".join(bits))

    def finish(self, url: str, error) -> None:
        self.busy = False
        self.last_clip = url
        if error:
            self.btn.show_idle("Download")
            self.set_status(error, BAD)
            return
        self.btn.show_done("Saved. Open folder")
        self.set_status("Saved to " + self.folder.get(), MUTED)
        self.url_entry.delete(0, "end")
        self.reset_preview()
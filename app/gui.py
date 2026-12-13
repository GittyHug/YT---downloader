import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from app.downloader import download_media, parse_time
from app.preview import fetch_preview, format_bytes, video_size_estimate
from app.settings import load_settings, save_settings
from app.validators import folder_is_writable, is_youtube_link

# Palette: studio-console slate with one amber accent (the level meter and the Download button).
INK = "#171d2a"
PANEL = "#202939"
EDGE = "#33405a"
SELECTED = "#475a85"
TEXT = "#e8ecf4"
MUTED = "#8e9ab3"
AMBER = "#ffb23e"
AMBER_DARK = "#e39a2a"
METER_OFF = "#2b3550"
GREEN = "#6fd6a0"
RED = "#ff7a7a"

TITLE_FONT = "Bahnschrift"
BODY_FONT = "Segoe UI"
SEGMENTS = 36
THUMB_W, THUMB_H = 160, 90

AUDIO_FORMATS = ["MP3", "M4A", "WAV"]
VIDEO_FORMATS = ["MP4", "MKV"]
AUDIO_QUALITIES = ["128", "192", "320"]
VIDEO_QUALITIES = ["1080p", "720p", "480p", "Best"]

EMPTY_LOG = "Nothing yet. Finished downloads show up here."
EMPTY_TITLE = "No video yet"
EMPTY_META = "Paste a link and the video shows up here."

ctk.set_appearance_mode("dark")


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


class Meter(tk.Canvas):
    """A segmented level meter that fills as the download moves along."""

    def __init__(self, master):
        super().__init__(master, height=26, bg=INK, highlightthickness=0)
        self.value = 0.0
        self.bind("<Configure>", lambda event: self.draw())

    def set(self, fraction: float) -> None:
        self.value = max(0.0, min(1.0, fraction))
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        if width < 40:
            return
        gap = 3
        bar = (width - gap * (SEGMENTS - 1)) / SEGMENTS
        lit = int(round(self.value * SEGMENTS))
        for i in range(SEGMENTS):
            x0 = i * (bar + gap)
            colour = AMBER if i < lit else METER_OFF
            self.create_rectangle(x0, 0, x0 + bar, 26, fill=colour, outline="")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("YT Downloader")
        self.geometry("680x850")
        self.minsize(600, 810)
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
        self.preview_data = None
        self.busy = False
        self.log_empty = True
        self.last_clip = None  # the last link auto-filled or downloaded
        self.preview_is_playlist = False

        # Preview state
        self.preview_job = None
        self.preview_url = None
        self.preview_token = 0
        blank = Image.new("RGB", (THUMB_W, THUMB_H), METER_OFF)
        self.blank_thumb = ctk.CTkImage(light_image=blank, dark_image=blank, size=(THUMB_W, THUMB_H))
        self.thumb_ref = self.blank_thumb

        self.build()
        self.bind("<Return>", lambda event: self.start())
        self.bind("<FocusIn>", self.on_focus)
        self.after(400, self.autofill)

    # ---------- layout ----------

    def build(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=28)

        header = ctk.CTkFrame(wrap, fg_color="transparent")
        header.pack(fill="x", pady=(0, 22))
        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(
            titles, text="YT Downloader",
            font=(TITLE_FONT, 30, "bold"), text_color=TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            titles, text="Paste a link, get audio or video.",
            font=(BODY_FONT, 14), text_color=MUTED,
        ).pack(anchor="w")
        ctk.CTkSegmentedButton(
            header, values=["Audio", "Video"], variable=self.mode, command=self.on_mode,
            height=36, font=(BODY_FONT, 14, "bold"), text_color=TEXT,
            fg_color=PANEL, selected_color=SELECTED, selected_hover_color=SELECTED,
            unselected_color=PANEL, unselected_hover_color=EDGE,
        ).pack(side="right", anchor="n")

        # Link
        link_row = ctk.CTkFrame(wrap, fg_color="transparent")
        link_row.pack(fill="x")
        self.url_entry = ctk.CTkEntry(
            link_row, height=46, corner_radius=8,
            fg_color=PANEL, border_color=EDGE, text_color=TEXT,
            placeholder_text="Paste a YouTube video or playlist link",
            font=(BODY_FONT, 14),
        )
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.bind("<KeyRelease>", lambda event: self.schedule_preview(700))
        ctk.CTkButton(
            link_row, text="Paste", width=84, height=46, corner_radius=8,
            fg_color=PANEL, hover_color=EDGE, border_width=1, border_color=EDGE,
            text_color=TEXT, font=(BODY_FONT, 14), command=self.paste,
        ).pack(side="left", padx=(10, 0))

        # Preview card
        self.card = ctk.CTkFrame(
            wrap, height=112, corner_radius=10,
            fg_color=PANEL, border_width=1, border_color=EDGE,
        )
        self.card.pack(fill="x", pady=(14, 0))
        self.card.pack_propagate(False)
        self.thumb_label = ctk.CTkLabel(
            self.card, text="", width=THUMB_W, height=THUMB_H, image=self.blank_thumb,
        )
        self.thumb_label.pack(side="left", padx=11, pady=11)
        text_box = ctk.CTkFrame(self.card, fg_color="transparent")
        text_box.pack(side="left", fill="both", expand=True, padx=(0, 12), pady=10)
        self.card_title = ctk.CTkLabel(
            text_box, text=EMPTY_TITLE, anchor="w", justify="left", wraplength=380,
            font=(BODY_FONT, 15, "bold"), text_color=TEXT,
        )
        self.card_title.pack(fill="x")
        self.card_meta = ctk.CTkLabel(
            text_box, text=EMPTY_META, anchor="w", justify="left", wraplength=380,
            font=(BODY_FONT, 13), text_color=MUTED,
        )
        self.card_meta.pack(fill="x", pady=(2, 0))
        self.card_extra = ctk.CTkLabel(
            text_box, text="", anchor="w",
            font=(TITLE_FONT, 16, "bold"), text_color=TEXT,
        )
        self.card_extra.pack(fill="x", pady=(4, 0))

        # Format and quality
        options = ctk.CTkFrame(wrap, fg_color="transparent")
        options.pack(fill="x", pady=(20, 0))
        ctk.CTkLabel(
            options, text="Format", font=(BODY_FONT, 13), text_color=MUTED,
        ).pack(side="left")
        audio = self.mode.get() == "Audio"
        self.fmt_buttons = ctk.CTkSegmentedButton(
            options, values=AUDIO_FORMATS if audio else VIDEO_FORMATS, variable=self.fmt,
            height=34, font=(BODY_FONT, 13), text_color=TEXT,
            fg_color=PANEL, selected_color=SELECTED, selected_hover_color=SELECTED,
            unselected_color=PANEL, unselected_hover_color=EDGE,
        )
        self.fmt_buttons.pack(side="left", padx=(10, 28))
        self.quality_label = ctk.CTkLabel(
            options, text="Quality (kbps)" if audio else "Resolution",
            font=(BODY_FONT, 13), text_color=MUTED,
        )
        self.quality_label.pack(side="left")
        self.quality_menu = ctk.CTkOptionMenu(
            options, values=AUDIO_QUALITIES if audio else VIDEO_QUALITIES,
            variable=self.quality, command=lambda value: self.refresh_size(),
            width=86, height=34, font=(BODY_FONT, 13), text_color=TEXT,
            fg_color=PANEL, button_color=EDGE, button_hover_color=SELECTED,
            dropdown_fg_color=PANEL, dropdown_text_color=TEXT,
            dropdown_hover_color=EDGE,
        )
        self.quality_menu.pack(side="left", padx=(10, 0))

        # Trim
        trim_row = ctk.CTkFrame(wrap, fg_color="transparent")
        trim_row.pack(fill="x", pady=(16, 0))
        self.trim_on = tk.BooleanVar(value=False)
        ctk.CTkSwitch(
            trim_row, text="Trim", variable=self.trim_on, command=self.toggle_trim,
            font=(BODY_FONT, 13), text_color=MUTED,
            fg_color=EDGE, progress_color=AMBER, button_color=TEXT, button_hover_color=TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            trim_row, text="From", font=(BODY_FONT, 13), text_color=MUTED,
        ).pack(side="left", padx=(20, 8))
        self.start_entry = ctk.CTkEntry(
            trim_row, width=90, height=34, corner_radius=8, placeholder_text="0:00",
            fg_color=PANEL, border_color=EDGE, text_color=TEXT, font=(BODY_FONT, 13),
        )
        self.start_entry.pack(side="left")
        ctk.CTkLabel(
            trim_row, text="To", font=(BODY_FONT, 13), text_color=MUTED,
        ).pack(side="left", padx=(16, 8))
        self.end_entry = ctk.CTkEntry(
            trim_row, width=90, height=34, corner_radius=8, placeholder_text="end",
            fg_color=PANEL, border_color=EDGE, text_color=TEXT, font=(BODY_FONT, 13),
        )
        self.end_entry.pack(side="left")
        self.start_entry.configure(state="disabled")
        self.end_entry.configure(state="disabled")

        # Save folder
        folder_row = ctk.CTkFrame(wrap, fg_color="transparent")
        folder_row.pack(fill="x", pady=(16, 0))
        ctk.CTkLabel(
            folder_row, text="Save to", font=(BODY_FONT, 13), text_color=MUTED,
        ).pack(side="left")
        ctk.CTkEntry(
            folder_row, textvariable=self.folder, height=34, corner_radius=8,
            fg_color=PANEL, border_color=EDGE, text_color=TEXT, font=(BODY_FONT, 12),
        ).pack(side="left", fill="x", expand=True, padx=(10, 8))
        for label, command in (("Browse", self.pick_folder), ("Open", self.open_folder)):
            ctk.CTkButton(
                folder_row, text=label, width=70, height=34, corner_radius=8,
                fg_color=PANEL, hover_color=EDGE, border_width=1, border_color=EDGE,
                text_color=TEXT, font=(BODY_FONT, 13), command=command,
            ).pack(side="left", padx=(0, 6))

        # Download button
        self.btn = ctk.CTkButton(
            wrap, text="Download", height=54, corner_radius=10,
            fg_color=AMBER, hover_color=AMBER_DARK, text_color="#1a1405",
            text_color_disabled="#5a4a24", font=(BODY_FONT, 17, "bold"),
            command=self.start,
        )
        self.btn.pack(fill="x", pady=(26, 0))

        # Level meter + percent
        meter_row = ctk.CTkFrame(wrap, fg_color="transparent")
        meter_row.pack(fill="x", pady=(22, 0))
        self.meter = Meter(meter_row)
        self.meter.pack(side="left", fill="x", expand=True)
        self.percent = ctk.CTkLabel(
            meter_row, text="0%", width=60, anchor="e",
            font=(TITLE_FONT, 18, "bold"), text_color=TEXT,
        )
        self.percent.pack(side="left", padx=(12, 0))

        # Status line
        self.status = ctk.CTkLabel(
            wrap, text="Ready.", anchor="w", justify="left", wraplength=600,
            font=(BODY_FONT, 13), text_color=MUTED,
        )
        self.status.pack(fill="x", pady=(10, 0))

        # Recent downloads
        ctk.CTkLabel(
            wrap, text="Recent downloads", font=(BODY_FONT, 13), text_color=MUTED,
        ).pack(anchor="w", pady=(22, 6))
        self.log_box = ctk.CTkTextbox(
            wrap, height=120, corner_radius=8, border_width=1, border_color=EDGE,
            fg_color=PANEL, text_color=TEXT, font=(BODY_FONT, 12), wrap="word",
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.insert("1.0", EMPTY_LOG)
        self.log_box.configure(state="disabled")

    # ---------- small helpers ----------

    def set_status(self, text: str, colour: str = MUTED) -> None:
        self.status.configure(text=text, text_color=colour)

    def show_progress(self, percent: float) -> None:
        self.meter.set(percent / 100)
        self.percent.configure(text=f"{int(percent)}%")

    def show_stats(self, stats: dict) -> None:
        """Show how much has downloaded, how much is needed, speed and time left."""
        done = format_bytes(stats["downloaded"])
        if stats["total"]:
            text = f"Downloading {done} of {format_bytes(stats['total'])}"
        else:
            text = f"Downloading {done} so far"
        if stats.get("speed"):
            text += f" at {format_bytes(stats['speed'])}/s"
        if stats.get("eta") is not None:
            text += f", about {format_eta(stats['eta'])} left"
        if stats.get("count") and stats["count"] > 1 and stats.get("index"):
            text = f"Video {stats['index']} of {stats['count']}. " + text
        self.set_status(text, MUTED)

    def add_log(self, line: str) -> None:
        self.log_box.configure(state="normal")
        if self.log_empty:
            self.log_box.delete("1.0", "end")
            self.log_empty = False
        self.log_box.insert("1.0", line + "\n")
        self.log_box.configure(state="disabled")

    def on_mode(self, new_mode: str) -> None:
        """Audio or Video was clicked: keep the old mode's picks, load the new mode's."""
        old_mode = "Video" if new_mode == "Audio" else "Audio"
        self.choices[old_mode] = {"fmt": self.fmt.get(), "quality": self.quality.get()}
        self.fmt.set(self.choices[new_mode]["fmt"])
        self.quality.set(self.choices[new_mode]["quality"])

        audio = new_mode == "Audio"
        self.fmt_buttons.configure(values=AUDIO_FORMATS if audio else VIDEO_FORMATS)
        self.fmt_buttons.set(self.fmt.get())
        self.quality_menu.configure(values=AUDIO_QUALITIES if audio else VIDEO_QUALITIES)
        self.quality_label.configure(text="Quality (kbps)" if audio else "Resolution")
        self.refresh_size()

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

    def toggle_trim(self) -> None:
        state = "normal" if self.trim_on.get() else "disabled"
        self.start_entry.configure(state=state)
        self.end_entry.configure(state=state)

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

    def open_folder(self) -> None:
        folder = self.folder.get().strip()
        if not folder_is_writable(folder):
            self.set_status("That folder can't be opened. Pick another one with Browse.", RED)
            return
        if sys.platform.startswith("win"):
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    # ---------- preview card ----------

    def schedule_preview(self, delay: int = 700) -> None:
        """Wait until typing or pasting stops, then look the link up."""
        if self.preview_job is not None:
            self.after_cancel(self.preview_job)
        self.preview_job = self.after(delay, self.load_preview)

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
        self.thumb_label.configure(image=self.blank_thumb)
        self.card_title.configure(text="Looking up this link...")
        self.card_meta.configure(text="This takes a few seconds.")
        self.card_extra.configure(text="")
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
            self.thumb_label.configure(image=self.blank_thumb)
            self.card_title.configure(text="Couldn't load a preview")
            self.card_meta.configure(text="You can still download this link.")
            self.card_extra.configure(text="")
            return

        if data["image"] is not None:
            picture = ctk.CTkImage(
                light_image=data["image"], dark_image=data["image"], size=(THUMB_W, THUMB_H)
            )
        else:
            picture = self.blank_thumb
        self.thumb_ref = picture
        self.thumb_label.configure(image=picture)

        title = data["title"]
        if len(title) > 90:
            title = title[:87] + "..."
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
        self.thumb_label.configure(image=self.blank_thumb)
        self.card_title.configure(text=EMPTY_TITLE)
        self.card_meta.configure(text=EMPTY_META)
        self.card_extra.configure(text="")

    # ---------- download flow ----------

    def start(self) -> None:
        if self.busy:
            return

        url = self.url_entry.get().strip()
        if not url:
            self.set_status("Paste a YouTube link first.", RED)
            return
        if not is_youtube_link(url):
            self.set_status(
                "That doesn't look like a YouTube link. Copy it from the video's Share button.", RED
            )
            return
        folder = self.folder.get().strip()
        if not folder_is_writable(folder):
            self.set_status("Can't save to that folder. Pick another one with Browse.", RED)
            return

        mode = self.mode.get().lower()
        fmt = self.fmt.get().lower()
        quality = self.quality.get()

        start = end = None
        if self.trim_on.get():
            if self.preview_is_playlist:
                self.set_status(
                    "Trim works on one video at a time. Use a single video link, or turn Trim off.", RED
                )
                return
            start_text = self.start_entry.get().strip()
            end_text = self.end_entry.get().strip()
            start = parse_time(start_text) if start_text else 0.0
            end = parse_time(end_text) if end_text else None
            if start is None or (end_text and end is None):
                self.set_status("Can't read that time. Use minutes:seconds, like 1:30.", RED)
                return
            if end is not None and end <= start:
                self.set_status("The end time has to come after the start time.", RED)
                return

        self.choices[self.mode.get()] = {"fmt": self.fmt.get(), "quality": self.quality.get()}
        audio_pick, video_pick = self.choices["Audio"], self.choices["Video"]
        save_settings(
            folder, audio_pick["fmt"].lower(), audio_pick["quality"],
            mode, video_pick["fmt"].lower(), video_pick["quality"],
        )

        trimming = (start or 0) > 0 or end is not None
        self.busy = True
        self.btn.configure(state="disabled", text="Downloading...")
        self.meter.set(0)
        self.percent.configure(text="0%")
        if trimming:
            self.set_status(
                "Downloading just that section. The meter stays still for this one, so give it a moment.",
                MUTED,
            )
        else:
            self.set_status("Starting...", MUTED)
        threading.Thread(
            target=self.worker, args=(url, folder, mode, fmt, quality, start, end), daemon=True
        ).start()

    def worker(self, url, folder, mode, fmt, quality, start=None, end=None) -> None:
        try:
            download_media(
                url, folder, mode, fmt, quality, start=start, end=end,
                on_progress=lambda p: self.after(0, self.show_progress, p),
                on_status=lambda s: self.after(0, self.set_status, s, MUTED),
                on_stats=lambda s: self.after(0, self.show_stats, s),
            )
            self.after(0, self.finish, url, None)
        except Exception as e:
            self.after(0, self.finish, url, clean_error(str(e)))

    def finish(self, url: str, error) -> None:
        self.busy = False
        self.last_clip = url
        self.btn.configure(state="normal", text="Download")
        short = url if len(url) <= 58 else url[:55] + "..."
        stamp = datetime.now().strftime("%H:%M")
        if error:
            self.set_status(error, RED)
            self.add_log(f"{stamp}  Failed  {short}")
        else:
            self.show_progress(100)
            self.set_status("Downloaded. Saved in " + self.folder.get(), GREEN)
            self.add_log(f"{stamp}  Downloaded  {short}")
            self.url_entry.delete(0, "end")
            self.reset_preview()
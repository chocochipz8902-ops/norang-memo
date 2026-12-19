#!/usr/bin/python3
"""노랑메모 - 우분투용 포스트잇 메모장 (이름은 임시)

제목 줄을 더블클릭하면 접히고, 다시 더블클릭하면 펼쳐진다.
메모는 자동 저장되며 ~/.local/share/norang-memo/memos.json 에 들어간다.
"""
import itertools
import json
import os
import signal
import sys
import time
import uuid

# 항상 위 고정과 위치 기억은 X11 방식에서만 동작한다.
os.environ["GDK_BACKEND"] = "x11"
# X11 방식으로 켜면 한글 입력기가 연결되지 않을 때가 있어서 직접 알려 준다.
if os.environ.get("GTK_IM_MODULE", "") in ("", "wayland", "simple", "gtk-im-context-simple"):
    os.environ["GTK_IM_MODULE"] = (
        "fcitx" if "fcitx" in os.environ.get("XMODIFIERS", "") else "ibus")

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk, Pango  # noqa: E402

APP_ID = "io.github.norangmemo.NorangMemo"
PROG = "norang-memo"
APP_NAME = "노랑메모"
VERSION = "0.2.0"

DATA_DIR = os.path.join(GLib.get_user_data_dir(), PROG)
DATA_FILE = os.path.join(DATA_DIR, "memos.json")
AUTOSTART = os.path.join(GLib.get_user_config_dir(), "autostart", PROG + ".desktop")

MIN_W, MIN_H = 110, 64
EDGE = 5  # 크기 조절이 되는 가장자리 두께(px)
TOP = 20  # 위쪽 손잡이 자리 높이
FOLD_H = 28  # 접었을 때 높이
LOOK = 2  # 모양이 크게 바뀔 때 올린다. 옛 크기의 메모를 새 크기로 줄일 때 쓴다.

# 바탕이 얼마나 진한지(%). 글자는 항상 또렷하게 둔다.
# 20%에서는 바탕이 거의 안 보여서 밝은 글자로 바꾼다.
OPACITY = ((100, "안 비침"), (80, "살짝 비침"), (70, "조금 더 비침"),
           (20, "많이 비침 (어두운 배경용)"))

# 이름: (표시 이름, 바탕, 글자)
COLORS = {
    "yellow": ("노랑", "#fff095", "#4a3f16"),
    "pink": ("분홍", "#ffd9e0", "#4d2832"),
    "blue": ("하늘", "#d2eafc", "#1f3a4d"),
    "green": ("연두", "#dcf3cc", "#2a3f1f"),
    "purple": ("보라", "#e8dffa", "#382b54"),
    "dark": ("먹색", "#3a3d43", "#f3f1ea"),
}

WELCOME = (
    "반가워요!\n"
    "\n"
    "빈 곳을 더블클릭하면 접혀요.\n"
    "맨 위를 잡고 끌면 옮겨져요.\n"
    "맨 위를 오른쪽 클릭하면 메뉴예요.\n"
    "\n"
    "저장은 저절로 돼요."
)

FONT = '"NanumSquareRound", "Ubuntu Sans", "Ubuntu", "Noto Sans CJK KR", sans-serif'

BASE_CSS = f"""
.memo {{ border-radius: 14px; font-family: {FONT}; }}
.memo textview {{ font-size: 10.5pt; }}
.memo .strip {{ padding: 0 5px 0 11px; min-height: {TOP}px; }}
.memo .strip label {{ font-size: 10pt; font-weight: bold; }}
.memo .grip {{ min-width: 26px; min-height: 4px; border-radius: 2px; }}
.memo .strip button {{
  background: transparent; border: none; box-shadow: none; outline-offset: -3px;
  min-width: 18px; min-height: 18px; padding: 0; border-radius: 9px; opacity: 0.6;
}}
.memo .strip button:hover {{ opacity: 1; }}
.memo entry {{
  background: transparent; border: none; box-shadow: none; min-height: 26px;
  padding: 0 7px; font-size: 10pt; border-radius: 8px;
}}
.memo entry.left {{ font-family: monospace; font-size: 9.5pt; }}
.memo entry image {{ padding: 5px; margin: 0; color: transparent; }}
.memo textview, .memo textview text, .memo scrolledwindow, .memo viewport
  {{ background: transparent; border: none; }}
window.memo-window, window.memo-window decoration
  {{ background: transparent; box-shadow: none; border: none; }}
"""


def color_css(percent):
    out = []
    for key, (_n, bg, fg) in COLORS.items():
        c = f".memo.c-{key}"
        if percent < 50:
            bg, fg = (bg, "#fffdf0") if key != "dark" else (bg, fg)
        out.append(
            f"{c} {{ background: alpha({bg}, {percent / 100}); color: {fg};"
            f" border: 1px solid alpha({fg}, 0.10); }}"
            f"{c} textview, {c} textview text {{ color: {fg}; }}"
            f"{c} textview text {{ caret-color: {fg}; }}"
            f"{c} textview text selection, {c} entry selection"
            f" {{ background: {fg}; color: {bg}; }}"
            f"{c} .grip {{ background: alpha({fg}, 0.28); }}"
            f"{c} .strip label, {c} .strip button {{ color: {fg}; }}"
            f"{c} .strip button:hover {{ background: alpha({fg}, 0.12); }}"
            f"{c} entry {{ color: {fg}; caret-color: {fg}; }}"
            f"{c} entry.hover image {{ color: {fg}; }}"
            f"{c} entry:focus {{ background: alpha({fg}, 0.07); }}"
            f"{c} .middle {{ background: alpha({fg}, 0.35); min-width: 1px; margin: 2px 0; }}"
            f"{c} .row {{ border-bottom: 1px solid alpha({fg}, 0.10); }}"
        )
    return "".join(out)


def new_note(kind="text", **kw):
    note = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "text": "",
        "color": "yellow",
        "x": None,
        "y": None,
        "w": 200,
        "h": 170,
        "folded": False,
        "top": True,
        "closed": False,
    }
    if kind == "command":
        note.update(
            w=330,
            h=180,
            rows=[["ls -al", "파일 전부 보기"], ["cd ..", "위 폴더로 가기"]],
        )
    note.update(kw)
    return note


class Store:
    """메모를 파일 하나에 저장한다. 쓰다가 꺼져도 원본이 깨지지 않게 바꿔치기로 쓴다."""

    def __init__(self):
        self.notes, self.trash = [], []
        self.settings = {"pro": False, "opacity": 80, "look": LOOK}
        self.first_run = not (os.path.exists(DATA_FILE) or os.path.exists(DATA_FILE + ".bak"))
        self._timer = 0
        for path in (DATA_FILE, DATA_FILE + ".bak"):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                self.notes = [self._fill_in(n) for n in data["notes"]]
                self.trash = [self._fill_in(n) for n in data.get("trash", [])]
                self.settings.update({"look": 1, **data.get("settings", {})})
                self._shrink_old()
                break
            except FileNotFoundError:
                continue
            except (ValueError, KeyError, TypeError, AttributeError):
                # 읽을 수 없는 파일은 지우지 않고 이름만 바꿔 남겨 둔다.
                os.replace(path, f"{path}.broken-{int(time.time())}")

    @staticmethod
    def _fill_in(n):
        """빠진 값을 채우고, 0.1 버전의 명령어 메모를 단어장 모양(왼쪽, 오른쪽 짝)으로 바꾼다."""
        if n.get("kind") == "command" and "rows" not in n:
            left, right = n.pop("left", {}), n.pop("right", {})
            titles = [left.get("title", ""), right.get("title", "")]
            n["rows"] = [list(r) for r in itertools.zip_longest(
                left.get("items", []), right.get("items", []), fillvalue="")]
            if any(titles) and titles != ["기본", "자주 쓰는 명령어"]:
                n["rows"].insert(0, titles)
        return {**new_note(n.get("kind", "text")), **n}

    def _shrink_old(self):
        """0.1 버전의 큰 기본 크기를 손대지 않고 쓰던 메모만 새 크기로 줄인다."""
        if self.settings["look"] < 2:
            small = {(280, 260): (200, 170), (340, 300): (240, 190), (520, 280): (330, 180)}
            for n in self.notes:
                n["w"], n["h"] = small.get((n["w"], n["h"]), (n["w"], n["h"]))
                if n["text"].startswith("노랑메모에 온 걸 환영해요\n") and "진한 줄" in n["text"]:
                    n["text"] = WELCOME
        self.settings["look"] = LOOK

    def save_soon(self):
        if not self._timer:
            self._timer = GLib.timeout_add(400, self._fire)

    def _fire(self):
        self._timer = 0
        self.save()
        return False

    def save(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(
                {"version": 1, "settings": self.settings, "notes": self.notes,
                 "trash": self.trash[-30:]},
                f, ensure_ascii=False, indent=1,
            )
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(DATA_FILE):
            os.replace(DATA_FILE, DATA_FILE + ".bak")
        os.replace(tmp, DATA_FILE)


class Undo:
    """GTK3 글상자에는 되돌리기가 없어서 직접 만든다."""

    def __init__(self, buf):
        self.buf, self.back, self.fwd = buf, [], []
        self.last, self.stamp, self.busy = self._snap(), 0.0, False
        buf.connect("changed", self._changed)

    def _snap(self):
        b = self.buf
        return (b.get_text(b.get_start_iter(), b.get_end_iter(), True),
                b.get_property("cursor-position"))

    def _changed(self, _b):
        if self.busy:
            return
        now = time.monotonic()
        snap = self._snap()
        # 빠르게 이어서 친 글자는 한 번에 되돌린다.
        if now - self.stamp > 0.8 or abs(len(snap[0]) - len(self.last[0])) > 1:
            self.back.append(self.last)
            del self.back[:-200]
        self.fwd.clear()
        self.last, self.stamp = snap, now

    def _apply(self, src, dst):
        if not src:
            return
        dst.append(self._snap())
        text, pos = src.pop()
        self.busy = True
        self.buf.set_text(text)
        self.buf.place_cursor(self.buf.get_iter_at_offset(pos))
        self.busy = False
        self.last, self.stamp = (text, pos), 0.0

    def undo(self):
        self._apply(self.back, self.fwd)

    def redo(self):
        self._apply(self.fwd, self.back)


class Memo(Gtk.ApplicationWindow):
    def __init__(self, app, note):
        super().__init__(application=app, title=APP_NAME)
        self.app, self.note = app, note
        self.minimized = False
        self._press = None
        self.set_decorated(False)
        self.set_icon_name(PROG)
        self.get_style_context().add_class("memo-window")
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)  # 둥근 모서리와 비침 효과에 필요하다
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK)

        self.frame = Gtk.EventBox()
        self.frame.get_style_context().add_class("memo")
        self.frame.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.frame.connect("motion-notify-event", self._edge_motion)
        self.frame.connect("button-press-event", self._blank_press)
        self.frame.connect("leave-notify-event", self._frame_leave)
        self.add(self.frame)

        self.outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.frame.add(self.outer)
        self.outer.pack_start(self._build_strip(), False, False, 0)
        self._put_body()

        self.apply_color()
        self.frame.show_all()
        self._hover(False)
        self._restore_place()
        self.set_keep_above(note["top"])
        self._apply_fold(first=True)
        self.refresh_title()

        self.connect("configure-event", self._configure)
        self.connect("window-state-event", self._state)
        self.connect("delete-event", lambda *_: self.close_memo() or True)
        self.connect("key-press-event", self._key)

    # ---- 화면 만들기 -------------------------------------------------
    def _put_body(self):
        command = self.note["kind"] == "command"
        self.body = self._build_commands() if command else self._build_text()
        self.body.set_margin_start(EDGE)
        self.body.set_margin_end(EDGE)
        self.body.set_margin_bottom(EDGE)
        self.outer.pack_start(self.body, True, True, 0)

    def _build_strip(self):
        self.strip = Gtk.EventBox()
        self.strip.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        row = Gtk.Box(spacing=2)
        row.get_style_context().add_class("strip")
        self.title_label = Gtk.Label(xalign=0)
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        row.pack_start(self.title_label, True, True, 0)
        self.grip = Gtk.Box()
        self.grip.get_style_context().add_class("grip")
        self.grip.set_valign(Gtk.Align.CENTER)
        row.set_center_widget(self.grip)
        self.tools = [self.grip]
        buttons = []
        for icon, tip, fn in (
            ("list-add-symbolic", "새 메모 (Ctrl+N)", lambda *_: self.app.add_note(near=self)),
            ("window-close-symbolic", "닫기 (지워지지 않아요)", lambda *_: self.close_memo()),
        ):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.MENU)
            b.set_tooltip_text(tip)
            b.get_accessible().set_name(tip)
            b.set_focus_on_click(False)
            b.set_can_focus(False)
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", fn)
            buttons.append(b)
            self.tools.append(b)
        for b in reversed(buttons):
            row.pack_end(b, False, False, 0)
        self.strip.add(row)
        self.strip.connect("button-press-event", self._strip_press)
        self.strip.connect("button-release-event", self._strip_release)
        self.strip.connect("motion-notify-event", self._strip_motion)
        self.strip.connect("enter-notify-event",
                           lambda *_: self._hide_copy_icons() or self._hover(True))
        self.strip.connect("leave-notify-event", self._strip_leave)
        return self.strip

    def _build_text(self):
        self.view = Gtk.TextView()
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.view.set_left_margin(8)
        self.view.set_right_margin(8)
        self.view.set_top_margin(1)
        self.view.set_bottom_margin(6)
        self.view.connect("button-press-event", self._text_press)
        self.view.connect("motion-notify-event", self._text_motion)
        self.view.set_pixels_below_lines(2)
        buf = self.view.get_buffer()
        buf.set_text(self.note["text"])
        buf.place_cursor(buf.get_end_iter())
        self.undo = Undo(buf)
        buf.connect("changed", self._text_changed)
        self.view.connect("populate-popup", self._text_popup)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.view)
        return sw

    def _build_commands(self):
        """영어단어장처럼 가운데 세로줄로 나뉜 메모. 왼쪽과 오른쪽이 한 줄씩 짝이다."""
        self.cells = []  # [(왼쪽 칸, 오른쪽 칸), ...]
        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.rows_box)
        blank = sw.get_child()
        blank.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK)
        blank.connect("enter-notify-event", self._hide_copy_icons)
        # 가운데 세로줄. 줄이 몇 개든 위에서 아래까지 이어지게 위에 겹쳐 둔다.
        line = Gtk.Box()
        line.get_style_context().add_class("middle")
        line.set_halign(Gtk.Align.CENTER)
        over = Gtk.Overlay()
        over.add(sw)
        over.add_overlay(line)
        over.set_overlay_pass_through(line, True)
        for left, right in self.note["rows"]:
            self._add_row(left, right)
        self._add_row()
        return over

    # ---- 명령어 메모 -------------------------------------------------
    def _add_row(self, left="", right="", at=None):
        row = Gtk.Box(homogeneous=True)
        row.get_style_context().add_class("row")
        pair = []
        for text, cls, hint in ((left, "left", "명령어"), (right, "right", "뜻")):
            e = Gtk.Entry(text=text)
            e.set_width_chars(1)
            e.set_placeholder_text(hint)
            e.get_style_context().add_class(cls)
            e.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            e.connect("changed", self._cell_changed)
            e.connect("activate", self._cell_enter)
            e.connect("key-press-event", self._cell_key)
            e.connect("enter-notify-event", self._cell_hover)
            e.connect("icon-press", self._copy)
            e.connect("populate-popup", self._cell_popup)
            self._set_copy_icon(e)
            row.pack_start(e, True, True, 0)
            pair.append(e)
        self.rows_box.pack_start(row, False, False, 0)
        if at is None:
            self.cells.append(pair)
        else:
            self.cells.insert(at, pair)
            self.rows_box.reorder_child(row, at)
        row.show_all()
        return pair

    def _find(self, entry):
        return next((i, p.index(entry)) for i, p in enumerate(self.cells) if entry in p)

    def _cell_changed(self, entry):
        entry.set_tooltip_text(entry.get_text() or None)
        self._set_copy_icon(entry)
        self._save_rows()
        # 맨 아래에는 언제나 빈 줄이 하나 있다.
        if any(c.get_text() for c in self.cells[-1]):
            self._add_row()

    def _save_rows(self):
        rows = [[a.get_text(), b.get_text()] for a, b in self.cells]
        self.note["rows"] = [r for r in rows if r[0].strip() or r[1].strip()]
        self.refresh_title()
        self.app.store.save_soon()

    def _cell_enter(self, entry):
        """Enter: 왼쪽에서는 오른쪽 칸으로, 오른쪽에서는 다음 줄로."""
        i, side = self._find(entry)
        if side == 0:
            self.cells[i][1].grab_focus()
        else:
            if i + 1 == len(self.cells):
                self._add_row()
            self.cells[i + 1][0].grab_focus()

    def _cell_key(self, entry, e):
        i, side = self._find(entry)
        if e.keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
            j = i + (1 if e.keyval == Gdk.KEY_Down else -1)
            if 0 <= j < len(self.cells):
                self.cells[j][side].grab_focus()
            return True
        if (e.keyval == Gdk.KEY_BackSpace and not any(c.get_text() for c in self.cells[i])
                and 0 < i < len(self.cells) - 1):
            self._remove_row(i)
            self.cells[i - 1][1].grab_focus()
            self.cells[i - 1][1].set_position(-1)
            return True
        return False

    def _remove_row(self, i):
        pair = self.cells.pop(i)
        self.rows_box.remove(pair[0].get_parent())
        self._save_rows()

    # 복사 그림은 글자가 있는 칸에 늘 있고, 마우스를 올린 칸에서만 보인다.
    def _cell_hover(self, entry, _e):
        self._hide_copy_icons()
        entry.get_style_context().add_class("hover")
        return False

    def _hide_copy_icons(self, *_):
        if self.note["kind"] == "command":
            for e in itertools.chain.from_iterable(self.cells):
                e.get_style_context().remove_class("hover")
        return False

    def _set_copy_icon(self, entry, copied=False):
        pos = Gtk.EntryIconPosition.SECONDARY
        icon = "object-select-symbolic" if copied else "edit-copy-symbolic"
        entry.set_icon_from_icon_name(pos, icon if entry.get_text() else None)
        if entry.get_text():
            entry.set_icon_tooltip_text(pos, "복사했어요" if copied else "복사하기")
        return False

    def _copy(self, entry, _pos, _event):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clip.set_text(entry.get_text(), -1)
        clip.store()
        self._set_copy_icon(entry, copied=True)
        GLib.timeout_add(1200, self._set_copy_icon, entry)

    def _cell_popup(self, entry, menu):
        if not isinstance(menu, Gtk.Menu):
            return
        i, _side = self._find(entry)
        last = len(self.cells) - 1

        def insert(*_):
            self._add_row(at=i)[0].grab_focus()

        def move(step):
            def run(*_):
                a, b = self.cells[i], self.cells[i + step]
                self.rows_box.reorder_child(a[0].get_parent(), i + step)
                self.cells[i], self.cells[i + step] = b, a
                self._save_rows()
            return run

        menu.append(Gtk.SeparatorMenuItem())
        self._item(menu, "위에 줄 넣기", insert)
        self._item(menu, "줄 위로 옮기기", move(-1), 0 < i < last)
        self._item(menu, "줄 아래로 옮기기", move(1), i < last - 1)
        self._item(menu, "이 줄 지우기", lambda *_: self._remove_row(i), i < last)
        it = Gtk.MenuItem(label="메모")
        it.set_submenu(self.build_menu())
        menu.append(it)
        menu.show_all()

    # ---- 메모 종류 바꾸기 ----------------------------------------------
    def set_kind(self, kind):
        n = self.note
        if kind == n["kind"]:
            return
        if kind == "command":
            rows = []
            for line in n["text"].splitlines():
                if line.strip():
                    left, _s, right = line.partition(" | ")
                    rows.append([left.strip(), right.strip()])
            # 그대로 다시 돌아오면 원래 글을 되살릴 수 있게 기억해 둔다.
            n["before"] = {"text": n["text"], "rows": [list(r) for r in rows]}
            n["rows"] = rows
            if n["w"] < 260:
                n["w"] = 300
        else:
            before = n.pop("before", None)
            if before and before["rows"] == n["rows"]:
                n["text"] = before["text"]
            else:
                n["text"] = "\n".join(a + (" | " + b if b else "") for a, b in n["rows"])
        n["kind"] = kind
        self.body.destroy()
        self._put_body()
        self.body.show_all()
        self._apply_fold()
        self.app.store.save_soon()

    # ---- 접기 / 펼치기 -----------------------------------------------
    def toggle_fold(self):
        self.note["folded"] = not self.note["folded"]
        self._apply_fold()
        self.app.store.save_soon()

    def _apply_fold(self, first=False):
        folded = self.note["folded"]
        hints = Gdk.Geometry()
        self.grip.set_visible(not folded)
        self.title_label.set_visible(folded)
        self.strip.set_size_request(-1, FOLD_H - 2 if folded else TOP)
        if folded:
            self.body.hide()
            hints.min_width, hints.min_height = MIN_W, FOLD_H
            hints.max_width, hints.max_height = 4000, FOLD_H
            mask = Gdk.WindowHints.MIN_SIZE | Gdk.WindowHints.MAX_SIZE
        else:
            self.body.show()
            hints.min_width, hints.min_height = MIN_W, MIN_H
            mask = Gdk.WindowHints.MIN_SIZE
        self.set_geometry_hints(None, hints, mask)
        height = FOLD_H if folded else self.note["h"]
        if first:
            self.set_default_size(self.note["w"], height)
        self.resize(self.note["w"], height)
        self.refresh_title()
        if not folded and not first:
            self._focus_body()

    def _focus_body(self):
        if self.note["kind"] == "text":
            self.view.grab_focus()
        else:
            self.cells[-1][0].grab_focus()

    def refresh_title(self):
        n = self.note
        if n["kind"] == "command":
            name = next((a or b for a, b in n["rows"]), "빈 명령어 메모")
        else:
            name = next((ln.strip() for ln in n["text"].splitlines() if ln.strip()), "빈 메모")
        self.set_title(name[:60])
        self.title_label.set_text(name)

    # ---- 제목 줄: 끌어서 옮기기, 더블클릭으로 접기 ----------------------
    def _strip_press(self, _w, e):
        if e.button == 3:
            self._popup(self.build_menu(), e)
            return True
        if e.button != 1:
            return False
        if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            self._press = None
            self.toggle_fold()
            return True
        if e.type == Gdk.EventType.BUTTON_PRESS:
            edge = self._edge_at(e)
            if edge is not None:
                self.begin_resize_drag(edge, 1, int(e.x_root), int(e.y_root), e.time)
            else:
                self._press = (e.x_root, e.y_root)
        return True

    def _strip_release(self, *_):
        self._press = None
        return False

    def _strip_motion(self, _w, e):
        if self._press and e.state & Gdk.ModifierType.BUTTON1_MASK:
            dx, dy = e.x_root - self._press[0], e.y_root - self._press[1]
            if abs(dx) + abs(dy) > 5:
                x, y = self._press
                self._press = None
                self.begin_move_drag(1, int(x), int(y), e.time)
            return True
        self._set_cursor(self._edge_at(e))
        return False

    def _strip_leave(self, _w, e):
        if e.detail != Gdk.NotifyType.INFERIOR:
            self._hover(False)
        return False

    def _hover(self, on):
        for b in self.tools:
            b.set_opacity(1 if on else 0)
        return False

    # ---- 가장자리를 끌어 크기 바꾸기 -----------------------------------
    def _edge_at(self, e):
        x0, y0 = self.get_window().get_root_coords(0, 0)
        x, y = e.x_root - x0, e.y_root - y0
        w, h = self.get_allocated_width(), self.get_allocated_height()
        left, right = x < EDGE, x >= w - EDGE
        if self.note["folded"]:
            return Gdk.WindowEdge.WEST if left else Gdk.WindowEdge.EAST if right else None
        grip = 14  # 모서리는 조금 넓게 잡아 준다
        if y >= h - grip and x >= w - grip:
            return Gdk.WindowEdge.SOUTH_EAST
        if y >= h - grip and x < grip:
            return Gdk.WindowEdge.SOUTH_WEST
        if y >= h - EDGE:
            return Gdk.WindowEdge.SOUTH
        return Gdk.WindowEdge.WEST if left else Gdk.WindowEdge.EAST if right else None

    def _set_cursor(self, edge):
        names = {
            Gdk.WindowEdge.WEST: "ew-resize", Gdk.WindowEdge.EAST: "ew-resize",
            Gdk.WindowEdge.SOUTH: "ns-resize", Gdk.WindowEdge.SOUTH_EAST: "nwse-resize",
            Gdk.WindowEdge.SOUTH_WEST: "nesw-resize",
        }
        win = self.frame.get_window()
        name = names.get(edge)
        cur = Gdk.Cursor.new_from_name(self.get_display(), name) if name else None
        win.set_cursor(cur)
        self.strip.get_window().set_cursor(cur)

    def _edge_motion(self, _w, e):
        self._set_cursor(self._edge_at(e))
        if not isinstance(Gtk.get_event_widget(e), Gtk.Entry):
            self._hide_copy_icons()
        return False

    def _frame_leave(self, _w, e):
        if e.detail != Gdk.NotifyType.INFERIOR:
            self._hide_copy_icons()
        return False

    def _blank_press(self, _w, e):
        """메모의 빈 곳. 가장자리면 크기 바꾸기, 더블클릭이면 접기."""
        # 글자 칸에서 올라온 클릭은 글자 고르기에 쓰이므로 건드리지 않는다.
        if e.button != 1 or isinstance(Gtk.get_event_widget(e), (Gtk.TextView, Gtk.Entry)):
            return False
        edge = self._edge_at(e)
        if self.note["kind"] == "command" and edge is None:
            _x, top = self.rows_box.translate_coordinates(self.frame, 0, 0)
            y = e.y_root - self.get_window().get_root_coords(0, 0)[1]
            used = sum(r.get_allocated_height() for r in self.rows_box.get_children())
            if top <= y < top + used:
                return False
        if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS and edge is None:
            self.toggle_fold()
            return True
        if e.type == Gdk.EventType.BUTTON_PRESS and edge is not None:
            self.begin_resize_drag(edge, 1, int(e.x_root), int(e.y_root), e.time)
            return True
        return False

    def _text_motion(self, view, e):
        """둥근 모서리 안쪽에서도 크기 조절 화살표가 보이게 한다."""
        corner = self._edge_at(e) is not None
        if corner != getattr(self, "_on_corner", False):
            self._on_corner = corner
            name = "nwse-resize" if corner else "text"
            if corner and e.x_root - self.get_window().get_root_coords(0, 0)[0] < 20:
                name = "nesw-resize"
            view.get_window(Gtk.TextWindowType.TEXT).set_cursor(
                Gdk.Cursor.new_from_name(self.get_display(), name))
        return False

    def _text_press(self, view, e):
        """글자가 없는 빈 곳을 더블클릭하면 접는다. 글자 위에서는 평소처럼 단어가 선택된다."""
        edge = self._edge_at(e)
        if e.button == 1 and edge is not None:
            if e.type == Gdk.EventType.BUTTON_PRESS:
                self.begin_resize_drag(edge, 1, int(e.x_root), int(e.y_root), e.time)
            return True
        if e.button != 1 or e.type != Gdk.EventType.DOUBLE_BUTTON_PRESS:
            return False
        x, y = view.window_to_buffer_coords(view.get_window_type(e.window), int(e.x), int(e.y))
        on_text, it = view.get_iter_at_location(x, y)
        if on_text and not it.ends_line():
            return False
        self.toggle_fold()
        return True

    # ---- 위치와 크기 기억 --------------------------------------------
    def _restore_place(self):
        n = self.note
        if n["x"] is None:
            return
        disp = self.get_display()
        areas = [disp.get_monitor(i).get_workarea() for i in range(disp.get_n_monitors())]
        x, y = n["x"], n["y"]
        # 모니터를 뺐을 때 메모가 화면 밖에 남지 않게 한다.
        if not any(a.x - n["w"] + 60 < x < a.x + a.width - 60
                   and a.y - 5 <= y < a.y + a.height - FOLD_H for a in areas):
            a = areas[0]
            x = min(max(x, a.x + 20), a.x + max(20, a.width - n["w"] - 20))
            y = min(max(y, a.y + 20), a.y + max(20, a.height - n["h"] - 20))
        self.move(x, y)

    def _configure(self, _w, _e):
        n = self.note
        if self.get_visible() and not self.minimized and not self.is_maximized():
            x, y = self.get_position()
            w, h = self.get_size()
            new = (x, y, w, n["h"] if n["folded"] or h <= FOLD_H else h)
            if new != (n["x"], n["y"], n["w"], n["h"]):
                n["x"], n["y"], n["w"], n["h"] = new
                self.app.store.save_soon()
        return False

    def _state(self, _w, e):
        self.minimized = bool(e.new_window_state & Gdk.WindowState.ICONIFIED)
        return False

    # ---- 메모 동작 ---------------------------------------------------
    def apply_color(self):
        ctx = self.frame.get_style_context()
        for key in COLORS:
            ctx.remove_class("c-" + key)
        # 무료일 때는 고른 색을 기억만 하고 노란색으로 보여 준다.
        key = self.note["color"] if self.app.pro else "yellow"
        ctx.add_class("c-" + (key if key in COLORS else "yellow"))

    def set_color(self, key):
        self.note["color"] = key
        self.apply_color()
        self.app.store.save_soon()

    def set_top(self, on):
        self.note["top"] = on
        self.set_keep_above(on)
        self.app.store.save_soon()

    def bring_up(self, focus=False):
        self.note["closed"] = False
        if self.minimized:
            # 최소화된 창은 우분투가 다시 꺼내 주지 않을 때가 있어 닫았다가 새로 띄운다.
            self.hide()
            self.deiconify()
            self.minimized = False
        if not self.get_visible():
            self._restore_place()
            # 쓰고 있던 창의 커서를 뺏지 않는다.
            self.set_focus_on_map(focus)
            # 꺼낼 때마다 "앱이 준비되었습니다" 알림이 뜨는 것을 막는다.
            self.set_skip_taskbar_hint(True)
            self.show()
            self.set_focus_on_map(True)
            GLib.timeout_add(800, lambda: self.set_skip_taskbar_hint(False) or False)
        self.set_keep_above(self.note["top"])
        if focus:
            self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))
            self._focus_body()

    def close_memo(self):
        self.note["closed"] = True
        self.hide()
        self.app.store.save_soon()

    def _text_changed(self, buf):
        self.note["text"] = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        self.refresh_title()
        self.app.store.save_soon()

    def _key(self, _w, e):
        ctrl = e.state & Gdk.ModifierType.CONTROL_MASK
        if not ctrl or e.state & Gdk.ModifierType.MOD1_MASK:
            return False
        # 한글 입력 상태에서도 단축키가 되도록 자판 위치로 영문 키를 구한다.
        key = Gdk.keyval_to_lower(e.keyval)
        ok, kv, *_ = Gdk.Keymap.get_for_display(self.get_display()).translate_keyboard_state(
            e.hardware_keycode, Gdk.ModifierType(0), 0)
        if ok:
            key = Gdk.keyval_to_lower(kv)
        shift = e.state & Gdk.ModifierType.SHIFT_MASK
        if key == Gdk.KEY_n:
            self.app.add_note(near=self)
        elif key == Gdk.KEY_w:
            self.close_memo()
        elif key == Gdk.KEY_z and self.note["kind"] == "text":
            self.undo.redo() if shift else self.undo.undo()
        elif key == Gdk.KEY_y and self.note["kind"] == "text":
            self.undo.redo()
        else:
            return False
        return True

    # ---- 메뉴 --------------------------------------------------------
    def _item(self, menu, label, fn, on=True):
        it = Gtk.MenuItem(label=label)
        it.connect("activate", fn)
        it.set_sensitive(on)
        menu.append(it)
        return it

    def _check(self, menu, label, active, fn):
        it = Gtk.CheckMenuItem(label=label)
        it.set_active(active)
        it.connect("toggled", lambda w: fn(w.get_active()))
        menu.append(it)

    def _popup(self, menu, event):
        menu.attach_to_widget(self, None)
        menu.show_all()
        menu.popup_at_pointer(event)

    def _text_popup(self, _v, menu):
        if isinstance(menu, Gtk.Menu):
            menu.append(Gtk.SeparatorMenuItem())
            it = Gtk.MenuItem(label="메모")
            it.set_submenu(self.build_menu())
            menu.append(it)
            menu.show_all()

    def _kind_chosen(self, item, kind):
        if item.get_active() and (kind == "text" or self.app.need_pro(self)):
            GLib.idle_add(self.set_kind, kind)

    def build_menu(self):
        app, pro, menu = self.app, self.app.pro, Gtk.Menu()
        lock = "" if pro else "  (유료)"
        sep = lambda m=menu: m.append(Gtk.SeparatorMenuItem())  # noqa: E731

        self._item(menu, "새 메모", lambda *_: app.add_note(near=self))
        self._item(menu, "새 명령어 메모" + lock,
                   lambda *_: app.need_pro(self) and app.add_note("command", near=self))
        it, sub, group = Gtk.MenuItem(label="메모 종류 바꾸기"), Gtk.Menu(), None
        for kind, name in (("text", "기본 메모"), ("command", "명령어 메모" + lock)):
            r = Gtk.RadioMenuItem.new_with_label_from_widget(group, name)
            group = group or r
            r.set_active(self.note["kind"] == kind)
            r.connect("toggled", self._kind_chosen, kind)
            sub.append(r)
        it.set_submenu(sub)
        menu.append(it)
        sep()
        self._item(menu, "펼치기" if self.note["folded"] else "접기",
                   lambda *_: self.toggle_fold())
        self._check(menu, "항상 위", self.note["top"], self.set_top)
        if pro:
            it, sub, group = Gtk.MenuItem(label="색 바꾸기"), Gtk.Menu(), None
            for key, (name, *_c) in COLORS.items():
                r = Gtk.RadioMenuItem.new_with_label_from_widget(group, name)
                group = group or r
                r.set_active(self.note["color"] == key)
                r.connect("toggled", lambda w, k=key: w.get_active() and self.set_color(k))
                sub.append(r)
            it.set_submenu(sub)
            menu.append(it)
        else:
            self._item(menu, "색 바꾸기" + lock, lambda *_: app.need_pro(self))
        sep()
        self._item(menu, "닫기 (지워지지 않아요)", lambda *_: self.close_memo())
        self._item(menu, "닫은 메모 모두 열기", lambda *_: app.show_all_memos(),
                   any(n["closed"] for n in app.store.notes))
        self._item(menu, "이 메모 지우기", lambda *_: app.delete_note(self))
        self._item(menu, "방금 지운 메모 되살리기", lambda *_: app.restore_note(),
                   bool(app.store.trash))
        sep()
        it, sub, group = Gtk.MenuItem(label="비침 정도"), Gtk.Menu(), None
        for value, name in OPACITY:
            r = Gtk.RadioMenuItem.new_with_label_from_widget(group, name)
            group = group or r
            r.set_active(app.store.settings["opacity"] == value)
            r.connect("toggled", lambda w, v=value: w.get_active() and app.set_opacity(v))
            sub.append(r)
        it.set_submenu(sub)
        menu.append(it)
        it, sub = Gtk.MenuItem(label="설정"), Gtk.Menu()
        self._check(sub, "컴퓨터 켜면 자동으로 열기", os.path.exists(AUTOSTART), app.set_autostart)
        if Shortcut.available():
            self._check(sub, "Super+K로 전부 숨기기/꺼내기", Shortcut.is_on(), Shortcut.set)
        self._check(sub, "유료 기능 미리 써보기 (테스트용)", pro, app.set_pro)
        it.set_submenu(sub)
        menu.append(it)
        self._item(menu, f"{APP_NAME} 끝내기", lambda *_: app.quit_all())
        return menu


class Shortcut:
    """우분투(GNOME) 설정에 전체 숨기기 단축키를 넣고 뺀다. 다른 단축키는 건드리지 않는다."""

    BASE = "org.gnome.settings-daemon.plugins.media-keys"
    PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/norang-memo/"
    KEY = "<Super>k"

    @classmethod
    def available(cls):
        src = Gio.SettingsSchemaSource.get_default()
        return bool(src and src.lookup(cls.BASE, True)
                    and src.lookup(cls.BASE + ".custom-keybinding", True))

    @classmethod
    def is_on(cls):
        return cls.PATH in Gio.Settings.new(cls.BASE).get_strv("custom-keybindings")

    @classmethod
    def set(cls, on):
        base = Gio.Settings.new(cls.BASE)
        paths = [p for p in base.get_strv("custom-keybindings") if p != cls.PATH]
        item = Gio.Settings.new_with_path(cls.BASE + ".custom-keybinding", cls.PATH)
        if on:
            item.set_string("name", f"{APP_NAME} 전부 숨기기/꺼내기")
            item.set_string("command", f"{PROG} --toggle")
            item.set_string("binding", cls.KEY)
            paths.append(cls.PATH)
        base.set_strv("custom-keybindings", paths)
        if not on:
            for k in ("name", "command", "binding"):
                item.reset(k)
        Gio.Settings.sync()


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.memos = []
        self.store = None
        for name, text in (("toggle", "메모를 전부 숨기거나 다시 꺼낸다"),
                           ("new", "새 메모를 만든다"),
                           ("autostart", "로그인할 때 조용히 켠다")):
            self.add_main_option(name, 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE, text, None)

    @property
    def pro(self):
        return bool(self.store.settings.get("pro"))

    def do_startup(self):
        Gtk.Application.do_startup(self)
        # 명령어 메모를 열 때 제목 글자가 저절로 선택되지 않게 한다.
        Gtk.Settings.get_default().set_property("gtk-entry-select-on-focus", False)
        self.hold()  # 메모를 다 숨겨도 꺼지지 않게 한다
        self.store = Store()
        if not self.store.first_run:
            self.store.save_soon()  # 옛 형식을 고쳐 읽었으면 바로 새 형식으로 남긴다
        self.css = Gtk.CssProvider()
        self._load_css()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if self.store.first_run:
            self.store.notes.append(new_note(text=WELCOME, w=240, h=190))
            self.store.save()
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.quit_all)
        for note in self.store.notes:
            self._open(note, show=not note["closed"])

    def do_shutdown(self):
        if self.store:
            self.store.save()
        Gtk.Application.do_shutdown(self)

    def do_command_line(self, cmd):
        opts = cmd.get_options_dict()
        started = not cmd.get_is_remote()
        if opts.contains("new"):
            self.add_note()
        elif opts.contains("toggle"):
            if not started:
                self.toggle_all()
        elif opts.contains("autostart"):
            pass
        elif not started or not any(m.get_visible() for m in self.memos):
            self.show_all_memos()
        return 0

    def _open(self, note, show=True):
        memo = Memo(self, note)
        self.memos.append(memo)
        if show:
            memo.show()
        return memo

    def add_note(self, kind="text", near=None):
        note = new_note(kind)
        if near:
            x, y = near.get_position()
            note["x"], note["y"] = x + 26, y + 26
        self.store.notes.append(note)
        memo = self._open(note)
        memo.bring_up(focus=True)
        self.store.save_soon()
        return memo

    def show_all_memos(self):
        if not self.memos:
            self.add_note()
            return
        for m in self.memos:
            m.bring_up()
        self.memos[-1].bring_up(focus=True)
        self.store.save_soon()

    def toggle_all(self):
        """하나라도 최소화돼 있으면 꺼내고, 아니면 숨긴다. 따로 닫은 메모는 건드리지 않는다."""
        mine = [m for m in self.memos if not m.note["closed"]]
        if not mine:
            self.show_all_memos()
        elif all(m.get_visible() and not m.minimized for m in mine):
            for m in mine:
                m.hide()
        else:
            for m in mine:
                m.bring_up()

    def delete_note(self, memo):
        n = memo.note
        empty = not (n["text"].strip() if n["kind"] == "text" else n["rows"])
        if not empty and not self.confirm(
                memo, "이 메모를 지울까요?",
                "지운 뒤에도 메뉴의 ‘방금 지운 메모 되살리기’로 되돌릴 수 있어요.", "지우기"):
            return
        if not empty:
            self.store.trash.append(n)
        self.store.notes.remove(n)
        self.memos.remove(memo)
        memo.destroy()
        if not any(m.get_visible() for m in self.memos):
            self.show_all_memos()
        self.store.save_soon()

    def restore_note(self):
        if self.store.trash:
            note = self.store.trash.pop()
            note["closed"] = False
            self.store.notes.append(note)
            self._open(note).bring_up(focus=True)
            self.store.save_soon()

    def _load_css(self):
        self.css.load_from_data((BASE_CSS + color_css(self.store.settings["opacity"])).encode())

    def set_opacity(self, percent):
        self.store.settings["opacity"] = percent
        self._load_css()
        self.store.save_soon()

    def set_pro(self, on):
        self.store.settings["pro"] = on
        for m in self.memos:
            m.apply_color()
        self.store.save_soon()

    def set_autostart(self, on):
        if on:
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            with open(AUTOSTART, "w", encoding="utf-8") as f:
                f.write(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\n"
                        f"Exec={PROG} --autostart\nIcon={PROG}\nTerminal=false\n")
        elif os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)

    def need_pro(self, parent):
        if self.pro:
            return True
        self._dialog(parent, Gtk.ButtonsType.OK, "유료 버전에 들어갈 기능이에요",
                     "지금은 시험판이라 메뉴의 설정 → ‘유료 기능 미리 써보기’를 켜면 "
                     "바로 써볼 수 있어요.")
        return False

    def confirm(self, parent, title, text, yes):
        return self._dialog(parent, Gtk.ButtonsType.NONE, title, text,
                            (("취소", Gtk.ResponseType.CANCEL), (yes, Gtk.ResponseType.OK))
                            ) == Gtk.ResponseType.OK

    def _dialog(self, parent, buttons, title, text, extra=()):
        d = Gtk.MessageDialog(transient_for=parent, modal=True, buttons=buttons, text=title)
        d.format_secondary_text(text)
        for label, resp in extra:
            d.add_button(label, resp)
        d.set_keep_above(True)
        r = d.run()
        d.destroy()
        return r

    def quit_all(self, *_):
        self.store.save()
        self.quit()
        return False


def main():
    GLib.set_prgname(PROG)
    GLib.set_application_name(APP_NAME)
    if "--version" in sys.argv[1:]:
        print(PROG, VERSION)
        return 0
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())

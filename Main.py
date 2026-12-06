"""
Hyperion - screen-reading quiz assistant (PyAutoGUI + google-genai + Pydantic)

Setup (Windows):
    pip install pyautogui keyboard pillow pydantic google-genai

API Key Profiles:
    Saved locally in hyperion_profiles.json (next to Main.py).
    At startup, press Enter to load your last-used profile instantly, pick a profile number,
    or create/delete profiles.

Controls:
    ESC (hold briefly) ........ stop the bot
    Mouse to top-left corner .. PyAutoGUI failsafe stop

Terminal output looks like Minecraft chat:   <Hyperion> message
Set NO_COLOR=1 to turn colors off.
"""

import ctypes
import difflib
import getpass
import hashlib
import json
import os
import re
import shutil
import sys
import textwrap
import time
from pathlib import Path
from typing import Literal, Optional

import keyboard
import pyautogui
from PIL import Image, ImageChops, ImageGrab, ImageStat
from pydantic import BaseModel, Field, ValidationError
from google import genai
from google.genai import types

# Fix Windows display scaling (125%/150%) so clicks land accurately
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

# --- SETTINGS ---------------------------------------------------------------
NAME = "Hyperion"
VERSION = "v4.9"
TITLE = f"{NAME} {VERSION}"

ASK_FOR_KEYS = True             # Show the profile / key menu at startup
MAX_KEYS = 10                   # Maximum number of API keys per profile
PROFILES_FILE = Path(__file__).resolve().parent / "hyperion_profiles.json"

DEFAULT_API_KEY = ""

# Fast & quota-friendly first; falls back to Pro only if lighter models are busy
MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-3.5-pro",
    "gemini-3.8-pro",
]

START_DELAY = 5                 # Seconds before starting after you run the script
DELAY_AFTER_DROPDOWN = 0.25     # Fast pause right after opening a dropdown menu
DELAY_AFTER_NAV = 0.35          # Short pause after clicking Next / OK / Continue
DELAY_AFTER_SCROLL = 0.4        # Let the page settle after scrolling
DELAY_ON_ERROR = 3.0            # Pause after a recoverable error
STEP_DELAY = 0.10               # Pause between consecutive clicks (e.g. Select ALL options)
MOVE_DURATION = 0.03            # Mouse travel time (seconds)
DROPDOWN_HOVER_DELAY = 0.08     # Brief hover before clicking a dropdown option so it highlights

# Fast filling + instant Submit / Sub-Submit
CLICK_SETTLE_DELAY = 0.03
TYPE_INTERVAL = 0.005
FILL_STEP_DELAY = 0.03
SUB_SUBMIT_DELAY = 0.25
SUBMIT_AFTER_FILL_DELAY = 0.06
DELAY_AFTER_FILL = 0.12

# Smart waiting: after Submit/Next, continue the moment the page visibly changes
WAIT_FOR_PAGE_TIMEOUT = 1.4
SCREEN_CHANGE_THRESHOLD = 1.0
POLL_INTERVAL = 0.07
SETTLE_AFTER_CHANGE = 0.10

# Motion / video question detection (unlimited frames until motion stops)
VIDEO_CHECK_DELAY = 0.30
VIDEO_MOTION_THRESHOLD = 0.8
VIDEO_FRAME_INTERVAL = 0.85
VIDEO_STILL_LIMIT = 3

# Always-scroll peek to check for extra information below the fold
AUTO_SCROLL_CHECK = True
AUTO_SCROLL_NOTCHES = 5
AUTO_SCROLL_SETTLE = 0.20

DEFAULT_SCROLL_NOTCHES = 4
MAX_SCROLL_NOTCHES = 15
MAX_CONSECUTIVE_SCROLLS = 8
SCROLL_UNIT = 120 if sys.platform == "win32" else 1

MAX_PAGE_NOTE_CHARS = 2500
MAX_STORY_CHARS = 24000

MAX_IMAGE_SIDE = 1568
DROPDOWN_IMAGE_SIDE = 2048      # Higher resolution when a dropdown is open for pinpoint row clicks
MAX_STEPS_PER_SCREEN = 12
STUCK_WARN_AFTER = 3
STUCK_STOP_AFTER = 8
DRY_RUN = False

# Cooldowns (seconds)
COOLDOWN_RATE_LIMIT = 60
COOLDOWN_DAILY_QUOTA = 3600
COOLDOWN_UNAVAILABLE = 15

# Buttons the bot must never click
FORBIDDEN_TARGETS = re.compile(
    r"\b(exit|log\s?out|sign\s?out|quit|close|end\s+(quiz|test|session))\b|^\s*done\s*[.!]?\s*$",
    re.IGNORECASE,
)

# Intermediate sub-submit buttons that must be clicked BEFORE the main Submit
SUB_SUBMIT_LABELS = re.compile(
    r"\b(apply|add|verify|test|run|set|lock|update|confirm\s+step|check\s+part)\b",
    re.IGNORECASE,
)

# Main submit / advance buttons
SUBMIT_LABELS = re.compile(
    r"\b(submit|check|enter|send|confirm|finish|next|continue|save|done|ok)\b",
    re.IGNORECASE,
)

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.01


# --- MINECRAFT-STYLE CHAT LOG -----------------------------------------------
def _enable_ansi() -> bool:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if sys.platform == "win32":
        try:
            os.system("")
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass
    return True


try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

USE_COLOR = _enable_ansi()


class MC:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    GOLD = "\033[33m"
    GRAY = "\033[37m"
    DARK_GRAY = "\033[90m"
    GREEN = "\033[92m"
    AQUA = "\033[96m"
    RED = "\033[91m"
    PURPLE = "\033[95m"
    LIGHT_BLUE = "\033[38;5;117m"
    YELLOW = "\033[93m"
    WHITE = "\033[97m"


if not USE_COLOR:
    for _name in [k for k in vars(MC) if k.isupper()]:
        setattr(MC, _name, "")

SCREEN_COLORS = {
    "answer_submit": MC.GREEN,
    "open_dropdown": MC.AQUA,
    "navigation": MC.AQUA,
    "scroll": MC.YELLOW,
    "reading": MC.LIGHT_BLUE,
    "watch_video": MC.PURPLE,
    "wait": MC.GRAY,
}


def _chat_prefix() -> str:
    return f"{MC.GRAY}<{MC.LIGHT_BLUE}{NAME}{MC.GRAY}>{MC.RESET} "


def say(msg, color=MC.WHITE, tag: Optional[str] = None):
    plain_prefix = f"<{NAME}> "
    tag_str, plain_tag = "", ""
    if tag:
        tag_str = f"{MC.GOLD}[{tag}]{MC.RESET} "
        plain_tag = f"[{tag}] "
    indent = len(plain_prefix) + len(plain_tag)
    width = max(30, shutil.get_terminal_size((100, 20)).columns - 1 - indent)
    lines = textwrap.wrap(str(msg), width=width, break_long_words=True) or [""]
    print(_chat_prefix() + tag_str + color + lines[0] + MC.RESET)
    for line in lines[1:]:
        print(" " * indent + color + line + MC.RESET)


def system(msg, color=MC.YELLOW):
    print(f"{color}{msg}{MC.RESET}")


def action(msg):
    prefix = "(dry run) " if DRY_RUN else ""
    print(f"{MC.LIGHT_BLUE}* {NAME} {prefix}{msg}{MC.RESET}")


def warn(msg):
    say(msg, MC.YELLOW)


def fail(msg):
    say(msg, MC.RED)


def think(msg):
    say(msg, MC.DARK_GRAY, tag="thinking")


# --- API KEYS & PROFILES ----------------------------------------------------
def mask_key(key: str) -> str:
    return f"{key[:4]}...{key[-4:]}" if len(key) > 10 else "****"


def _split_keys(raw: str) -> list[str]:
    return [t for t in re.split(r"[,\s;]+", raw.strip()) if t]


def _dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def looks_like_key(key: str) -> bool:
    return len(key) >= 20 and re.fullmatch(r"[A-Za-z0-9_.\-]+", key) is not None


def load_env_keys() -> list[str]:
    found: list[str] = []
    for var in ("GEMINI_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        found += _split_keys(os.environ.get(var, ""))
    if DEFAULT_API_KEY:
        found.append(DEFAULT_API_KEY)
    return _dedupe(found)[:MAX_KEYS]


def load_profiles_store() -> dict:
    if not PROFILES_FILE.exists():
        return {"last_used": "", "profiles": {}}
    try:
        data = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
            return {"last_used": data.get("last_used", ""), "profiles": data["profiles"]}
    except Exception as e:
        warn(f"Could not read {PROFILES_FILE.name}: {e}")
    return {"last_used": "", "profiles": {}}


def save_profiles_store(store: dict):
    try:
        PROFILES_FILE.write_text(json.dumps(store, indent=2), encoding="utf-8")
    except Exception as e:
        warn(f"Could not save {PROFILES_FILE.name}: {e}")


def _read_key_line(n: int) -> str:
    print(f"{_chat_prefix()}{MC.GOLD}Key {n}/{MAX_KEYS}{MC.RESET} > ", end="", flush=True)
    return getpass.getpass("")


def _prompt_line(label: str) -> str:
    print(f"{_chat_prefix()}{MC.GOLD}{label}{MC.RESET} > ", end="", flush=True)
    return input().strip()


def _enter_keys_interactive(fallback_keys: Optional[list[str]] = None) -> list[str]:
    say(f"Paste up to {MAX_KEYS} Google API keys (input is hidden, one per line or comma-separated).", MC.GRAY)
    say("Press Enter on an empty line when done.", MC.GRAY)

    keys: list[str] = []
    while len(keys) < MAX_KEYS:
        tokens = _split_keys(_read_key_line(len(keys) + 1))
        if not tokens:
            if keys:
                break
            if fallback_keys:
                return fallback_keys
            fail("I need at least one key. Paste one and press Enter.")
            continue

        for tok in tokens:
            if len(keys) >= MAX_KEYS:
                warn(f"Only {MAX_KEYS} keys fit. Ignoring the rest.")
                break
            if not looks_like_key(tok):
                fail("That doesn't look like a Google API key. Skipping it.")
                continue
            if tok in keys:
                warn(f"Duplicate key {mask_key(tok)}. Skipping it.")
                continue
            keys.append(tok)
            say(f"Key {len(keys)} added: {mask_key(tok)}", MC.GREEN)

    return keys


def collect_api_keys(env_keys: list[str]) -> list[str]:
    """Profile menu: load a saved profile instantly, create/delete profiles, or enter keys manually."""
    store = load_profiles_store()
    profiles: dict[str, list[str]] = store["profiles"]
    last_used: str = store.get("last_used", "")

    if not ASK_FOR_KEYS or not sys.stdin.isatty():
        if last_used and profiles.get(last_used):
            return profiles[last_used]
        return env_keys

    while True:
        names = list(profiles.keys())
        print()
        say("API Key Profiles:", MC.YELLOW)
        if names:
            for idx, pname in enumerate(names, 1):
                klist = profiles[pname]
                star = f" {MC.GREEN}(last used - press Enter){MC.RESET}" if pname == last_used else ""
                preview = ", ".join(mask_key(k) for k in klist[:3]) + ("..." if len(klist) > 3 else "")
                print(f"  {MC.GOLD}[{idx}]{MC.RESET} {MC.WHITE}{pname}{MC.RESET} "
                      f"{MC.GRAY}({len(klist)} key(s): {preview}){MC.RESET}{star}")
        else:
            say("No saved profiles yet.", MC.GRAY)

        print(f"  {MC.GOLD}[N]{MC.RESET} {MC.AQUA}New / overwrite profile{MC.RESET}")
        if names:
            print(f"  {MC.GOLD}[D]{MC.RESET} {MC.RED}Delete a profile{MC.RESET}")
        print(f"  {MC.GOLD}[M]{MC.RESET} {MC.GRAY}Enter keys manually (don't save){MC.RESET}")

        choice = _prompt_line("Choose profile")

        # Press Enter -> load last-used profile (or env keys) immediately
        if not choice:
            if last_used and profiles.get(last_used):
                say(f"Loaded profile '{last_used}' ({len(profiles[last_used])} key(s)).", MC.GREEN)
                return profiles[last_used]
            if env_keys:
                say(f"Using {len(env_keys)} saved environment key(s).", MC.GREEN)
                return env_keys
            warn("No default profile yet. Type N to create one or M to enter keys.")
            continue

        # Load by number or exact profile name
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            chosen = names[int(choice) - 1]
            store["last_used"] = chosen
            save_profiles_store(store)
            say(f"Loaded profile '{chosen}' ({len(profiles[chosen])} key(s)).", MC.GREEN)
            return profiles[chosen]

        if choice in profiles:
            store["last_used"] = choice
            save_profiles_store(store)
            say(f"Loaded profile '{choice}' ({len(profiles[choice])} key(s)).", MC.GREEN)
            return profiles[choice]

        cmd = choice.lower()
        if cmd == "n":
            pname = _prompt_line("Profile name (e.g. school, backup)")
            if not pname:
                warn("Cancelled.")
                continue
            new_keys = _enter_keys_interactive()
            if new_keys:
                profiles[pname] = new_keys
                store["last_used"] = pname
                save_profiles_store(store)
                say(f"Saved profile '{pname}' with {len(new_keys)} key(s) to {PROFILES_FILE.name}.", MC.GREEN)
                return new_keys
            continue

        if cmd == "d" and names:
            del_choice = _prompt_line("Number or name of profile to delete")
            target = None
            if del_choice.isdigit() and 1 <= int(del_choice) <= len(names):
                target = names[int(del_choice) - 1]
            elif del_choice in profiles:
                target = del_choice
            if target:
                del profiles[target]
                if store.get("last_used") == target:
                    store["last_used"] = next(iter(profiles), "")
                save_profiles_store(store)
                say(f"Deleted profile '{target}'.", MC.YELLOW)
            else:
                warn("Profile not found.")
            continue

        if cmd == "m":
            return _enter_keys_interactive(fallback_keys=env_keys)

        warn("Invalid choice. Pick a profile number, N, D, or M.")


class KeyRing:
    def __init__(self, keys: list[str]):
        self.keys = list(keys)
        self.clients = [genai.Client(api_key=k) for k in self.keys]
        self.dead = [False] * len(self.keys)
        self.cooldown: dict[tuple[int, str], float] = {}
        self.active = 0

    def __len__(self) -> int:
        return len(self.keys)

    def alive(self) -> bool:
        return any(not d for d in self.dead)

    def order(self) -> list[int]:
        n = len(self.keys)
        return [(self.active + j) % n for j in range(n)]

    def usable(self, i: int, model: str) -> bool:
        return not self.dead[i] and self.cooldown.get((i, model), 0) <= time.monotonic()

    def block(self, i: int, model: str, seconds: float):
        self.cooldown[(i, model)] = time.monotonic() + seconds

    def kill(self, i: int):
        self.dead[i] = True

    def label(self, i: int) -> str:
        return f"Key {i + 1} ({mask_key(self.keys[i])})"


class StoryMemory:
    def __init__(self):
        self.title = ""
        self.pages: list[str] = []

    def __len__(self) -> int:
        return len(self.pages)

    def clear(self):
        self.title = ""
        self.pages = []

    def add(self, notes: Optional[str], title: Optional[str] = "", new_passage: bool = False) -> bool:
        if new_passage:
            self.clear()
        title = (title or "").strip()
        if title and (new_passage or not self.title):
            self.title = title

        notes = (notes or "").strip()[:MAX_PAGE_NOTE_CHARS]
        if len(notes) < 20:
            return False
        for old in self.pages:
            if difflib.SequenceMatcher(None, notes[:600], old[:600]).ratio() > 0.85:
                return False

        self.pages.append(notes)
        while sum(len(p) for p in self.pages) > MAX_STORY_CHARS:
            k = max(range(len(self.pages)), key=lambda i: len(self.pages[i]))
            if len(self.pages[k]) <= 300:
                break
            self.pages[k] = self.pages[k][: len(self.pages[k]) // 2]
        return True

    def render(self) -> str:
        if not self.pages:
            return "\n\nSTORY MEMORY: (empty - no passage has been read yet)\n"
        head = f"Title: {self.title}\n" if self.title else ""
        body = "\n".join(f"[Page {n}] {p}" for n, p in enumerate(self.pages, 1))
        return ("\n\nSTORY MEMORY (notes from the pages of the current passage that you already read; "
                "treat them as the passage text):\n" + head + body + "\n")


# --- SCHEMA -----------------------------------------------------------------
class ActionStep(BaseModel):
    action: Literal["click", "type", "enter", "scroll"]
    box_2d: Optional[list[int]] = Field(
        default=None,
        description="[ymin, xmin, ymax, xmax] scaled 0-1000. Required for click/type. "
                    "For dropdown options, tightly wrap ONLY the single target row.",
    )
    text: Optional[str] = Field(default=None, description="Only for 'type'.")
    scroll_amount: Optional[int] = Field(
        default=None,
        description="Only for 'scroll': wheel notches. Positive = scroll DOWN, negative = scroll UP.",
    )
    target: Optional[str] = Field(
        default=None,
        description="Visible label of the element (e.g. 'Option B', 'Dropdown 1', 'True', 'Submit', 'Next').",
    )


class BotPlan(BaseModel):
    reasoning: str
    option_checks: list[str] = Field(
        default_factory=list,
        description="For MCQ, 'Select ALL that apply', or multi-row True/False dropdowns: evaluate EVERY item "
                    "independently (e.g. 'Row 1: True - 3:4', 'Row 2: True - 3/4'). Empty if none.",
    )
    steps: list[ActionStep]
    screen_type: Literal[
        "answer_submit", "open_dropdown", "navigation", "scroll", "reading", "watch_video", "wait"
    ] = "answer_submit"
    summary: str = ""
    passage_title: str = ""
    passage_notes: str = ""
    starts_new_passage: bool = False


PROMPT = """
You are an expert, high-accuracy classroom math, science & English quiz assistant looking at full-screen screenshot(s).

NOTE ON MULTIPLE IMAGES:
- You may receive MULTIPLE chronological frames of a motion/video animation, OR a PRIMARY VIEW plus a SCROLLED-DOWN VIEW showing extra content below the fold.
- Always use the PRIMARY (or latest still) view for `box_2d` coordinates. If the element you need to click/type is ONLY visible in the SCROLLED-DOWN VIEW, return a single `scroll` step down first instead of guessing its coordinates.

CHECK RULE 1 FIRST before doing any math:
1. ALREADY ANSWERED / EXPLANATION / POPUPS:
   - If you see an "Explanation" box, a green checkmark, or a "Next" / "Continue" / "OK" / "Got it" button:
     DO NOT click any dropdowns, blanks, or options!
     Return a single "click" step on the "Next" / "Continue" / "OK" button and set screen_type="navigation".
   - IMPORTANT EXCEPTION: A warning banner like "Please specify the answer" (even if it has a red X close icon) means the question is NOT answered yet! Ignore the banner and fill the unanswered dropdowns/blanks instead of clicking Submit or the banner's X.
   - EXCEPTION: A story/passage page with a page-turn button is NOT an explanation screen. Use rule 10 for it.

2. NEVER CLICK EXIT BUTTONS:
   - NEVER click "Done", "Exit", "Logout", "End", "Close", or browser tabs/close buttons.

3. MOTION / VIDEO / ANIMATION QUESTIONS:
   - If a video or animation has a Play button that has NOT been played yet, click Play and set screen_type="watch_video".
   - If you received multiple chronological frames of a motion/video question, trace the ENTIRE movement/sequence from Frame 1 to the final frame in `reasoning` before answering.
   - If a video/animation clearly has NOT finished, return empty steps and set screen_type="watch_video".

4. SOLVE CAREFULLY IN `reasoning` AND `option_checks` BEFORE ACTING:
   - Read EVERY word, number, fraction, diagram, and arrow across ALL provided views.
   - For ANY question with options (especially "Select ALL that apply", checkboxes, or multi-row True/False dropdowns):
     Populate `option_checks` with ONE entry for EVERY visible option or row stating TRUE/FALSE (or the exact dropdown value) and why.
     Do NOT stop after finding one TRUE option!
   - For hidden flow diagrams (Input -> Plan 1 -> Plan 2 -> Output): work BACKWARDS from Output through Plan 2, then verify Plan 1 on at least two rows.

5. DROPDOWN MENUS (PRECISION MODE — ONE AT A TIME):
   - CRITICAL: A dropdown showing "-1", "--", "Select", "Choose", or blank is UNANSWERED! NEVER click Submit while ANY dropdown on the screen still shows "-1", "--", "Select", or blank!
   - If a dropdown menu is ALREADY OPEN (showing a vertical list of options like "-1 / True / False"):
     * Read EVERY option in the open list carefully from top to bottom in `reasoning`.
     * Set `box_2d` TIGHTLY around ONLY the single target option row (exact ymin and ymax of that one row — do NOT click "-1" or neighboring rows!).
     * Return a "click" step on that option.
     * ONLY add a "click" on "Submit" if EVERY OTHER dropdown/blank on the screen is ALREADY answered (none showing "-1" or empty). If any other dropdown still shows "-1", set screen_type="open_dropdown" and do NOT click Submit yet!
   - If NO dropdown is open, and one or more dropdowns still show "-1", "--", "Select", or empty:
     * Return a SINGLE "click" step on the FIRST unanswered dropdown box (from top to bottom) to open it, and set screen_type="open_dropdown". Do NOT click Submit!

6. SUB-SUBMIT & MAIN SUBMIT BUTTONS (FAST SUBMISSION):
   - ALWAYS scan for BOTH sub-submit buttons (e.g., "Check", "Apply", "Add", "Confirm", "Save", "Verify") and the main "Submit" button.
   - Once ALL blanks, options, and dropdowns are filled (no "-1" or empty blanks left), click any sub-submit button first and the main "Submit" button last in the SAME plan.

7. MULTIPLE-CHOICE & "SELECT ALL THAT APPLY":
   - Single-choice MCQ: Return a "click" step on the ONE option marked TRUE in `option_checks`, plus any sub-submit and main "Submit" if visible.
   - "Select ALL that apply" / Multi-select: Return a separate "click" step for EVERY SINGLE option marked TRUE in `option_checks`, followed by any sub-submit and the main "Submit". Set screen_type="answer_submit".
   - If a TRUE option already appears selected/highlighted, DO NOT click it again. If a FALSE option appears selected, click it once to deselect it.

8. MULTIPLE TEXT BLANKS:
   - Return a "type" step for EACH empty blank in order (box_2d = that blank, text = its answer), followed by any sub-submit and the main "Submit" button (or "enter" if no Submit button). Set screen_type="answer_submit".
   - Skip blanks that already contain the correct answer.

9. CUT-OFF CONTENT / SCROLLING / WAITING:
   - If an option, blank, diagram, or Submit / Next button is only visible in the SCROLLED-DOWN VIEW (or still cut off), return ONE step: action="scroll", scroll_amount=4, box_2d on the main content area, and screen_type="scroll".
   - If loading, return empty steps and screen_type="wait".

10. READING PASSAGES / STORIES (English):
   - If the screen shows a story/passage meant to be READ and there is no question yet:
     * Set screen_type="reading". Fill `passage_notes` with ONLY the new text not in STORY MEMORY.
     * Return ONE "click" on the page-turn control (or ONE "scroll" step if the page must be scrolled).
   - QUESTIONS ABOUT A PASSAGE: answer from STORY MEMORY plus any visible passage text.

OUTPUT FORMAT:
- Fill `target` with the visible label of each element you act on.
- All box_2d coordinates must be [ymin, xmin, ymax, xmax] on a 0 to 1000 scale, tightly around the element.
"""


# --- HELPERS ----------------------------------------------------------------
class StopRequested(Exception):
    pass


class FatalError(Exception):
    pass


def check_stop():
    if keyboard.is_pressed("esc"):
        raise StopRequested()


def safe_sleep(seconds: float):
    end = time.monotonic() + seconds
    while True:
        check_stop()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.05, remaining))


def box_to_pixels(box_2d, screen_size):
    if not box_2d or len(box_2d) != 4:
        raise ValueError(f"bad box_2d: {box_2d}")
    ymin, xmin, ymax, xmax = (max(0, min(1000, int(v))) for v in box_2d)
    if ymin > ymax:
        ymin, ymax = ymax, ymin
    if xmin > xmax:
        xmin, xmax = xmax, xmin
    w, h = screen_size
    x = int(((xmin + xmax) / 2 / 1000) * w)
    y = int(((ymin + ymax) / 2 / 1000) * h)
    x = max(2, min(w - 2, x))
    y = max(2, min(h - 2, y))
    return x, y


def prepare_image(screenshot: Image.Image, max_side: int = MAX_IMAGE_SIDE) -> Image.Image:
    img = screenshot.convert("RGB")
    img.thumbnail((max_side, max_side))
    return img


def screen_fingerprint(screenshot: Image.Image) -> str:
    small = screenshot.convert("L").resize((64, 36))
    return hashlib.md5(small.tobytes()).hexdigest()


def _tiny(img: Image.Image) -> Image.Image:
    return img.convert("L").resize((128, 72))


def image_diff(img_a: Image.Image, img_b: Image.Image) -> float:
    return ImageStat.Stat(ImageChops.difference(_tiny(img_a), _tiny(img_b))).mean[0]


# --- MOTION CAPTURE & AUTO-SCROLL PEEK --------------------------------------
def capture_screen_bundle(
    screen_size,
    allow_scroll_peek: bool,
    fast_dropdown_mode: bool = False,
) -> tuple[Image.Image, list[tuple[str, Image.Image]]]:
    if fast_dropdown_mode:
        return ImageGrab.grab(), []

    first = ImageGrab.grab()
    safe_sleep(VIDEO_CHECK_DELAY)
    second = ImageGrab.grab()

    extra: list[tuple[str, Image.Image]] = []

    if image_diff(first, second) > VIDEO_MOTION_THRESHOLD:
        say("Motion/video detected — recording all frames until it finishes...", MC.PURPLE, tag="video")
        frames = [prepare_image(first), prepare_image(second)]
        last_raw = second
        still_count = 0

        while True:
            safe_sleep(VIDEO_FRAME_INTERVAL)
            nxt = ImageGrab.grab()
            if image_diff(last_raw, nxt) <= VIDEO_MOTION_THRESHOLD:
                still_count += 1
                if still_count >= VIDEO_STILL_LIMIT:
                    break
            else:
                still_count = 0
                last_raw = nxt
                frames.append(prepare_image(nxt))
                say(f"Recorded frame {len(frames)}...", MC.DARK_GRAY, tag="video")

        say(f"Video finished ({len(frames)} frames recorded). Solving now...", MC.PURPLE, tag="video")
        primary = last_raw
        for idx, fr in enumerate(frames[:-1], 1):
            extra.append((f"VIDEO FRAME {idx}/{len(frames)} (earlier in animation):", fr))
        return primary, extra

    primary = second

    if allow_scroll_peek and AUTO_SCROLL_CHECK and not DRY_RUN:
        cx, cy = screen_size[0] // 2, screen_size[1] // 2
        pyautogui.moveTo(cx, cy, duration=MOVE_DURATION)
        pyautogui.scroll(-AUTO_SCROLL_NOTCHES * SCROLL_UNIT)
        safe_sleep(AUTO_SCROLL_SETTLE)
        scrolled = ImageGrab.grab()

        if image_diff(primary, scrolled) > SCREEN_CHANGE_THRESHOLD:
            extra.append(("SCROLLED-DOWN VIEW (extra content below the fold; do NOT use for click box_2d):", scrolled))
            pyautogui.scroll(AUTO_SCROLL_NOTCHES * SCROLL_UNIT)
            safe_sleep(AUTO_SCROLL_SETTLE)

    return primary, extra


# --- MODEL + KEY FALLBACK ---------------------------------------------------
_dead_models: set[str] = set()
_model_cooldown: dict[str, float] = {}


def _has_code(text: str, *codes: str) -> bool:
    return any(re.search(rf"\b{c}\b", text) for c in codes)


def _classify_error(err: Exception) -> str:
    s = str(err)
    if (any(k in s for k in ("API_KEY_INVALID", "API key not valid", "UNAUTHENTICATED", "PERMISSION_DENIED"))
            or _has_code(s, "401", "403")):
        return "invalid_key"
    if "NOT_FOUND" in s or _has_code(s, "404"):
        return "dead_model"
    if "RESOURCE_EXHAUSTED" in s or _has_code(s, "429"):
        return "daily" if re.search(r"per\s?day", s, re.IGNORECASE) else "rate"
    if (any(k in s for k in ("UNAVAILABLE", "DEADLINE", "INTERNAL", "timed out", "Timeout"))
            or _has_code(s, "500", "503", "504")):
        return "busy"
    return "other"


def _parse_plan(response) -> BotPlan:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, BotPlan):
        return parsed
    text = getattr(response, "text", None)
    if not text:
        raise ValueError("empty response (possibly blocked by safety filters)")
    return BotPlan.model_validate_json(text)


def ask_gemini(
    screenshot: Image.Image,
    extra_images: list[tuple[str, Image.Image]],
    ring: KeyRing,
    story: StoryMemory,
    high_res_primary: bool = False,
) -> tuple[BotPlan, str, int]:
    if not ring.alive():
        raise FatalError("Every API key was rejected. Check your keys and restart Hyperion.")

    primary_side = DROPDOWN_IMAGE_SIDE if high_res_primary else MAX_IMAGE_SIDE
    contents: list = [PROMPT + story.render()]
    for label, img in extra_images:
        contents.append(label)
        contents.append(prepare_image(img))
    contents.append("PRIMARY VIEW (use this view for box_2d coordinates):")
    contents.append(prepare_image(screenshot, max_side=primary_side))

    last_err: Optional[Exception] = None

    for model_name in MODELS:
        if model_name in _dead_models or _model_cooldown.get(model_name, 0) > time.monotonic():
            continue

        for i in ring.order():
            if not ring.usable(i, model_name):
                continue
            try:
                response = ring.clients[i].models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=BotPlan,
                        temperature=0.0,
                    ),
                )
                plan = _parse_plan(response)
            except (ValidationError, ValueError) as e:
                last_err = e
                warn(f"{model_name} sent an unusable reply ({e}). Trying the next model...")
                break
            except Exception as e:
                last_err = e
                kind = _classify_error(e)
                if kind == "invalid_key":
                    ring.kill(i)
                    warn(f"{ring.label(i)} was rejected by Google. Removing it...")
                    if not ring.alive():
                        raise FatalError("Every API key was rejected. Check your keys and restart Hyperion.") from e
                    continue
                if kind in ("rate", "daily"):
                    ring.block(i, model_name, COOLDOWN_DAILY_QUOTA if kind == "daily" else COOLDOWN_RATE_LIMIT)
                    nxt = [j for j in ring.order() if j != i and ring.usable(j, model_name)]
                    if nxt:
                        warn(f"{ring.label(i)} is out of quota on {model_name}. Switching to {ring.label(nxt[0])}...")
                    else:
                        warn(f"{ring.label(i)} is out of quota on {model_name}. No other key is free for it.")
                    continue
                if kind == "dead_model":
                    _dead_models.add(model_name)
                    warn(f"{model_name} was not found. Skipping it from now on...")
                    break
                if kind == "busy":
                    _model_cooldown[model_name] = time.monotonic() + COOLDOWN_UNAVAILABLE
                    warn(f"{model_name} is busy. Switching models...")
                    break
                raise
            else:
                if ring.active != i and len(ring) > 1:
                    say(f"Now using {ring.label(i)}.", MC.GRAY)
                ring.active = i
                return plan, model_name, i

    raise last_err if last_err else RuntimeError(
        "every key is cooling down on every model; retrying shortly"
    )


# --- ACTIONS ----------------------------------------------------------------
def sanitize_plan(plan: BotPlan) -> list[ActionStep]:
    clean: list[ActionStep] = []
    steps = plan.steps[:MAX_STEPS_PER_SCREEN]

    if plan.screen_type in ("navigation", "open_dropdown", "scroll", "reading", "watch_video") and len(steps) > 1:
        steps = steps[:1]

    for step in steps:
        if step.target and FORBIDDEN_TARGETS.search(step.target):
            warn(f"Skipped forbidden button: {step.target!r}")
            continue
        if step.action in ("click", "type"):
            if not step.box_2d or len(step.box_2d) != 4:
                warn(f"Skipped {step.action} step with an invalid box: {step.box_2d}")
                continue
        if step.action == "type" and step.text is None:
            warn("Skipped a type step with no text")
            continue
        clean.append(step)
    return clean


def step_is_sub_submit(step: Optional[ActionStep]) -> bool:
    return bool(step and step.action == "click" and step.target and SUB_SUBMIT_LABELS.search(step.target))


def step_is_submit(step: Optional[ActionStep]) -> bool:
    if step is None:
        return False
    if step.action == "enter":
        return True
    return step.action == "click" and bool(step.target and SUBMIT_LABELS.search(step.target))


def gap_after(step: ActionStep, nxt: ActionStep) -> float:
    if step_is_sub_submit(step):
        return SUB_SUBMIT_DELAY
    if step.action == "type":
        return SUBMIT_AFTER_FILL_DELAY if step_is_submit(nxt) else FILL_STEP_DELAY
    return STEP_DELAY


def wait_for_change(timeout: float = WAIT_FOR_PAGE_TIMEOUT) -> bool:
    base = ImageGrab.grab()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        safe_sleep(POLL_INTERVAL)
        cur = ImageGrab.grab()
        if image_diff(base, cur) > SCREEN_CHANGE_THRESHOLD:
            safe_sleep(SETTLE_AFTER_CHANGE)
            return True
    return False


def type_text(text: str):
    text = text.strip()
    if text.isascii():
        pyautogui.write(text, interval=TYPE_INTERVAL)
    else:
        keyboard.write(text, delay=TYPE_INTERVAL)


def execute_step(step: ActionStep, screen_size, hover_before_click: bool = False):
    label = step.target or step.action
    if step.action == "click":
        x, y = box_to_pixels(step.box_2d, screen_size)
        action(f"clicks {label} {MC.DARK_GRAY}({x}, {y})")
        if not DRY_RUN:
            pyautogui.moveTo(x, y, duration=MOVE_DURATION)
            if hover_before_click:
                time.sleep(DROPDOWN_HOVER_DELAY)
            pyautogui.click()

    elif step.action == "type":
        x, y = box_to_pixels(step.box_2d, screen_size)
        action(f"types {step.text!r} into {label} {MC.DARK_GRAY}({x}, {y})")
        if not DRY_RUN:
            pyautogui.moveTo(x, y, duration=MOVE_DURATION)
            pyautogui.click()
            time.sleep(CLICK_SETTLE_DELAY)
            pyautogui.hotkey("ctrl", "a")
            if step.text.strip():
                type_text(step.text)
            else:
                pyautogui.press("backspace")

    elif step.action == "scroll":
        notches = step.scroll_amount if step.scroll_amount else DEFAULT_SCROLL_NOTCHES
        notches = max(-MAX_SCROLL_NOTCHES, min(MAX_SCROLL_NOTCHES, int(notches)))
        if step.box_2d and len(step.box_2d) == 4:
            x, y = box_to_pixels(step.box_2d, screen_size)
        else:
            x, y = screen_size[0] // 2, screen_size[1] // 2
        direction = "down" if notches > 0 else "up"
        action(f"scrolls {direction} {abs(notches)} notches {MC.DARK_GRAY}({x}, {y})")
        if not DRY_RUN:
            pyautogui.moveTo(x, y, duration=MOVE_DURATION)
            pyautogui.scroll(-notches * SCROLL_UNIT)

    elif step.action == "enter":
        action("presses Enter")
        if not DRY_RUN:
            pyautogui.press("enter")


# --- MAIN LOOP --------------------------------------------------------------
def run_bot():
    system(f"{NAME} joined the game", MC.LIGHT_BLUE)
    say(f"{TITLE} online.", MC.LIGHT_BLUE)

    try:
        keys = collect_api_keys(load_env_keys())
    except (KeyboardInterrupt, EOFError):
        print()
        system(f"{NAME} left the game", MC.LIGHT_BLUE)
        return

    if not keys:
        fail("No API keys available. Restart Hyperion and create a profile or paste a key.")
        system(f"{NAME} left the game", MC.LIGHT_BLUE)
        return

    ring = KeyRing(keys)
    say(f"Loaded {len(ring)} API key(s): " + ", ".join(mask_key(k) for k in ring.keys), MC.GRAY)
    say("Model chain: " + " -> ".join(MODELS), MC.GRAY)
    if DRY_RUN:
        warn("DRY RUN is on: actions are printed only, nothing is clicked.")
    say(f"Starting in {START_DELAY} seconds... switch to your quiz window now!", MC.YELLOW)
    say("Press ESC or move the mouse to the top-left corner to stop.", MC.GRAY)

    last_fp: Optional[str] = None
    last_screen_type: Optional[str] = None
    stuck_count = 0
    consecutive_scrolls = 0
    story = StoryMemory()

    try:
        safe_sleep(START_DELAY)

        while True:
            check_stop()
            pause = DELAY_AFTER_NAV

            try:
                screen_size = pyautogui.size()
                in_dropdown = last_screen_type == "open_dropdown"
                allow_peek = last_screen_type not in ("open_dropdown", "scroll")
                screenshot, extra_images = capture_screen_bundle(
                    screen_size,
                    allow_scroll_peek=allow_peek,
                    fast_dropdown_mode=in_dropdown,
                )
                fp = screen_fingerprint(screenshot)

                plan, used_model, key_idx = ask_gemini(
                    screenshot, extra_images, ring, story, high_res_primary=in_dropdown
                )
                saved_page = story.add(plan.passage_notes, plan.passage_title, plan.starts_new_passage)
                tag = f"{used_model} | {plan.screen_type}"
                if len(ring) > 1:
                    tag += f" | key {key_idx + 1}"
                if len(story):
                    tag += f" | story {len(story)}p"
                print()
                say(plan.summary or "Looking at the screen...",
                    SCREEN_COLORS.get(plan.screen_type, MC.WHITE), tag=tag)
                if plan.reasoning:
                    think(plan.reasoning)
                if plan.option_checks:
                    think("Options: " + " | ".join(plan.option_checks))
                if saved_page:
                    title = f' of "{story.title}"' if story.title else ""
                    say(f"Page {len(story)}{title} saved to story memory "
                        f"({len(story.pages[-1])} chars).", MC.LIGHT_BLUE, tag="reading")

                steps = sanitize_plan(plan)

                if steps and all(s.action == "scroll" for s in steps):
                    consecutive_scrolls += 1
                    if consecutive_scrolls > MAX_CONSECUTIVE_SCROLLS:
                        fail(f"Scrolled {consecutive_scrolls - 1} times in a row without progress. Stopping.")
                        break
                elif steps:
                    consecutive_scrolls = 0

                if steps and fp == last_fp:
                    stuck_count += 1
                else:
                    stuck_count = 0
                last_fp = fp if steps else None
                last_screen_type = plan.screen_type

                if stuck_count >= STUCK_STOP_AFTER:
                    fail(f"The screen has not changed after {stuck_count} attempts. Stopping to avoid a loop.")
                    break
                if stuck_count >= STUCK_WARN_AFTER:
                    warn(f"Screen unchanged ({stuck_count}x). Slowing down...")
                    safe_sleep(3)

                for idx, step in enumerate(steps):
                    check_stop()
                    execute_step(step, screen_size, hover_before_click=(in_dropdown and idx == 0))
                    if idx < len(steps) - 1:
                        safe_sleep(gap_after(step, steps[idx + 1]))

                submitted = any(step_is_submit(st) for st in steps)

                if DRY_RUN:
                    pause = DELAY_AFTER_NAV
                elif plan.screen_type == "watch_video":
                    pause = 1.2
                elif plan.screen_type == "open_dropdown":
                    pause = DELAY_AFTER_DROPDOWN
                elif plan.screen_type == "scroll" and steps:
                    pause = DELAY_AFTER_SCROLL
                elif steps and (submitted or plan.screen_type in ("navigation", "reading")):
                    wait_for_change()
                    pause = 0.0
                elif plan.screen_type == "answer_submit" and steps:
                    pause = DELAY_AFTER_FILL
                else:
                    pause = DELAY_AFTER_NAV

            except (StopRequested, pyautogui.FailSafeException, KeyboardInterrupt):
                raise
            except FatalError as e:
                fail(str(e))
                break
            except Exception as e:
                fail(f"{type(e).__name__}: {e}")
                pause = DELAY_ON_ERROR

            safe_sleep(pause)

    except StopRequested:
        print()
        warn("ESC pressed.")
    except pyautogui.FailSafeException:
        print()
        warn("Failsafe triggered (mouse in the top-left corner).")
    except KeyboardInterrupt:
        print()
        warn("Interrupted.")

    system(f"{NAME} left the game", MC.LIGHT_BLUE)


if __name__ == "__main__":
    run_bot()
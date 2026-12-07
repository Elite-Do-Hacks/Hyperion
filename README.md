<div align="center">

# 💠 HYPERION
**Fully Autonomous Screen-to-Answer Quiz & Form Engine.**

[![Platform](https://shields.io)](#)
[![Python](https://shields.io)](#)
[![AI Engine](https://shields.io)](#)
[![Failover](https://shields.io)](#)

*Scan. Solve. Advance. Zero Interruptions.*

</div>

---

## ⚡ Overview

**Hyperion** is a fully autonomous desktop automation engine powered by **Google Gemini**. Built for end-to-end execution rather than passive assistance, Hyperion reads your screen in real time, answers questions directly, and automatically navigates through entire multi-page quizzes or forms without manual intervention.

Running inside a sleek, **ANSI-colored Command Prompt (CMD) interface**, Hyperion combines **Adaptive Model Escalation** (scaling dynamically from **Gemini 3.5 Flash-Lite** up to **Gemini 3.8 Pro**) with a **5-Key Failover System** so your session never stalls due to busy servers or quota limits.

## ✨ Key Features

* **🧠 Adaptive Model Priority & Escalation:** Starts with the ultra-fast **Gemini 3.5 Flash-Lite** for instant, low-latency responses. If a model is busy, overloaded, or hits a usage limit, Hyperion automatically escalates through higher-tier models up to **Gemini 3.8 Pro** to keep execution moving smoothly.
* **🔄 10-Key Gemini Failover Rotation:** Configure up to **10 Google Gemini API keys** right from the terminal prompt. Alongside model escalation, Hyperion seamlessly rotates across your active API keys whenever a key runs out of quota.
* **🤖 Pure Hands-Free Execution:** Built strictly for autonomous completion—Hyperion directly clicks, types, and progresses through tasks rather than displaying hints.
* **🔘 Multiple-Choice (MCQ) Solving:** Scans on-screen radio buttons, checkboxes, and option cards, selects the accurate answer, and locks it in.
* **🔽 Dropdown Menu Navigation:** Automatically opens dropdown lists, locates the matching option, and selects it.
* **⌨️ Fill-in-the-Blank Input:** Types concise, accurate responses directly into text fields and short-answer boxes.
* **⏭️ Smart Progression & Dialog Handling:** Automatically presses `Enter` or clicks navigation prompts like **Next**, **Continue**, **Submit**, or **OK** to jump to the next question or clear confirmation popups without pausing.
* **🛑 Dual Emergency Kill-Switch:** Instantly halt automation at any moment by pressing **`ESC`** or dragging your mouse cursor to any **corner of the screen** (PyAutoGUI fail-safe).
* **🎨 Rich ANSI Terminal Interface:** Runs in a lightweight, multi-color Windows CMD console with live color-coded logs for active API keys, model escalation tiers, and detected actions—no `.env` file editing required.

## 🛠️ Tech Stack

* **Core Logic:** Python
* **Multimodal AI:** Google Gemini API (`Gemini 3.5 Flash-Lite` → `Gemini 3.8 Pro` Priority Routing)
* **Screen Capture & Vision:** MSS / Pillow / OpenCV
* **Input & Navigation Automation:** PyAutoGUI / Win32 API
* **Terminal Styling:** ANSI Escape Sequences / Colorama

## 🚀 Getting Started

### Option 1: Standalone Executable (Recommended)
1. Go to the [**Releases**](https://github.com) page.
2. Download the latest `Hyperion.exe` release.
3. Run the executable to launch the ANSI-colored CMD console and enter between **1 and 10 Gemini API keys** when prompted.

### Option 2: Run from Source
1. **Clone the repository:**
   ```bash
   git clone https://github.com
   cd Hyperion
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Launch Hyperion:**
   ```bash
   python main.py
   ```

## 🎮 How It Works

1. Open your quiz or form on your primary monitor.
2. Launch **Hyperion** and input up to **5 Google Gemini API keys** into the interactive terminal prompt.
3. Start the autonomous loop:
   * Captures the active screen and sends visual context to **Gemini 3.5 Flash-Lite** first for maximum speed.
   * Automatically escalates to stronger models (up to **Gemini 3.8 Pro**) or rotates to the next API key if the active endpoint is busy or rate-limited, printing color-coded status updates in CMD.
   * Identifies the element type (**MCQ**, **Dropdown**, **Text Blank**, or **Navigation Prompt**).
   * Executes the click or keystroke, presses `Enter` / clicks **Next** or **OK**, and immediately moves to the next screen.
4. **Emergency Stop:** Press **`ESC`** or move your mouse cursor sharply into any **screen corner** to immediately abort the loop and regain manual control.

## ⚠️ Disclaimer

Hyperion is created strictly for **educational, accessibility, and automation research purposes**. Users are responsible for complying with the terms of service and policies of any platform they use this software with.

---

<div align="center">
  Built by <a href="https://github.com"><strong>Elite-Do-Hacks</strong></a>
</div>

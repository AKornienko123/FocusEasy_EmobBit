# FocusEase

**Guided Focusing with adaptive fuzzy questions and optional EmotiBit observations.**

FocusEase is a local web application that helps a person explore an unclear feeling or situation. It follows Eugene Gendlin's six-step **Focusing** method: choose a concern, notice the whole experience, find a word for it, check the fit, explore gently, and receive what comes. The process does not require an emotional change or a particular outcome.

# What is Focusing?

Focusing, developed by Eugene Gendlin, is a self-reflection technique that helps people pay attention to an often unclear sense of a situation.

Instead of immediately trying to solve a problem, users explore how the situation feels, find words to describe it, and notice whether anything changes.

FocusEase guides users through six steps:

1. Clearing a Space — Choose one concern.

2. Felt Sense — Notice how the situation feels.

3. Handle — Find a word or image.

4. Resonating — Check whether the description fits.

5. Asking — Explore what stands out.

6. Receiving — Notice and accept the outcome.

The application provides instructions, examples, optional questions, and a session summary.

## Features

- A six-step conversation with simple instructions and optional answers.
- Question adaptation through a **Mamdani fuzzy rule system**.
- Optional EmotiBit connection through the official **EmotiBit Oscilloscope** and local OSC streaming.
- An optional **2- or 5-minute calibration/preparation** before a sensor session.
- A personal sensor baseline, non-interrupting live observations, and a concise end-of-session comparison.
- Optional local session recording, with a downloadable ZIP containing answers, sensor data, observations, and the session report.

## Fuzzy Logic

The dialogue controller uses three descriptive inputs: **clarity** (self-reported 0–100), **fit** (how well a chosen word matches the feeling), and **information** (which details have been recorded). Each input has overlapping *low*, *medium*, and *high* membership functions.

| Rule | Conditions → decision |
| --- | --- |
| R1 | Clarity low, description unconfirmed → clarify. |
| R2 | Information low AND clarity medium → clarify. |
| R3 | Word fit low → clarify. |
| R4 | Word fit medium → check the fit. |
| R5 | Word fit high AND clarity medium → check the fit. |
| R6 | Word fit high AND information high → explore. |
| R7 | Clarity high AND information high → explore. |
| R8 | Information low AND clarity low → notice. |
| R9 | Information medium AND clarity medium → notice. |
| S1 | Clarity low → more examples and guidance. |
| S2 | Information low → more examples and guidance. |
| S3 | Clarity medium → mixed question style. |
| S4 | Clarity high AND information high → open question style. |
| B1 | Moderate sensor change AND low movement → consider an optional reflection. |
| B2 | Strong sensor change AND low movement → consider an optional reflection. |
| B3 | High movement → suppress ambiguous HR/EDA/temperature reflections. |
| B4 | A sustained movement change → offer an optional context reflection. |

Dialogue rules use minimum for AND, maximum for combining rule outputs, and centroid defuzzification. The final action ranking additionally weights each action centroid by its strongest activated rule; it is a custom selection step built on Mamdani outputs. The six Focusing steps still determine the overall sequence. The fuzzy rules alter selected question wording and optional observations; they do not classify emotions.

## EmotiBit

EmotiBit is optional. The app shows:

- **HR:** heart rate in beats per minute.
- **EDA / EA:** skin conductance in µS.
- **T1 / TH:** local sensor temperature in °C.
- **Movement:** an approximate accelerometer-derived movement estimate.

When enabled, the app offers a 2- or 5-minute calibration/preparation period. The last 30 seconds estimate a personal starting level for each available channel; these readings are marked as preparation and excluded from focusing time. If preparation is skipped or ends before 30 seconds, the app uses an **early-session baseline**, identified in the results. After a sensor reconnect, it establishes a fresh baseline while keeping the original session clock. The questionnaire separately asks for the user's starting intensity and clarity ratings; these are not inferred from sensor values.

Sustained changes in HR, EDA, temperature, or movement can appear as observations on the **left side of the chat** and as an optional reflection beside the question active when the shift was detected. The prompt invites the user to mention anything they noticed without claiming the sensor can identify a feeling or cause. Changes are compared with the user's own calibration level; HR/EDA/temperature reflections require available movement data and are suppressed during substantial movement. No fixed emotional or clinical categories are used. Up to four notable moments are included in the final summary.

## Installation and Running (macOS)

**Required:** macOS and Python 3.11 or newer. The app uses Python's standard library; no `pip install` is needed.

1. Download or clone the project.
2. In Terminal, run `cd "/path/to/FocusEasy_EmobBit"` followed by `./start_mac.command`.
3. FocusEase opens in your browser at `http://127.0.0.1:8765`. Keep Terminal open during the session; press **Control+C** to stop it.
4. If using EmotiBit, launch Oscilloscope separately, select the device, and enable OSC output to `127.0.0.1:12345`.

## Installation and Running (Windows)

**Required:** Windows 10/11, Python 3.11 or newer.

1. Download or clone this repository.
2. Run **`start_windows.bat`**.
3. Open `http://127.0.0.1:8765` if the browser does not open automatically.
4. Select **Use EmotiBit** if a sensor is available, and choose whether to save the session locally.
5. Follow the guided steps. At the end, open **Summary** or **Download session data**.

The FocusEase Python server uses the Python **standard library only**. No virtual environment or `pip install` is required for the chatbot itself.

## Setting up EmotiBit on Windows

1. Install the official [EmotiBit software for Windows](https://github.com/EmotiBit/ofxEmotiBit/releases), including **EmotiBit Oscilloscope**. Follow [EmotiBit Getting Started](https://github.com/EmotiBit/EmotiBit_Docs/blob/master/Getting_Started.md) to install any required drivers, prepare the Feather firmware, and configure the EmotiBit microSD Wi-Fi settings.
2. Connect the sensor and computer to the **same compatible 2.4 GHz Wi-Fi network**. A personal phone hotspot is often simpler than an enterprise network.
3. In the EmotiBit Oscilloscope installation's `data` directory, configure the OSC output using the supplied **`oscOutputSettings_FocusEase.xml`** (keep your original settings if needed). The local OSC destination is `127.0.0.1:12345`.
4. Run `start_windows.bat`. It attempts to launch Oscilloscope automatically. The first time, you may be asked to locate the installed executable.
5. In Oscilloscope, select your EmotiBit and enable **Output List → OSC**. This toggle is part of the Oscilloscope interface.
6. In FocusEase, select **Use EmotiBit**, check the connection, and begin when ready.

If the sensor is unavailable, FocusEase works normally without it. The sensor stream is processed locally; **USB charging is not used while the device is worn**.

## Session Data

When local saving is enabled, the application creates a new folder in the operating system's app-data folder: `~/Library/Application Support/FocusEase/sessions/` on macOS, `%LOCALAPPDATA%\FocusEase\sessions\` on Windows, or `$XDG_DATA_HOME/FocusEase/sessions/` (default `~/.local/share/FocusEase/sessions/`) on Linux. Session times share the same origin, including after the sensor is disconnected and re-enabled:

| File | Contents |
| --- | --- |
| `answers.csv` | Every displayed question and answer: UTC timestamps, relative times, stage, question ID, response time, fuzzy action/style and available sensor snapshot. |
| `sensor_seconds.csv` | One-second sensor means, UTC time, preparation/focusing phase, step and question context. |
| `observations.csv` | Sustained HR, EDA, temperature, or movement changes with baseline, difference, timestamp, question, and sensor-fuzzy rule strength. |
| `events.jsonl` | Chronological event log: preparation, questions, answers, observations and session end. |
| `conversation.json` | Dialogue messages with timestamps. |
| `session.json` | Session metadata, preparation, self-report and fuzzy decisions. |
| `report.json` / `report.md` | End-of-session results and notable moments. |

Timestamps are based on the computer clock when OSC packets arrive. A user can disable local saving before the session. Session files stay on the user's computer and are not transmitted by the app.

## References

- Eugene T. Gendlin, [The Classic Six Steps](https://focusing.org/sixsteps), International Focusing Institute.
- Hans-Heinrich Bothe & Edy Portmann (2026), *Computing with Words: An Introduction to Fuzzy Logic Use-Cases with Theory and Applications*, Springer. [DOI: 10.1007/978-3-032-24117-7](https://doi.org/10.1007/978-3-032-24117-7).
- [EmotiBit Getting Started](https://github.com/EmotiBit/EmotiBit_Docs/blob/master/Getting_Started.md) and [Oscilloscope Reference Manual](https://github.com/EmotiBit/EmotiBit_Docs/blob/master/EmotiBitOscilloscope_reference_manual.md).

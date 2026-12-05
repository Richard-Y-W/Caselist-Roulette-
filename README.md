# Caselist Roulette

A local research desk for policy debate teams. Search OpenCaselist, import an opponent's case, collect useful source passages, and create two native Google Docs:

1. **A clearly named Research Packet** with plain source excerpts, citations, and links.
2. **Funny Funny Prompt Backend — Not for Humans**, a visible handoff brief that tells ChatGPT what blocks the user wants and which evidence to use.

The teammate asks ChatGPT to read those documents and draft the blocks. The app itself does not call an AI model, require an AI API key, sign into ChatGPT, or automatically trigger ChatGPT. Connecting Drive in ChatGPT depends on the account's available features. Downloading and attaching the documents works as an alternative. ChatGPT writing a new Google Doc also depends on the tools available in that chat.

![Caselist Roulette research interface](docs/ui-preview.png)

## Start the app

**Packaged downloads — no GitHub login or Python installation required:**

- [Windows download](https://github.com/Richard-Y-W/Caselist-Roulette-/releases/latest/download/CaselistRoulette-Windows.zip)
- [Mac download (Apple silicon)](https://github.com/Richard-Y-W/Caselist-Roulette-/releases/latest/download/CaselistRoulette-macOS-arm64.zip)
- [Linux download (x86_64)](https://github.com/Richard-Y-W/Caselist-Roulette-/releases/latest/download/CaselistRoulette-Linux-x86_64.tar.gz)

Extract the download and follow `START-HERE.txt`. These links point to public **Releases**, not Actions artifacts. Actions artifacts require a GitHub login and are intended for build verification.

The Mac package uses a normal `.app` bundle. Extract the ZIP, open the extracted folder, and double-click `CaselistRoulette.app`. You can move it into Applications first if desired. It opens the local interface in your browser and provides an **Open research desk / Quit** window. Startup output is retained at `~/Library/Application Support/CaselistRoulette/logs/launcher.log`. The bundle is ad-hoc signed, not Developer ID signed or Apple-notarized. macOS may require approval on first launch; a successful CI launch does not establish Gatekeeper approval of a browser-downloaded copy on every Mac.

**Run from source instead:**

**Windows:** install [Python 3.13+](https://www.python.org/downloads/), download this repo as a ZIP and extract it, then double-click **Start Windows.bat**. First launch installs dependencies and opens your browser. Keep its terminal window open while using the app; close it to stop.

**macOS / Linux:** install Python 3.13+, open Terminal in the extracted repo folder, and run:

```sh
python3 bootstrap.py
```

On macOS, `Start Mac.command` is also supplied; macOS may require executable permissions (`chmod +x 'Start Mac.command'`). For a school-managed device, use the installation method permitted by your administrator.

Developers can instead run:

```sh
python -m venv .venv
# Activate .venv using your shell's normal command, then:
python -m pip install -e '.[dev]'
python run.py
```

The server binds **only to 127.0.0.1**, on an available port. Each teammate runs their own copy. Nobody hosts a server for the team. `python run.py --no-browser --port 8765` runs on a fixed port without opening a tab.

## Workflow

1. **Connections → OpenCaselist:** sign in with your own OpenCaselist / Tabroom credentials. The password is never saved. Session cookies stay in process memory.
2. **Find files:** Open Evidence is the default. Enter keywords, an author, or an exact phrase; choose all indexed years or a specific year. Results show complete files in the provider's relevance order, matching excerpts, and download buttons. This step does not download or parse every result. The provider returns at most 100 matches; narrow the query when the cap is reached. Team disclosures and your local library are separate search options.
3. **Download or answer:** use **Locate mentions** for paragraph/page locations, or download an unchanged original. Select up to six files and choose **Download uncut files** for a ZIP. Describe the opponent's claim, your side, and the blocks needed, then choose **Answer the argument → Google Docs**. Preparation runs in the background with progress, rate-limit waiting, and a stop button. It preserves complete sources alongside matching excerpts; it does not infer that a lexical match answers the claim.
4. **Upload a case:** import DOCX/PDF/TXT/MD files. Suggest keywords without AI, or include the opponent's material in the packet under a clearly labeled heading. Scanned PDFs need OCR; `.doc` needs conversion to `.docx`; Google Docs can be downloaded as `.docx` for import.
5. **Research packet:** name the job, describe what the opponent runs, your side, the blocks needed, and the requested speech / length / format. Arrange excerpts, section headings, and team notes.
6. **Create Google Docs:** create the research and prompt documents plus selected full-source documents in Drive. Open or share the returned links. Paste the app's handoff message into ChatGPT after connecting Drive there, or download the ZIP and attach the handoff and sources. The brief asks ChatGPT to classify supporting versus answering evidence, check mechanisms and scope, draft the requested blocks, and report evidence gaps. When Drive is already connected, the answer button publishes automatically after preparation.

No automatic highlighting, semantic ranking, or evidence fabrication. Excerpts retain original paragraph text in plain formatting. Noncontiguous excerpts are marked. Source citations and card boundaries are inferred and need review. Exported documents are research material, not automatically verified round-ready blocks.

## Google setup

For native Docs, follow [the Google setup guide](docs/GOOGLE_SETUP.md) or open **Connections → Google setup guide** in the app. One team maintainer creates a Google OAuth **Desktop app** client with the Drive API enabled, then distributes that configuration to teammates privately. Each person authorizes their own account. The app requests `drive.file`, not full Drive access. It creates a `Caselist Roulette — Team Research` folder; use Drive's UI to share or move that folder as appropriate. Each account initially creates its own output folder.

Without OAuth setup, choose an existing **Drive for desktop** folder in Connections. Index the team's files and use **Save to synced folder** to write two Word files there. Drive for desktop handles syncing; this option does not create native Docs. You can also download both files as a ZIP.

## Team handoff and data

- Code and setup instructions belong in GitHub. Private evidence, passwords, tokens, and client JSON files do not.
- Share the research folder with the team in Drive. Keep a coach and future captains involved in ownership and Google Cloud project access.
- Each device keeps its own SQLite index, tags, editable packets, and downloaded originals. They are **not** automatically shared or merged. Drive shares source files and exported documents. Do not put the live SQLite database in a synced folder.
- The current Open Evidence source selection and answer brief are saved locally, including across refreshes and app restarts. Clear the selection when starting a different research job. Identical excerpts are consolidated in prepared packets; all selected original files remain included.
- Private app data lives in `%LOCALAPPDATA%/CaselistRoulette` (Windows), `~/Library/Application Support/CaselistRoulette` (macOS), or `$XDG_DATA_HOME/caselist-roulette` / `~/.local/share/caselist-roulette` (Linux). Connections shows the exact path. `ROULETTE_DATA_DIR` overrides it for development.
- Google user tokens are stored in the OS credential store via `keyring`, when available. Without one, login is session-only. Desktop client metadata is stored in the local app database. Disconnect removes this device's saved tokens; revoke the grant in your Google account to revoke service access.
- No AI key is needed. Evidence text leaves the device only when the user publishes it to Google or copies originals to the selected shared folder. OpenCaselist receives its login credentials, searches, and download requests.
- Shared folder refresh is manual, processes at most 1,000 files per scan, excludes exports, skips identical files, and can be cancelled. File changes create a new indexed version; older versions remain available.

## Checks and builds

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python -m playwright install chromium
python scripts/browser_smoke.py
python scripts/browser_openev_smoke.py
python scripts/build_app.py
```

The build creates a standalone executable and a distributable archive in `dist/` for the current operating system. GitHub Actions tests every push. Pushing a version tag (such as `v1.0.0`) builds Windows, Apple silicon macOS, and Linux downloads and publishes them as public GitHub Release assets after the checks pass. Manual workflow runs build verification artifacts only. These are unsigned builds; normal OS trust prompts may apply. Source launchers remain available. Google Cloud OAuth registration and personal account authorization cannot be bundled into a build.

Tests cover extraction, searching, plain exports, prompt generation, folder scanning, local request protection, upstream API behavior, and mocked Google OAuth / uploads. Browser checks exercise import, source preview, packet edits, downloads, and mobile layout. Authenticated live OpenCaselist search/download and native Google Docs creation require real accounts; the automated suite uses fixtures/mocks for those operations.

The reference-blind retrieval study follows [the evaluation protocol](docs/EVALUATION_PROTOCOL.md); read the [results and limitations](docs/EVALUATION_RESULTS.md). Its local scripts save source hashes, fixed queries, coverage, and frozen rankings under ignored `build/evaluation/`. Downloaded evidence and account data are not included in Git. Model assessments of evidence quality are not independent human judge ratings.

## API and upstream references

The local FastAPI schema is at `/openapi.json`. `/api/*` calls require the per-launch `X-Roulette-Token` embedded in the app page. This is a local API, not a public team service.

OpenCaselist requests are read-only except login. Search uses the official `q` and `shard` parameters, caches matches for five minutes, and observes upstream limits (currently 4 searches and 10 downloads per minute). The provided [`opencaselist` Python client](https://pypi.org/project/opencaselist/) supplies its session; our adapter retains search fields missing from the client's models and streams bounded downloads. See [OpenCaselist API](https://api.opencaselist.com/) and [upstream source](https://github.com/ashtarcommunications/caselist).

Independent project; not affiliated with OpenCaselist, NSDA, Google, or OpenAI. Evidence remains attributable to its original authors and disclosing teams. This repository does not redistribute a scraped evidence corpus or change source permissions.

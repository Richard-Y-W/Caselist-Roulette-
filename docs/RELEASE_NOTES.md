Download the package for your computer below. **No GitHub account or sign-in is needed to download release assets from this public repository.**

- **Windows:** `CaselistRoulette-Windows.zip` — extract it, then double-click `CaselistRoulette.exe`.
- **Mac with Apple silicon:** `CaselistRoulette-macOS-arm64.zip` — extract it, open the extracted folder, and double-click `CaselistRoulette.app`. No Terminal command is needed.
- **Linux x86_64:** `CaselistRoulette-Linux-x86_64.tar.gz` — extract it and run `./CaselistRoulette`.

No Python installation is needed for these packaged downloads. The archives include launch instructions and the Google setup guide. Intel Mac users can use the source launcher with Python 3.13+.

The app opens in your browser and runs only on your computer. It supports OpenCaselist research, source passage collection, Word packet downloads, and native Google Docs creation with a companion ChatGPT handoff brief. The Google connection requires the one-time OAuth setup described in the included guide. No AI API key is required.

### Mac changes in v1.0.1

- Replaces the raw executable with a standard `.app` bundle and a native **Open research desk / Quit** window.
- Preserves bundle permissions and symbolic links in the downloadable ZIP.
- Fixes a packaged Word-export error by including python-docx's required source directories and templates.
- Retains startup and error logs under `~/Library/Application Support/CaselistRoulette/logs/launcher.log`.
- Tests the extracted package on Apple silicon macOS: strict signature verification, Launch Services startup, document import, packet saving, and ZIP export.

The Mac bundle is ad-hoc signed, **not Apple-notarized or Developer ID signed**. macOS may require approval on first launch. Follow your operating system's and organization's normal app approval process. Source code and setup instructions are available in the repository.

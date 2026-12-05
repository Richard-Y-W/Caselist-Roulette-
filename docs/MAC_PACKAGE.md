# Mac application package

The previous v1.0.0 download was a raw one-file executable. A user's Mac terminated it with `zsh: killed`; the exact cause was not established from the available screenshots. A successful build was insufficient validation.

This replacement uses PyInstaller's `--onedir --windowed` `.app` bundle layout, explicit ad-hoc signing, and Apple's `ditto` archiver to preserve internal symbolic links, permissions, and bundle metadata. It does not unpack an embedded application on each launch.

On the Mac runner, the candidate is extracted from its distribution ZIP, its bundle signature is verified, and Launch Services (`open`) starts the extracted `.app`. The test checks the actual packaged local server, document import, packet save, and ZIP export, then quits the isolated test process. No user account or private evidence is used, and no browser is opened by this test.

Finder-launched apps do not have a terminal. The launcher therefore writes startup output to the private app data directory under `logs/launcher.log` and avoids terminal-dependent logging configuration.

The extracted-app test exposed a separate export failure: python-docx loads `parts/../templates/default-footer.xml` relative to its module file. With only bytecode in the frozen module archive, the intermediate `docx/parts` directory did not exist. POSIX path traversal failed even though the templates were present. Collecting the full docx package includes its source directories and templates. The packaged import/save/export test covers this failure; source-only tests cannot reproduce that layout.

## What this does not establish

Ad-hoc signing is not an Apple Developer ID signature or notarization. The candidate can pass runtime and signature checks on the runner while still being blocked by Gatekeeper after a browser download. Apple notarization requires the maintainer's signing identity and Apple developer credentials, which have not been provided. Do not treat this candidate as notarized or recommend disabling macOS security globally.

## Distribution

The replacement is distributed starting with v1.0.1 as `CaselistRoulette-macOS-arm64.zip`. A release tag builds the package, tests its extracted application on the Mac runner, and publishes it only after the checks pass. Development branch builds remain verification artifacts.

References: [PyInstaller Mac bundles](https://pyinstaller.org/en/stable/usage.html#building-macos-app-bundles), [PyInstaller signing](https://pyinstaller.org/en/stable/feature-notes.html#macos-binary-code-signing), [Apple app security guidance](https://support.apple.com/en-us/102445).

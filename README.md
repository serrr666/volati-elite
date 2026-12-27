# Volati Elite — Volatility 3 GUI for Memory Forensics

**Volati Elite** (`volatielite`) is a portable Windows GUI for [Volatility 3](https://github.com/volatilityfoundation/volatility3). Open a RAM dump, run memory forensics plugins, and investigate processes, network connections and extracted files in one local workspace. Filter and export results, and keep notes linked to the rows you found.

This is the official `serrr666/volati-elite` repository for the source code, Windows releases and issue tracking. [Project website](https://serrr666.github.io/volati-elite/).

## Download

[Download for Windows x64](https://github.com/serrr666/volati-elite/releases/latest/download/VolatiElite.exe) · [Release notes](https://github.com/serrr666/volati-elite/releases/latest)

Download `VolatiElite.exe` from the release assets and run it.

The portable build targets Windows x64 and was tested on Windows 11. The bundled Qt 6.12 runtime lists Windows 10 version 1809 or later as its Windows 10 baseline. The executable needs a writable Windows temporary folder with room for roughly 550 MiB of unpacked runtime files, plus free space for case data. [Qt platform support](https://doc.qt.io/qt-6.12/windows.html)

## Quick start

1. Drop a memory image into the window, or choose it through the file dialog.
2. Wait for SHA-256 verification and review the detected OS. The engine can retrieve missing Windows kernel data by default. Enable **Offline mode** in **Settings → Analysis** before opening evidence if your workflow requires local-only analysis. You can also add matching local OS data there.
3. Start with processes, network connections or command lines. Select several plugins to queue them together.
4. Filter the results, bookmark useful rows and write down your findings in the investigation notebook.
5. Use **Export → Copy CSV** to copy the results, or download them as CSV or JSON. Notes can be saved as TXT.

The original image is read from its existing location. Case data, results, caches and notes are stored locally. The profile folder remains `%LOCALAPPDATA%\Vol3Studio` for compatibility with earlier versions.

## What is included

- A searchable plugin library with favorites, reusable batch profiles and a queue you can reorder.
- Structured result tables with adjustable columns, full-result search and filters by unique values.
- A process overview linking saved PID matches, child processes and timeline events.
- A timeline with date, PID and source filters, activity bars and links to the original rows.
- Case and workspace notes, tagged bookmarks, pinned findings and Markdown export.
- Pipelines for processing plugin output and searching strings in an image.
- A run history, extracted-file access and case export.
- English, Russian, Simplified Chinese, Spanish, German and French interfaces.
- Light and dark themes.

Windows is the desktop target. Analysis support for Windows, Linux and macOS images depends on the bundled Volatility plugins, image format and available kernel data. Compressed AVML images require an external compatible Snappy library.

## Video walkthrough

[<img src="https://serrr666.github.io/volati-elite/assets/walkthrough.jpg" width="480" alt="Watch Memory forensics with Volati Elite">](https://serrr666.github.io/volati-elite/#walkthrough)

[Watch the walkthrough (1:22)](https://serrr666.github.io/volati-elite/#walkthrough) · [Download MP4 (60 MB)](https://serrr666.github.io/volati-elite/assets/volati-elite-walkthrough.mp4)

Follow a process from its parent in `PsTree` to a matching connection in `NetScan`. See how to save findings, run plugins in batches and check the timeline.

## Example memory analysis

![Volati Elite walkthrough from opening a memory dump to reviewing plugin results and recording findings](docs/images/triage-demo.gif)

### Pipelines, timeline, and batch runs

![Volati Elite walkthrough of favorite plugins, a 14-plugin batch, pipelines, the timeline, case-wide search, and file recovery](docs/images/pipelines-timeline-demo.gif)

## Screenshots

### Home

![Volati Elite home screen](docs/images/home.png)

### Plugins

![Volati Elite plugin library](docs/images/plugins1.png)

## Feedback

Cross-check important findings with the underlying engine. An empty result does not establish that an artifact is absent.

Bug reports are welcome in [Issues](https://github.com/serrr666/volati-elite/issues), or in Telegram direct @serpf

## License and author

[Volatility Software License 1.0](LICENSE). Third-party notices and bundled font licenses are included in the repository. Volatility 3 is developed by the Volatility Foundation.

Created by [serrr666](https://github.com/serrr666).

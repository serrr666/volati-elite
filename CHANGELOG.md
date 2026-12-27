# Changelog

## 1.1.0

- Open a PID in the row inspector to review saved process records, child processes and related rows. Check timestamps and PID reuse warnings before drawing conclusions.
- Filter the timeline by PID, time window and source. Follow events back to the original results. A filtered rerun no longer hides the full analysis by default.
- Save plugin selections and parameters as reusable profiles. Reorder pending jobs, cancel work or retry from the queue.
- Pin and tag observations, add color labels, follow note links and export notes as Markdown. Preserve draft notes when closing the inspector with Escape.
- Try a sample case from Home. Keep source runs identifiable in exported reports.
- Reduce requests during analysis and cache filtered result positions for faster paging. Speed up text sorting, numeric searches and navigation near the end of large tables.
- Fix case search progress across pages and keep large groups of observations responsive.
- Recover identification jobs left waiting after failed image verification. Correct manual OS selection messages and detection log links.

## 1.0.0

- First stable Volati Elite release for Windows x64.
- Publish a portable executable and its SHA-256 checksum in GitHub Releases.

## 0.4.26

- Preserve distinct pipeline rows with different field names, report the exact number of rows examined when an output limit is reached, and retain short UTF-16 tails after a fragment boundary.
- Use compact identifiers for long column values so the same selection works in the results table and in CSV and JSON exports.
- Discard unfinished DumpFiles outputs when cached pages are unavailable or reading stops partway through extraction.
- Keep the selected run when reopening the active image, retry the same page of filter values, and keep a dismissed row inspector closed.
- Keep Enter in notebook search from editing the observation text.
- Show a single extraction action when opening a FileScan row from case search.
- Keep case search open with its current query and keyboard focus while the list of runs finishes loading.
- Verify that the portable executable contains the complete production interface before the build succeeds.

## 0.4.25

- Retry the latest notebook text after an uncertain save response, including when an undo restores the previous text.
- Preserve a manual operating-system selection when background image detection finishes at the same time.
- Validate result and timeline positions before passing them to SQLite.
- Make the Python package installable with the pinned Windows build dependencies.

## 0.4.24

- Retain the current case query while inspecting rows, restore keyboard focus after closing search and include process context in matches.
- Format the extracted-file hex preview in 16-byte rows with file-relative offsets.
- Distinguish missing extracted files from addresses with no data, and flag partially available results.
- Allow users to retry a failed case search without retyping the query.

## 0.4.23

- Search saved results across a case and open the original matching row.
- Select addresses for the same FileScan path, see DumpFiles outcomes per address and inspect extracted-file signatures and first bytes.

## 0.4.22

- Retrying a Banners or Info run that was used for automatic detection now restarts image identification. Concurrent requests share the existing in-progress guard.

## 0.4.21

- Continue analysis when an optional OS data folder disappears. Mark unavailable folders in settings and record them in the run log.

## 0.4.20

- Preserve the original digits of large integer fields in the table, inspector, bookmarks and timeline. Copy a row as JSON with its original types.
- Sort nearby 64-bit values accurately and distinguish close floating-point values in column filters.
- Allow the desktop window to save notebook text files and prevent two sessions from opening the same workspace.
- Keep pipelines over saved results available when the source image cannot be verified.

## 0.4.19

- Right-click a finished run to remove its results, log, extracted files and row bookmarks.

## 0.4.18

- Match CSV downloads, clipboard copies and JSON exports to the current result filters and sort order.
- Search exact large integers in saved column values and refresh extracted-file hashes after a file is rewritten.

## 0.4.17

- Keep notebook saves and run cancellation available while upgrading a large timeline. Publish a complete timeline after its index is ready.
- Keep the plugin catalog consistent with the active analysis settings while it refreshes. Retain the working catalog if a refresh fails.
- Keep the requested results page when opening a new run or navigating to a bookmarked row.

## 0.4.16

- Validate source identity as well as file size and timestamp before reusing a case or starting a new memory analysis.
- Verify previously attached evidence against its saved SHA-256 on the first new analysis after upgrade.
- Keep cancelled work cancelled and mark unfinished work as interrupted on close. Preserve the original source digest in derived results.
- Include VMware snapshot inventories in the file picker and clarify the default OS data retrieval setting.

## 0.4.15

- Include MFT update and access times in the timeline, including saved results.
- Retain extraction records when files are removed or unavailable.
- Show VMware snapshot files and a direct path to string search for supplementary sources.
- Warn before repeating a console analysis that failed on the same image and engine version.

## 0.4.14

- Make process memory extraction visible in Memmap and open the extracted files and hashes when the run finishes.
- Pass the correct PID argument shape when opening a plugin from a process row.
- Show loading and retry states when reading extracted files.
- Prevent duplicate queue submissions while a plugin launch is being saved.

## 0.4.13

- Hide the suggested plugins on Home and restore them from Appearance settings.

## 0.4.12

- Copy result rows as CSV from the Export menu, including all rows that match the current filters.
- Run all memory analysis plugins through Volatility 3.
- Recover the OS detection status on restart and match non-ASCII text in column-value search.
- Use Volati Elite branding in exported case reports.

## 0.4.11

- Search observations and find text in the investigation notebook.
- Show the completed result count in the sidebar and simplify queue notifications.

# Editing this repo from an agent session

Two traps, both hit on 2026-12-08 and both cost a run. Read this before you try to commit.

1. **The upload page rejects files here.** `github.com/<owner>/<repo>/upload/main/<dir>` accepts the file and then answers "Something went really wrong, and we can't process that file." It failed for a 41 KB .py and for a 2.5 KB .md alike, and the commit that follows lands on an error page. Do not spend a run on it; go to the web editor.

2. **The web editor only mounts at the mobile viewport.** At a desktop viewport the page shows "Loading editor" and never produces a `.cm-content` element. Set the viewport to the mobile preset first, then navigate to `/edit/main/<path>` or `/new/main/<dir>`.

Two more things that save time once you are in there:

- On the new-file page, the filename goes in the **File name box only**, with the URL pointing at the **directory**. Doing both creates a directory named after the file: that is how `darkroom-src/CAMERAPROFILE-SCOPE.md/CAMERAPROFILE-SCOPE.md` came to exist.
- The editor is a CodeMirror surface with no exposed API. Fill it by focusing `.cm-content`, `document.execCommand('selectAll')`, then `document.execCommand('insertText', false, text)`. For a surgical change in a long file, scroll until the anchor line is in the DOM, select that line's contents with a Range, and insert the replacement.

And when the editor page returns only the page shell (around 155 characters of navigation, no editor), stop. Retrying paths and configs burns the run; come back when it mounts.

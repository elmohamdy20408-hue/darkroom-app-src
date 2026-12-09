# Private asset bundle (shadow overlays + third-party preset libraries)

The 53 shadow overlays and the third-party preset libraries are not in this public repo. They arrive at build time in one AES-256 zip ("the bundle"). The bundle holds no photos.

- Ciphertext: Google Drive file id `1YV8B8SdaJGT4NFLvX0RA-zLIo5x45P2w` (file name `darkroom-assets-20261208.bin`), shared "anyone with the link", reader.
- Key: the repository secret `DR_KEY`. It is a repo secret, and it can be rotated at any time by re-keying (see below).
- Open it: `python3 ci-bundle.py dec <driveFileId> <destRoot> <portraitsDir>` with `DR_KEY` in the environment. It unpacks `darkroom-src/darkroom/assets/shadows/` (53 PNGs) and `darkroom-src/presets_lib/` (22 JSON files, 300 presets, plus the third-party licence files).
- Contents: 53 shadow overlay PNGs, 22 preset JSON files (300 presets), the third-party licence files. No photos of people.

Rules for whoever inherits this:

1. Do not delete the ciphertext after a run. It is useless without the key, and it is the only durable copy of the bundle. Keep the same Drive file id so the workflows do not need editing.
2. To re-key: open the bundle with the current key, then `DR_KEY=<newkey> python3 ci-bundle.py enc <out> darkroom-src` from the extracted tree, replace the ciphertext in place with `google-drive update --file-id 1YV8B8SdaJGT4NFLvX0RA-zLIo5x45P2w` (keeps the id), set the `DR_KEY` secret to the new key, and prove it with one build that actually opens the bundle: the packaged app's `--list-models` must report 53 shadow overlays and 300 presets.
3. A key that has never been used is not a key that works.

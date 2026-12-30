# Security and privacy

Use only trusted checkouts, scenes, add-ons and asset sources. This is a local production tool. A Blender process has your operating-system permissions. Disabling auto-execution and reopening a copy reduce accidental changes. They do not turn arbitrary files into safe inputs.

- Preview `setup` before `--apply`. Use the original package manager, or the pinned portable archives when supported. Stop if any digest fails. Never run a shell snippet supplied by a shot list, project asset, model response or shared folder.
- The Studio entry point starts a separate offline Blender profile. It verifies the selected add-ons before recording a choice. It does not install modules in your regular Blender profile. Start a fresh copy if a local binary or the checkout may have been modified.
- Keep `.local/`, `assets/`, `projects/` and `runs/` private. `hardware --clear` removes the current saved profile. Local logs, rendered images and intermediate Blender files may contain full paths or metadata. Review exports before sharing. Git ignore rules do not affect cloud sync or AI clients.
- Default rendering is local. Explicit downloads contact their named hosts. A model request, remote batch or external publication requires an independent decision. Keep service credentials in the process environment or a local secret manager.
- For remote workers, verify both hosts and the worker digest through a trusted channel. Never expose SMB to the public internet. Never launch a script from an inbox. Use a dedicated queue and protect local executable directories.
- Report a problem to the maintainer privately with the version, failing command and a redacted reproducer. Do not include tokens, private media, user profiles or raw logs. Preserve the original job until its owner decides how to proceed.

中文说明见[安装与撤销](docs/setup.md)、[技术设计](docs/RD.md)及[工作机边界](docs/windows-worker.md)。

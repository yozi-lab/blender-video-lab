# Blender Video Lab · assistant guide

Use the user's language. Work from this folder. Default to one local machine and a CPU render. No accounts, LAN, plug-ins, paid services or other computers are prerequisites for the demo.

## First request to install or try the lab

1. Check the operating system and select Python 3.9 or later. The read-only entry is `sh Start.command --plan` on macOS/Linux or `.\Start.cmd --plan` on Windows. If Python itself is missing, show the proposed system command first. Let the user handle any operating system password or license prompt in their terminal. Never collect credentials. In the commands below substitute `py -3` on Windows or the verified interpreter.
2. Run `python3 -m bvl setup --addon shot-desk`. Read `missing`, `commands`, `downloads`, `issues` and `manual`. For a Windows x64 user without admin rights prefer `--portable`. Linux x64 can use the portable Blender with FFmpeg already on PATH. See [setup](docs/setup.md). Never install a different build over an existing one just to meet the example version. No remote shell installers.
3. Show the user the exact missing tools, sources, requested add-ons and that the hardware summary stays in `.local/hardware.json`. Get consent for installations and recording if not already given. Run the same setup command with `--apply` only for that scope. Keep the complete add-on selection on this command. Omit `--addon` to leave the Studio setting alone. Supported names are `shot-desk`, `node-wrangler` and `rigify`. No arbitrary ZIPs or code from a scene. Preserving an existing user choice takes priority over the example.
4. Run `python3 -m bvl doctor` and, if selected, `python3 -m bvl studio --check`. If the user wants a fresh local inventory, run `python3 -m bvl hardware --save`. Use `hardware` without flags for a nonpersistent check and `hardware --clear` to forget the saved summary. Never paste the raw inventory, logs, machine identifiers, addresses or absolute user paths into public issues. An AI client may send command output to its provider. Respect the user's privacy preferences.
5. To test a first film, run `python3 -m bvl demo`. Read the returned `run` and run `python3 -m bvl verify RUN`. Check 24 frames, 512×288, 12 fps, 2 seconds and a matching SHA-256. Open the two shot previews if your client can view images. Return the local movie and storyboard paths, the device actually tested and any remaining issue. A listed GPU is only a candidate. For a requested GPU, use a separate `demo --device DEVICE`. Never mix existing CPU/GPU frames.
6. If setup stops, explain the failed step, preserve the current run and fix only that dependency. Use `list` and `status RUN` before resuming. Do not claim an installation, remote transfer, review or approval on a plan alone.

## Project skills

Run `python3 -m bvl skills` to verify the bundled files and license receipts. Use these project-local instructions on relevant tasks. Clients without automatic discovery can read the linked file directly. Keep the extracted folder intact, including `.agents/`.

- [nano-code2video](.agents/skills/nano-code2video/SKILL.md) for shot timing, previsualization, camera paths, roll and frame comparisons. Trajectory calculations do not constitute visual or clearance approval.
- [blender-pbr-materials](.agents/skills/blender-pbr-materials/SKILL.md) for PBR maps, surface finishes, wear, decals and neutral versus grazing comparisons. Work on a study or new copy. Do not change the original artist's graph without permission.

## Making a film

- Read [the production guide](docs/README.md) and the specific module for the request. Start with the intended shot, references and changes. When the user asks to choose concept art, wait for a choice before modeling. Label concept images and Blender renders separately.
- Use `init`, `plan` and `build`. Inspect the actual re-opened scenes, then use [look](docs/look.md) for model, material and lighting. Check the same views and add risk frames. Repair in a new version. Preserve prior decisions, scores and original files. Do not bypass `require_look` or `require_approval`.
- With specific references, use [independent review](docs/critique.md). Only separate reviewers with fresh context may evaluate blind packets. If none are available, report the gap. Use [clearance](docs/clearance.md) for moving contacts. Check standalone files with `look-study --check` before final output. Ask the creator for visual and motion decisions on approval-managed projects.
- Only open trusted files. Keep Blender auto-execution disabled. Never edit immutable runs, launch scripts from a share, scan the network or infer a second machine. Ask before sending assets, using paid providers, publishing, or submitting a remote batch. No changes to firewalls, services, startup settings or normal Blender preferences.

## Changes to this checkout

Use standard-library Python for the controller. `bpy` belongs to Blender itself. Keep `.local/`, `projects/`, `assets/`, `runs/` and secrets private. Use `python3 scripts/check.py` for offline tests and `python3 scripts/check.py --blender` for local integration. Review changed paths before committing. Keep the two entry guides in sync.

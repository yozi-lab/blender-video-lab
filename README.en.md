<p align="center"><img src="docs/media/mark.svg" width="62" alt=""></p>
<h1 align="center">Blender Video Lab</h1>
<p align="center"><strong>Write a shot list. Render a film. Keep every frame editable.</strong></p>
<p align="center">
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Blender-Video-Lab.zip"><b>Download the starter kit</b></a>　·　
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">Showreel · 1080p60</a>　·　
  <a href="docs/README.md">Field guide (中文)</a>　·　
  <a href="docs/RD.md">Design notes (中文)</a>　·　
  <a href="LICENSE">GPL-3.0-or-later</a>　·　
  <a href="README.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Poster.jpg">
      <img src="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Preview.webp" width="100%" alt="An FPV flight down the canal, under a timber bridge and past the bell tower of Shiganshina. Download the full film.">
    </picture>
  </a>
</p>
<p align="center"><strong>Shiganshina · Dawn Flight</strong>　 ·　 <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">Download the full film</a><br><sub>48.5 s　 ·　 1080p60　 ·　 Silent</sub></p>

One house rises on the canal bank. A town takes shape around it, then the water, tiled roofs and morning light take on color. The flight begins 12.5 seconds in. The camera dives toward the canal, slips under a bridge, sweeps past the bell and climbs above the city walls.

<sub>An unofficial fan film made with Blender Video Lab. A custom Metal renderer animates the build from Blender meshes. Cycles renders the flight. The starter kit includes a reproducible orrery example. The city project and intro scripts are not included.</sub>

Turn JSON shot lists into self-contained Blender scenes, inspect each composition, render a PNG sequence and assemble a verified H.264 film. Revisit a single shot or resume a broken render without discarding good frames.

**One computer is enough.** You can make the first film with a CPU, without a model account, separate GPU, second workstation or external assets. Once the tools are present, the sample runs offline. An AI assistant is optional.

## Start with the orrery

[Two-second sample](https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Orrery.mp4) · [Shot list](examples/showcase/project.json) · [Cover frame](examples/cover/project.json)

Extract the **entire** starter kit to a writable local disk. On Windows, prefer a short path such as `C:\BVL`. Open **`Start.html`** for an interactive film guide, switch languages in the header and choose your operating system. The source checkout shows a still in place of the embedded movie.

| System | Launch the wizard | Check only |
| --- | --- | --- |
| Windows | Double-click `Start.cmd` | `.\Start.cmd --plan` in PowerShell |
| macOS | Run `sh Start.command` in Terminal | `sh Start.command --plan` |
| Linux | Run `sh Start.command` | `sh Start.command --plan` |

The launchers also look for the Python interpreter bundled with Blender 5.x in standard locations. The wizard checks for Python 3.9+, Blender 5.2+ and FFmpeg with ffprobe and libx264. No pip installation is required. Review the proposed changes before confirming. You can enable the Shot Desk panel in an isolated Blender session and record a local hardware profile. The demo prints paths to `film.mp4` and `storyboard.html`.

### With an AI assistant

Open this folder in an AI client with terminal access. Send this prompt.

> Read AGENTS.md. Set up Blender Video Lab on this computer only. Show missing tools, download sources and install commands first. After confirmation, install the prerequisites and Shot Desk and save the hardware summary locally. Check the add-on, render the demo and verify the film. Return the movie and storyboard paths. No remote worker, paid models or asset uploads.

### With a terminal

Substitute `py -3` or your verified Python interpreter for `python3` on Windows. If everything is already installed, `python3 -m bvl demo` is enough.

```sh
python3 -m bvl setup --addon shot-desk
python3 -m bvl setup --addon shot-desk --apply
python3 -m bvl doctor
python3 -m bvl studio --check
python3 -m bvl demo
```

The first command shows the plan. Only `--apply` installs missing tools, verifies selected add-ons and saves the hardware profile. On macOS the supported installer is Homebrew. Windows uses WinGet. Linux can use Snap for Blender and apt or pacman for FFmpeg. If those are unavailable, use the upstream [Blender](https://www.blender.org/download/), [FFmpeg](https://ffmpeg.org/download.html) or [Python](https://www.python.org/downloads/) packages.

- For local installation, add `--portable` to **both** setup commands. This avoids system package managers. Windows x64 has pinned Blender and FFmpeg archives. Linux x64 and Windows ARM64 have Blender archives and need FFmpeg already installed. Downloads are checked against [pinned SHA-256 values](bvl/portable.py) before extraction into `.local/tools/`.
- For custom locations set `BLENDER_BIN` to the absolute executable path and `BVL_FFMPEG_DIR` to the directory containing both media tools. Close and reopen your terminal if newly installed programs are missing. Existing incompatible tools are left alone. On supported platforms, a portable Blender can coexist with an older system version. The wizard prefers a portable plan when it can cover all missing tools on Windows or Linux.
- `setup --addon shot-desk --addon node-wrangler --addon rigify --apply` installs the local panel and enables the two bundled Blender add-ons in a separate profile. Supply the complete selection when changing it. Omit add-on options to keep the existing selection. `studio --reset` disables it. Normal Blender preferences are unaffected.
- `hardware` queries this computer. `hardware --save` refreshes `.local/hardware.json`. `hardware --clear` removes the saved snapshot. GPU enumeration is a hint. Run a separate `demo --device METAL`, `OPTIX`, `CUDA`, `HIP` or `ONEAPI` with your available backend to test it. Defaults to CPU. Resume uses the previous local device.
- The profile includes OS, architecture, CPU, logical threads, memory, free disk space and available GPU names and backends. It excludes network addresses, device IDs, usernames and credentials. No telemetry. Check your AI client's policy for terminal output and file access.

## Inspect the result

Replace `RUN` with the ID printed by `demo`. The commands below verify the delivered movie, open an editable shot copy and build an offline review page. In Blender press **N → BVL → Shot Desk** for camera, timing and frame controls.

```sh
python3 -m bvl verify RUN
python3 -m bvl studio --run RUN --shot orbit
python3 -m bvl review RUN --name first-review
```

## Two project skills

| Brass · neutral | Worn paint · grazing | Glass · neutral |
| :---: | :---: | :---: |
| ![Brass](docs/media/materials/brass-neutral.jpg) | ![Worn paint](docs/media/materials/paint-grazing.jpg) | ![Glass](docs/media/materials/glass-neutral.jpg) |

- [Blender PBR Materials](.agents/skills/blender-pbr-materials/SKILL.md) builds an editable Blender material from one of 18 presets or a registered texture set. Open `docs/materials.html` locally to compare 36 real renders. Drag the divider to inspect the surface and copy the matching command.
- [Nano Code2Video](.agents/skills/nano-code2video/SKILL.md) guides shot planning and camera comparisons. Inspect the sample banking peaks without any assets. A rendered flight needs your own approved scene and review records.

```sh
python3 -m bvl skills
python3 -m bvl material brass-test --preset brass --roughness 0.26
python3 -m bvl flight example --trace examples/flight/north.json
```

The first command checks the bundled resources and licenses. The second renders two light setups in `runs/materials/brass-test/`. The third is a dry trajectory calculation. Keep `.agents/skills/` with the repository. If your AI client cannot discover skills automatically, point it to [AGENTS.md](AGENTS.md).

## One camera, three checks

| Geometry | Surfaces | Lighting |
| :---: | :---: | :---: |
| [![Check the silhouette](docs/media/model.png)](docs/media/model.png) | [![Inspect the metal and enamel](docs/media/surface.png)](docs/media/surface.png) | [![Read the dial under the key light](docs/media/light.png)](docs/media/light.png) |
| Does the base fit? | Do brass and enamel read differently? | Are the dial markings still clear? |

Each image uses the same frame from [the same scene](examples/plate/project.json). Open a still to inspect the original render.

## Make your own

```sh
python3 -m bvl init my-film
python3 -m bvl plan projects/my-film/project.json
python3 -m bvl build projects/my-film/project.json
python3 -m bvl render RUN --proof --keyframes
```

Edit the second shot's `camera` to `detail` before building or try [cinema](docs/camera.md) for a focus pull. New projects require a visual review of geometry, surfaces and lighting. Run `look RUN --render` for each stage and inspect the actual images before submitting the scorecard. See the [review procedure](docs/look.md) and [motion preview](docs/preview.md). For creator sign-off use `init my-film --require-approval` when starting the project. Once required reviews pass, `resume RUN` completes it and `verify RUN` checks the film.

| Starter | Explore | Required media |
| --- | --- | --- |
| [Orrery · quick](examples/debut/project.json) | Two shots in 24 frames | None |
| [Orrery · screening](examples/showcase/project.json) | 720p at 24 fps with depth of field | None |
| [Clockwork](examples/clockwork/project.json) | Hard cuts and switchable subtitles | None |
| [Assembly](docs/assembly.md) | Contact checks and replaceable modules | None |
| [Product and outdoor scenes](examples/studio/README.md) | GLB, PBR and HDR lighting | Register assets separately |
| [Live controls](docs/live.md) | Camera and lighting changes over MCP | A trusted packed Blender file |

## Development

Run `python3 scripts/check.py` for unit tests or `python3 scripts/check.py --blender` to include real Blender processes, frame repair, profile checks and a simulated shared folder. The [optional Mac → Windows worker](docs/windows-worker.md) requires separate setup. Local user projects, assets, runs and machine configuration are ignored by Git. The CLI and most production reference pages use Chinese. The wizard and offline starter guide include English.

**Community edition · 0.1.0**　[GPL-3.0-or-later](LICENSE) ·　[Distribution notes](NOTICE.md) · [Security](SECURITY.md)

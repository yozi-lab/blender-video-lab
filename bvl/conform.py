"""Publish an approved EDL in a new directory without touching source renders."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import wave

from . import dubbing, edit, render
from .project import check_render
from .storage import child, copy_checked, digest, identifier, plain, read_json


def _check_wav(path, samples):
    """An EDL mix must already be exact; never let compose pad or trim this input."""
    try:
        with wave.open(str(path), 'rb') as track:
            if (track.getnchannels(), track.getframerate(), track.getsampwidth(),
                    track.getnframes()) != (2, dubbing.RATE, 2, samples):
                raise ValueError('剪辑混音须为 48 kHz 双声道 PCM16，且样本数与时间线完全一致')
            track.setpos(samples - 1)
            if len(track.readframes(1)) != 4:
                raise ValueError('剪辑混音末尾不完整')
    except (EOFError, wave.Error) as exc:
        raise ValueError('剪辑混音不是有效的 WAV') from exc


def _prepare(work, run, project, clips, mix, *, replacements=()):
    settings = project['render']
    check_render(settings)
    if not isinstance(clips, list) or not 1 <= len(clips) <= 500:
        raise ValueError('需要 1 至 500 个已核验片段')
    spans = dubbing.spans(project, clips)
    sources = {s['id']: s for s in project['shots']}
    selected = []
    for i, clip in enumerate(clips, 1):
        if clip.keys() - {'shot', 'in', 'out', 'first', 'last', 'subtitle', 'reason'}:
            raise ValueError('剪辑段含未知字段或变速设置')
        key = identifier(clip['shot'])
        subtitle = clip.get('subtitle', sources[key].get('subtitle', ''))
        if not isinstance(subtitle, str) or '\0' in subtitle:
            raise ValueError('字幕须为纯文本')
        # Repeated uses of the same shot may have different in/out points.
        selected.append(dict(id=f'clip-{i}', subtitle=subtitle, frames=clip['out']-clip['in']+1))
    p = dict(render=dict(settings), shots=selected)
    if mix is not None:
        src = plain(Path(mix))
        if not src.is_file() or src.suffix.lower() != '.wav':
            raise ValueError('缺少已确认的 WAV 混音')
        p['audio'] = 'mix.wav'
        target = work/p['audio']
        copy_checked(src, target, digest(src))
        _check_wav(target, sum(count for _, count in spans))
    overrides = {}
    if replacements:
        from . import replacement
        overrides = replacement.extract(work, run, replacements, settings)
    for shot, clip in zip(selected, clips):
        folder = work/'shots'/shot['id']/'frames'
        folder.mkdir(parents=True)
        src = child(run, 'shots', clip['shot'], 'frames')
        for i, frame in enumerate(range(clip['in'], clip['out']+1), 1):
            png = overrides.get((clip['shot'],frame)) or child(src, f'frame_{frame:04d}.png')
            target = folder/f'frame_{i:04d}.png'
            # A full private copy leaves original frame link counts intact on interruption.
            if not png.is_file():
                raise ValueError(f"缺少正式帧 {clip['shot']} F{frame}")
            shutil.copyfile(png, target)
            if not render.valid_png(target, settings['width'], settings['height']):
                raise ValueError(f"正式帧损坏或尺寸不符 {clip['shot']} F{frame}")
    return p


def _transfer(work, stage):
    movie = child(work, 'film.mp4')
    receipt = child(work, 'quality.json')
    if not movie.is_file() or not movie.stat().st_size or read_json(receipt).get('sha256') != digest(movie):
        raise ValueError('剪辑成片没有匹配的质量记录')
    receipt.rename(stage/receipt.name)
    movie.rename(stage/movie.name)


def publish(run: Path, project: dict, clips: list, mix, output: Path, publish_guard, *,
            replacements=()) -> Path:
    """The caller owns the approval lock and validates the source version and edit receipt."""
    run, output = plain(Path(run)), Path(output)
    if output.resolve().is_relative_to(run.resolve()) or publish_guard is None:
        raise ValueError('须指定原运行目录外的新交付目录及发布检查')
    if child(output.parent, output.name).exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix='.conform-') as temp:
        work, stage = Path(temp)/'work', Path(temp)/'delivery'
        work.mkdir()
        stage.mkdir()
        selection = _prepare(work, run, project, clips, mix, replacements=replacements)
        edit.compose(work, selection)
        _transfer(work, stage)
        # The expensive encode and full verification are outside the guard.
        # Only a complete movie and receipt become visible at this rename.
        with publish_guard:
            if child(output.parent, output.name).exists():
                raise FileExistsError(output)
            stage.rename(output)
    return output/'film.mp4'

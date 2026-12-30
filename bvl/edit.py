"""Frame-accurate hard cuts, optional audio and soft subtitles, verified MP4."""
from fractions import Fraction
from contextlib import nullcontext
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .storage import child, digest, write_json


def _frames(project):
    return sum(shot['frames'] for shot in project['shots'])


def _clock(frame, fps):
    # Round absolute boundaries, never add rounded shot durations.
    ms = (frame * 1000 + fps // 2) // fps
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'


def _captions(project):
    fps = project['render']['fps']
    start = 0
    cues = []
    for shot in project['shots']:
        end = start + shot['frames']
        text = shot.get('subtitle', '').strip()
        if text:
            text = ' '.join(text.splitlines())
            timing = f'{_clock(start, fps)} --> {_clock(end, fps)}'
            cues.append(f'{len(cues)+1}\n{timing}\n{text}\n\n')
        start = end
    return ''.join(cues)


def _encode(command, run, project, temp):
    # Stream by shot order, with a constant number of open files. No staging links
    # to source frames can survive a crash and invalidate the render's integrity checks.
    with tempfile.TemporaryFile(dir=temp) as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log) as encoder:
            try:
                with encoder.stdin:
                    for shot in project['shots']:
                        folder = child(run, 'shots', shot['id'], 'frames')
                        for index in range(1, shot['frames'] + 1):
                            frame = child(folder, f'frame_{index:04d}.png')
                            with frame.open('rb') as image:
                                shutil.copyfileobj(image, encoder.stdin, 1024 * 1024)
            except BrokenPipeError:
                pass  # Read the decoder error below.
        if encoder.returncode:
            log.seek(0)
            raise ValueError('编码失败 ' + log.read(600).decode('utf-8', errors='replace'))


def compose(run: Path, project: dict, *, publish_guard=None) -> Path:
    """Publish one new film from validated private shots on a single local volume."""
    film = run / 'film.mp4'
    run = run.resolve(strict=True)
    if film.exists() or film.is_symlink():
        raise FileExistsError(film)
    fps = project['render']['fps']
    with tempfile.TemporaryDirectory(dir=run, prefix='edit-') as temp:
        folder = Path(temp)
        inputs = ['-f', 'image2pipe', '-framerate', str(fps), '-c:v', 'png', '-i', 'pipe:0']
        options = ['-map', '0:v:0', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p']
        audio = project.get('audio')
        if audio:
            track = child(run, *audio.split('/'))
            inputs += ['-protocol_whitelist', 'file', '-format_whitelist',
                       'wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,flac,ogg,aac', '-i', str(track)]
            samples = (_frames(project) * 48000 + fps // 2) // fps
            options += ['-map', '1:a:0', '-af', f'aresample=48000,apad,atrim=end_sample={samples}',
                        '-c:a', 'aac', '-b:a', '192k']
        captions = _captions(project)
        if captions:
            srt = folder / 'captions.srt'
            srt.write_text(captions, encoding='utf-8')
            inputs += ['-f', 'srt', '-i', str(srt)]
            options += ['-map', '2:s:0' if audio else '1:s:0', '-c:s', 'mov_text']
        candidate = folder / 'film.mp4'
        _encode(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n', *inputs, *options,
                 '-movflags', '+faststart', str(candidate)], run, project, folder)
        quality = verify(candidate, project)
        quality['sha256'] = digest(candidate)
        # A crash after linking the movie must still leave a verifiable receipt.
        with publish_guard or nullcontext():
            write_json(run/'quality.json', quality)
            os.link(candidate, film)  # Atomic, fails even if a competing edit just published.
    return film


def verify(movie: Path, project: dict) -> dict:
    """Decode the full movie and compare the streams with the shot contract."""
    if movie.is_symlink() or not movie.is_file():
        raise ValueError('须提供本地成片')
    path = str(movie.resolve())
    probe = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-of', 'json', path]))
    streams = probe['streams']
    expected = ['video']
    if project.get('audio'):
        expected.append('audio')
    captions = _captions(project)
    if captions:
        expected.append('subtitle')
    if [s['codec_type'] for s in streams] != expected:
        raise ValueError('成片音视频或字幕轨与项目不符')

    video = streams[0]
    spec = project['render']
    frames = _frames(project)
    seconds = frames / spec['fps']
    duration = float(video['duration'])
    if (video['codec_name'] != 'h264' or video['pix_fmt'] != 'yuv420p'
            or video['width'] != spec['width'] or video['height'] != spec['height']
            or Fraction(video['avg_frame_rate']) != spec['fps']
            or int(video['nb_read_frames']) != frames or abs(duration - seconds) > .001):
        raise ValueError('视频编码、尺寸、帧率、帧数或时长与项目不符')
    if 'audio' in expected:
        track = streams[1]
        if track['codec_name'] != 'aac' or abs(float(track['duration']) - seconds) > .003:
            raise ValueError('音轨编码或时长与项目不符')
    if captions:
        decoded = subprocess.check_output(
            ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', path,
             '-map', '0:s:0', '-f', 'srt', '-'], encoding='utf-8')
        if streams[-1]['codec_name'] != 'mov_text' or decoded.strip() != captions.strip():
            raise ValueError('字幕轨时间或内容与项目不符，请使用纯文本')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', path,
                    '-map', '0:v:0', '-map', '0:a?', '-f', 'null', '-'], check=True)
    return {'width': video['width'], 'height': video['height'], 'fps': spec['fps'],
            'frames': frames, 'duration': duration, 'video_codec': video['codec_name'],
            'audio': 'audio' in expected, 'subtitles': 'subtitle' in expected}

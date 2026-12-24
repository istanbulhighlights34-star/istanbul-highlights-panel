"""Generate crisp 9:16 vertical Reels MP4 videos from curated site frames via ffmpeg."""
from pathlib import Path
import shutil
import subprocess
import tempfile
from brand import render_reel_frames


def ffmpeg_available():
    return shutil.which('ffmpeg') is not None


def _probe_audio_duration(audio_path):
    ffprobe = shutil.which('ffprobe')
    if not ffprobe or not audio_path:
        return None
    try:
        res = subprocess.run(
            [
                ffprobe, '-v', 'error',
                '-show_entries', 'format=duration',
                '-of', 'default=noprint_wrappers=1:nokey=1',
                str(audio_path),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        duration = float(res.stdout.decode().strip())
        return duration if duration > 0 else None
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def effective_audio_start_ms(audio_path, requested_ms=0, clip_duration_ms=10000):
    start_ms = max(0, int(requested_ms or 0))
    duration_sec = _probe_audio_duration(audio_path)
    if duration_sec is None:
        return start_ms
    total_ms = int(duration_sec * 1000)
    if total_ms < clip_duration_ms + 200:
        return 0
    return min(start_ms, max(0, total_ms - clip_duration_ms))


def render_reel(image_paths, output_mp4, output_thumb, item, slides_data, audio_path=None, audio_start_ms=0):
    if not ffmpeg_available():
        return False

    out_mp4 = Path(output_mp4)
    out_thumb = Path(output_thumb)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    out_thumb.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='highlights-reel-') as tmp:
        frames, generated_thumb = render_reel_frames(image_paths, tmp, item, slides_data)
        out_thumb.write_bytes(generated_thumb.read_bytes())

        filter_complex = (
            "[0:v]scale=1620:2880,zoompan=z='min(1.0+0.0007*on,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=84:s=1080x1920:fps=30,format=yuv420p[v0];"
            "[1:v]scale=1620:2880,zoompan=z='min(1.0+0.0007*on,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=84:s=1080x1920:fps=30,format=yuv420p[v1];"
            "[2:v]scale=1620:2880,zoompan=z='min(1.0+0.0007*on,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=84:s=1080x1920:fps=30,format=yuv420p[v2];"
            "[3:v]scale=1080:1920,zoompan=z='1.0':x='0':y='0':d=84:s=1080x1920:fps=30,format=yuv420p[v3];"
            "[v0][v1]xfade=transition=fade:duration=0.4:offset=2.4[xf1];"
            "[xf1][v2]xfade=transition=fade:duration=0.4:offset=4.8[xf2];"
            "[xf2][v3]xfade=transition=fade:duration=0.4:offset=7.2[vout]"
        )

        audio_file = Path(audio_path) if audio_path else None
        has_audio = bool(audio_file and audio_file.is_file() and audio_file.stat().st_size > 10_000)

        if has_audio:
            duration_sec = _probe_audio_duration(audio_file)
            start_sec = max(0.0, float(audio_start_ms or 0) / 1000.0)
            if duration_sec is not None and duration_sec < 10.2:
                audio_inputs = ['-stream_loop', '-1', '-i', str(audio_file)]
            else:
                if duration_sec is not None and start_sec + 10.0 > duration_sec:
                    start_sec = max(0.0, duration_sec - 10.0)
                audio_inputs = ['-ss', f'{start_sec:.3f}', '-t', '10.0', '-i', str(audio_file)]
            filter_complex += (
                ";[4:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                "afade=t=in:st=0:d=0.6,afade=t=out:st=8.8:d=1.2[aout]"
            )
            audio_map = ['-map', '[aout]', '-c:a', 'aac', '-b:a', '192k']
        else:
            audio_inputs = ['-f', 'lavfi', '-t', '10.0', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100']
            audio_map = ['-map', '4:a', '-c:a', 'aac', '-b:a', '128k']

        cmd = [
            'ffmpeg', '-y',
            '-i', str(frames[0]),
            '-i', str(frames[1]),
            '-i', str(frames[2]),
            '-i', str(frames[3]),
            *audio_inputs,
            '-filter_complex', filter_complex,
            '-map', '[vout]', *audio_map,
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '17',
            '-pix_fmt', 'yuv420p',
            '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
            '-r', '30',
            '-shortest',
            '-movflags', '+faststart',
            str(out_mp4),
        ]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        except (subprocess.SubprocessError, OSError):
            return False

    return out_mp4.is_file() and out_mp4.stat().st_size > 50_000

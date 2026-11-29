"""Generate crisp 9:16 vertical Reels MP4 videos from curated site frames via ffmpeg."""
from pathlib import Path
import shutil
import subprocess
import tempfile
from brand import render_reel_frames


def ffmpeg_available():
    return shutil.which('ffmpeg') is not None


def render_reel(image_paths, output_mp4, output_thumb, item, slides_data):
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

        cmd = [
            'ffmpeg', '-y',
            '-i', str(frames[0]),
            '-i', str(frames[1]),
            '-i', str(frames[2]),
            '-i', str(frames[3]),
            '-f', 'lavfi', '-t', '10.0', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100',
            '-filter_complex', filter_complex,
            '-map', '[vout]', '-map', '4:a',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '22',
            '-pix_fmt', 'yuv420p', '-r', '30',
            '-c:a', 'aac', '-b:a', '128k', '-shortest',
            '-movflags', '+faststart',
            str(out_mp4),
        ]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        except (subprocess.SubprocessError, OSError):
            return False

    return out_mp4.is_file() and out_mp4.stat().st_size > 50_000

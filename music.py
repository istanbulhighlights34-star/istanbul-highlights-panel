"""Select varied, non-explicit background music from Instagram's native library."""
import hashlib
from pathlib import Path
import requests

MUSIC_QUERIES = (
    'istanbul lofi',
    'turkish acoustic instrumental',
    'chill travel aesthetic',
    'mediterranean sunset chill',
    'oud ambient modern',
    'cinematic travel piano',
    'bosphorus jazz chill',
    'indie travel acoustic',
    'sunset deep house chill',
    'oriental chillout',
    'coffee shop lofi beats',
    'instrumental travel vlog',
)


def _val(track, key, default=None):
    if isinstance(track, dict):
        return track.get(key, default)
    return getattr(track, key, default)


def track_id(track):
    for key in ('id', 'audio_cluster_id', 'audio_asset_id'):
        raw = _val(track, key)
        if raw is not None and str(raw).strip():
            return str(raw).strip()
    return ''


def track_cluster_id(track):
    raw = _val(track, 'audio_cluster_id')
    if raw is not None and str(raw).strip():
        return str(raw).strip()
    return ''


def track_audio_url(track):
    for key in ('uri', 'progressive_download_url', 'fast_start_progressive_download_url'):
        raw = _val(track, key)
        if raw is not None:
            url = str(raw).strip()
            if url.startswith(('http://', 'https://')):
                return url
    return ''


def track_highlight_start_ms(track, clip_duration_ms=10000):
    highlights = _val(track, 'highlight_start_times_in_ms')
    start_ms = 0
    if isinstance(highlights, (list, tuple)) and highlights:
        try:
            start_ms = max(0, int(highlights[0]))
        except (TypeError, ValueError):
            start_ms = 0

    duration_raw = _val(track, 'duration_in_ms')
    try:
        duration_ms = int(duration_raw) if duration_raw is not None else 0
    except (TypeError, ValueError):
        duration_ms = 0

    if duration_ms > 0:
        if duration_ms <= clip_duration_ms:
            return 0
        start_ms = min(start_ms, max(0, duration_ms - clip_duration_ms))
    return start_ms


def track_label(track):
    title = (_val(track, 'title') or '').strip()
    artist = (_val(track, 'display_artist') or _val(track, 'subtitle') or _val(track, 'artist') or '').strip()
    if title and artist:
        return f'{title} — {artist}'
    return title or artist


def _is_usable(track, require_audio_url=False):
    if track is None:
        return False
    if bool(_val(track, 'is_explicit', False)):
        return False
    if not track_id(track):
        return False
    if not track_cluster_id(track):
        return False
    if not (_val(track, 'title') or '').strip():
        return False
    if require_audio_url and not track_audio_url(track):
        return False
    return True


def _order_candidates(candidates, recent_ids, recent_labels, require_audio_url=False):
    usable = [t for t in candidates if _is_usable(t, require_audio_url=require_audio_url)]
    fresh = []
    reused = []
    seen = set()
    for t in usable:
        tid = track_id(t)
        if tid in seen:
            continue
        seen.add(tid)
        lbl = track_label(t)
        if tid not in recent_ids and lbl not in recent_labels:
            fresh.append(t)
        else:
            reused.append(t)
    return fresh + reused


def _pick_from_candidates(candidates, recent_ids, recent_labels, require_audio_url=False):
    ordered = _order_candidates(
        candidates, recent_ids, recent_labels, require_audio_url=require_audio_url
    )
    return ordered[0] if ordered else None


def download_track_audio(client, track, folder):
    url = track_audio_url(track)
    if not url:
        return None
    out_dir = Path(folder)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / 'track_audio.m4a'

    try:
        resp = requests.get(url, timeout=30, stream=True)
        resp.raise_for_status()
        with dest.open('wb') as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    fh.write(chunk)
        if dest.is_file() and dest.stat().st_size > 10_000:
            return dest
    except Exception:
        if dest.exists():
            try:
                dest.unlink()
            except OSError:
                pass

    downloader = getattr(client, 'track_download_by_url', None)
    if callable(downloader):
        try:
            downloaded = downloader(url, filename='track_audio', folder=out_dir)
            if isinstance(downloaded, (str, Path)):
                path = Path(downloaded)
                if path.is_file() and path.stat().st_size > 10_000:
                    return path
        except Exception:
            pass
    return None


def candidate_tracks(client, slot, item, fmt='carousel', history=(), require_audio_url=False, limit=5):
    recent = [
        r for r in sorted(history, key=lambda row: row.get('scheduled_at', ''))
        if r.get('status') in ('published', 'uploading', 'uncertain')
    ][-14:]
    recent_ids = {str(r.get('music_id')) for r in recent if r.get('music_id')}
    recent_labels = {r.get('music') for r in recent if r.get('music')}

    seed_src = slot.isoformat() + (item.get('source_url') or '') + fmt
    start = int(hashlib.sha256(seed_src.encode()).hexdigest(), 16) % len(MUSIC_QUERIES)

    for offset in range(3):
        query = MUSIC_QUERIES[(start + offset) % len(MUSIC_QUERIES)]
        try:
            results = client.search_music(query)
        except Exception:
            continue
        if isinstance(results, (list, tuple)) and results:
            ordered = _order_candidates(
                results, recent_ids, recent_labels, require_audio_url=require_audio_url
            )
            if ordered:
                return ordered[:limit]

    # Fallback to Instagram's trending feed/clips music surface.
    product = 'clips' if fmt == 'reel' else 'feed_post'
    try:
        resp = client.music_trending(product=product)
    except TypeError:
        try:
            resp = client.music_trending()
        except Exception:
            return []
    except Exception:
        return []

    if isinstance(resp, dict):
        items = resp.get('items') or []
        tracks = [entry['track'] for entry in items if isinstance(entry, dict) and entry.get('track')]
        return _order_candidates(
            tracks, recent_ids, recent_labels, require_audio_url=require_audio_url
        )[:limit]
    return []


def select_track(client, slot, item, fmt='carousel', history=()):
    tracks = candidate_tracks(client, slot, item, fmt=fmt, history=history, require_audio_url=False, limit=1)
    return tracks[0] if tracks else None

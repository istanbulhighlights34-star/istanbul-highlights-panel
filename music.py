"""Select varied, non-explicit background music from Instagram's native library."""
import hashlib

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


def track_label(track):
    title = (_val(track, 'title') or '').strip()
    artist = (_val(track, 'display_artist') or _val(track, 'subtitle') or _val(track, 'artist') or '').strip()
    if title and artist:
        return f'{title} — {artist}'
    return title or artist


def _is_usable(track):
    if track is None:
        return False
    if bool(_val(track, 'is_explicit', False)):
        return False
    if not track_id(track):
        return False
    if not (_val(track, 'title') or '').strip():
        return False
    return True


def _pick_from_candidates(candidates, recent_ids, recent_labels):
    usable = [t for t in candidates if _is_usable(t)]
    for t in usable:
        tid = track_id(t)
        lbl = track_label(t)
        if tid not in recent_ids and lbl not in recent_labels:
            return t
    return usable[0] if usable else None


def select_track(client, slot, item, fmt='carousel', history=()):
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
            picked = _pick_from_candidates(results, recent_ids, recent_labels)
            if picked is not None:
                return picked

    # Fallback to Instagram's trending feed/clips music surface.
    product = 'clips' if fmt == 'reel' else 'feed_post'
    try:
        resp = client.music_trending(product=product)
    except TypeError:
        try:
            resp = client.music_trending()
        except Exception:
            return None
    except Exception:
        return None

    if isinstance(resp, dict):
        items = resp.get('items') or []
        tracks = [entry['track'] for entry in items if isinstance(entry, dict) and entry.get('track')]
        return _pick_from_candidates(tracks, recent_ids, recent_labels)
    return None

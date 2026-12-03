"""Two high-retention daily English posts (12:00 Carousel, 18:00 Reel), bounded delayed execution."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
import uuid

from brand import render_carousel, render_free_design
from ledger import Ledger
import music
import reels
import site_content
from instagram_connection import connect

HOURS = (12, 18)
ACCOUNT = 'istanbul.highlights'


def due_slot(now):
    local = now.astimezone(ZoneInfo('Europe/Istanbul'))
    for hour in reversed(HOURS):
        slot = local.replace(hour=hour, minute=0, second=0, microsecond=0)
        if slot <= local:
            return slot
    if local.hour < 5:
        prev = local - timedelta(days=1)
        return prev.replace(hour=HOURS[-1], minute=0, second=0, microsecond=0)
    return None


def select_content(slot, history):
    urls = site_content.discover()
    if not urls:
        raise ValueError('No English place pages found.')
    # Deterministic daily shuffle, then prioritize unseen/least-recent places and iconic landmarks.
    seed = slot.date().isoformat()
    urls.sort(key=lambda u: hashlib.sha256((seed + u).encode()).hexdigest())
    last_place = {}
    last_image = {}
    for record in sorted(history, key=lambda r: r['scheduled_at']):
        if record['status'] in ('published', 'uploading', 'uncertain', 'preparing', 'ready'):
            last_place[record.get('source_url')] = record['scheduled_at']
            last_image[record.get('image_url')] = record['scheduled_at']
    urls.sort(key=lambda u: (last_place.get(u, ''), site_content.iconic_rank(u)))

    for url in urls[:12]:
        try:
            item = site_content.place(url)
            scored = []
            for image_url in item['images'][:6]:
                try:
                    data = site_content.photo(image_url)
                except (ValueError, OSError, site_content.requests.RequestException):
                    continue
                score = site_content.photo_score(data)
                scored.append((0 if image_url not in last_image else 1, -score, image_url, data))
            if not scored:
                continue
            scored.sort(key=lambda entry: (entry[0], entry[1]))
            selected_urls = [entry[2] for entry in scored[:4]]
            selected_bytes = [entry[3] for entry in scored[:4]]
            enriched = dict(item, image_url=selected_urls[0], images=selected_urls)
            return enriched, selected_bytes
        except (ValueError, OSError, site_content.requests.RequestException):
            continue
    raise ValueError('No usable site photo and English description available.')


def resolve_location(client, item):
    try:
        lat, lng, _ = site_content.place_location(item)
        results = client.location_search(lat, lng)
        if isinstance(results, (list, tuple)) and results:
            return results[0]
    except Exception:
        pass
    return None


def run(now=None, ledger=None, client_factory=None):
    now = now or datetime.now(timezone.utc)
    slot = due_slot(now)
    if slot is None:
        print('Outside publication window.')
        return
    # Never build or consume a slot until the intended account is connected.
    if os.getenv('IG_USERNAME') != ACCOUNT:
        raise RuntimeError('Connect the istanbul.highlights account first.')
    if not all(os.getenv(k) for k in ('IG_PASSWORD', 'IG_SESSION')):
        raise RuntimeError('A verified private Instagram session is required before scheduled publication.')

    ledger = ledger if ledger is not None else Ledger()
    job_id = str(uuid.uuid5(uuid.NAMESPACE_URL, 'istanbul-highlights:' + slot.isoformat()))
    if ledger.get(job_id):
        print('This publication slot already has a record; no duplicate.')
        return

    item, raw_media = select_content(slot, ledger.rows())
    photo_list = list(raw_media) if isinstance(raw_media, (list, tuple)) else [raw_media]
    fmt = 'reel' if (slot.hour == 18 and reels.ffmpeg_available()) else 'carousel'

    post = dict(
        id=job_id,
        scheduled_at=slot.isoformat(),
        created_at=now.isoformat(),
        status='preparing',
        format=fmt,
        title=item['title'],
        caption=site_content.caption(item, format_type=fmt),
        source_url=item['source_url'],
        image_url=item['image_url'],
        instagram_url=None,
        error=None,
    )
    # Commit reservation before any Instagram action. Failure stops publication.
    if not ledger.insert(post):
        return

    stage = 'preparing'
    try:
        with tempfile.TemporaryDirectory(prefix='highlights-auto-') as folder:
            root = Path(folder)
            raw_paths = []
            for idx, data in enumerate(photo_list):
                p = root / f'site_{idx}.jpg'
                p.write_bytes(data)
                raw_paths.append(p)

            slides_data = site_content.slide_copy(item)
            reel_mp4 = root / 'reel.mp4'
            reel_thumb = root / 'reel_thumb.jpg'
            slide_paths = []

            if fmt == 'reel' and not reels.ffmpeg_available():
                fmt = 'carousel'

            client = connect(client_factory)
            loc = resolve_location(client, item)
            extra = {'location': loc} if loc is not None else {}

            history = ledger.rows()
            track = None
            audio_path = None
            audio_start_ms = 0

            if fmt == 'reel':
                candidates = music.candidate_tracks(
                    client, slot, item, fmt='reel', history=history, require_audio_url=True
                )
                for cand in candidates[:3]:
                    if hasattr(client, 'clip_music_extra_data'):
                        try:
                            client.clip_music_extra_data(cand)
                        except Exception:
                            continue
                    downloaded = music.download_track_audio(client, cand, root)
                    if downloaded is not None:
                        track = cand
                        audio_path = downloaded
                        requested_ms = music.track_highlight_start_ms(track, 10000)
                        audio_start_ms = reels.effective_audio_start_ms(
                            audio_path, requested_ms, clip_duration_ms=10000
                        )
                        break

                if not reels.render_reel(
                    raw_paths,
                    reel_mp4,
                    reel_thumb,
                    item,
                    slides_data,
                    audio_path=audio_path,
                    audio_start_ms=audio_start_ms,
                ):
                    fmt = 'carousel'
                    track = None
                    audio_path = None
                    audio_start_ms = 0

            if fmt != 'reel':
                slide_paths = render_carousel(raw_paths, root / 'slides', item, slides_data)
                track = music.select_track(client, slot, item, fmt=fmt, history=history)
                if track is not None and hasattr(client, '_feed_music_params'):
                    try:
                        client._feed_music_params(track)
                    except Exception:
                        track = None
                if track is not None:
                    audio_start_ms = music.track_highlight_start_ms(track, 30000)

            track_name = music.track_label(track) if track is not None else None
            track_key = music.track_id(track) if track is not None else None

            # Persist uploading BEFORE the remote upload, so retries cannot duplicate.
            if not ledger.change(job_id, 'preparing', status='uploading', format=fmt, music=track_name, music_id=track_key):
                return
            stage = 'uploading'

            if fmt == 'reel':
                if track is not None and audio_path is not None and hasattr(client, 'clip_upload_with_music'):
                    media = client.clip_upload_with_music(
                        reel_mp4,
                        post['caption'],
                        track,
                        thumbnail=reel_thumb,
                        audio_asset_start_time=audio_start_ms,
                        overlap_duration=10000,
                        original_volume=0.0,
                        music_volume=1.0,
                        **extra,
                    )
                else:
                    media = client.clip_upload(reel_mp4, post['caption'], thumbnail=reel_thumb, **extra)
            elif len(slide_paths) >= 2:
                if track is not None and hasattr(client, 'album_upload_with_music'):
                    media = client.album_upload_with_music(
                        slide_paths,
                        post['caption'],
                        track,
                        audio_asset_start_time=audio_start_ms,
                        overlap_duration=30000,
                        **extra,
                    )
                else:
                    media = client.album_upload(slide_paths, post['caption'], **extra)
            else:
                final = slide_paths[0] if slide_paths else (root / 'branded.jpg')
                if not final.exists():
                    render_free_design(raw_paths[0], final, slides_data['hook'], slides_data['subtitle'], slides_data['kicker'])
                media = client.photo_upload(str(final), post['caption'], **extra)

            if not media or not getattr(media, 'pk', None) or not getattr(media, 'code', None):
                raise RuntimeError('Publication unconfirmed.')
            url_kind = 'reel' if fmt == 'reel' else 'p'
            ledger.change(
                job_id,
                'uploading',
                status='published',
                format=fmt,
                music=track_name,
                music_id=track_key,
                media_id=str(media.pk),
                instagram_url=f'https://www.instagram.com/{url_kind}/{media.code}/',
                published_at=datetime.now(timezone.utc).isoformat(),
            )
            print(f'Instagram {fmt} publication confirmed.')
    except Exception:
        # A failed state write leaves the earlier reservation intact: still no retry.
        try:
            ledger.change(
                job_id,
                stage,
                status='uncertain' if stage == 'uploading' else 'failed',
                error='Check Instagram before any retry.' if stage == 'uploading' else 'Publication did not start. Check connection and source.',
            )
        except Exception:
            pass
        raise RuntimeError('Automatic publication stopped; inspect status.') from None


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--url', default='https://istanbulhighlights.com/en/ayasofya')
    args = parser.parse_args()
    if args.preview:
        item = site_content.place(args.url)
        raw_paths = []
        preview_dir = Path('preview')
        preview_dir.mkdir(exist_ok=True)
        for idx, img_url in enumerate(item['images'][:3]):
            raw = preview_dir / f'source_{idx}.jpg'
            raw.write_bytes(site_content.photo(img_url))
            raw_paths.append(raw)
        slides_data = site_content.slide_copy(item)
        slides = render_carousel(raw_paths, preview_dir, item, slides_data)
        if slides:
            (preview_dir / 'post.jpg').write_bytes(slides[0].read_bytes())
        (preview_dir / 'caption.txt').write_text(site_content.caption(item))
        if reels.ffmpeg_available():
            reels.render_reel(raw_paths, preview_dir / 'reel.mp4', preview_dir / 'reel_thumb.jpg', item, slides_data)
        print('preview/slide_1..4.jpg & preview/caption.txt generated. No Instagram publication.')
    else:
        run()

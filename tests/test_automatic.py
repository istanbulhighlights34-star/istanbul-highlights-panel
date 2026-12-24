import io
import os
from pathlib import Path
import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from PIL import Image

import automatic
import brand
import music
import reels
import site_content

HTML = (
    '<html lang="en"><head>'
    '<meta property="og:type" content="article">'
    '<meta property="og:image" content="/images/place.jpg">'
    '</head><body>'
    '<h1>Hagia Sophia</h1>'
    '<p>Listen to this page</p>'
    '<div id="content-text">'
    '<h2>An Eternal Monument</h2>'
    '<p>The cultural heritage of two empires and a dome that defies the centuries at the heart of Istanbul.</p>'
    '<h2>Planning your visit</h2>'
    '<p>Arrive around 08:30 before tour groups peak, carry a scarf for the prayer hall, and keep 90 minutes free.</p>'
    '</div>'
    '<img src="https://elsewhere.example/photo.jpg">'
    '<img src="/images/place2.jpg">'
    '</body></html>'
)


def _dummy_jpeg_bytes(color=(70, 130, 160), size=(800, 600)):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, format='JPEG')
    return buf.getvalue()


class MemoryLedger:
    def __init__(self):
        self.posts = []

    def get(self, id):
        return next((p for p in self.posts if p['id'] == id), None)

    def rows(self):
        return self.posts

    def insert(self, post):
        self.posts.append(dict(post))
        return True

    def change(self, id, old, **data):
        p = self.get(id)
        if not p or p['status'] != old:
            return False
        p.update(data)
        return True


class AutomationTests(unittest.TestCase):
    def test_times_and_no_catchup(self):
        for utc_hour, local_hour in [(9, 12), (15, 18)]:
            slot = automatic.due_slot(datetime.fromisoformat(f'2026-10-09T{utc_hour:02}:00:00+00:00'))
            self.assertEqual(slot.hour, local_hour)
        for stamp in ['2026-10-09T02:00:00+00:00', '2026-10-09T08:59:00+00:00']:
            self.assertIsNone(automatic.due_slot(datetime.fromisoformat(stamp)))

    def test_delayed_run_uses_only_latest_slot_today(self):
        for stamp, hour in [
            ('2026-10-15T11:09:00+00:00', 12),
            ('2026-10-16T17:54:00+00:00', 18),
            ('2026-10-17T10:24:00+00:00', 12),
        ]:
            self.assertEqual(automatic.due_slot(datetime.fromisoformat(stamp)).hour, hour)
        # Post-midnight delayed evening run catches yesterday's 18:00 slot.
        delayed_evening = automatic.due_slot(datetime.fromisoformat('2026-11-30T22:20:21+00:00'))
        self.assertIsNotNone(delayed_evening)
        self.assertEqual(delayed_evening.day, 30)
        self.assertEqual(delayed_evening.hour, 18)
        self.assertIsNone(automatic.due_slot(datetime.fromisoformat('2026-10-17T02:00:00+00:00')))

    def test_discover_skips_hubs_and_only_english_site_photos(self):
        nav_html = (
            '<a href="/en/ayasofya">Hagia Sophia</a>'
            '<a href="/en/destinations">Destinations</a>'
            '<a href="/en/discover-istanbul">Discover</a>'
            '<a href="/en/emergency-consular">Emergency</a>'
        )
        urls = site_content.discover(nav_html)
        self.assertEqual(urls, ['https://istanbulhighlights.com/en/ayasofya'])

        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        self.assertEqual(len(item['images']), 2)
        cap = site_content.caption(item)
        self.assertNotIn('#events', cap)
        self.assertNotIn('https://istanbulhighlights.com', cap)
        self.assertIn('#VisitIstanbul', cap)
        self.assertIn('in our bio', cap)
        self.assertLess(len(item['summary']), 450)

        slides = site_content.slide_copy(item)
        self.assertIn('08:30', slides['tip_text'])
        self.assertNotIn('Listen to this page', slides['story_text'])

        with self.assertRaises(ValueError):
            site_content.place('https://istanbulhighlights.com/en/x', HTML.replace('lang="en"', 'lang="tr"'))
        for url in [
            'http://istanbulhighlights.com/images/x.jpg',
            'https://istanbulhighlights.com.evil.test/x',
            'https://elsewhere.test/x',
            'https://istanbulhighlights.com:444/x',
            'https://user@istanbulhighlights.com/x',
        ]:
            with self.assertRaises(ValueError):
                site_content.site_url(url)

    def test_carousel_rendering_produces_four_slides(self):
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        slides_data = site_content.slide_copy(item)
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / 'a.jpg'
            p2 = Path(tmp) / 'b.jpg'
            p1.write_bytes(_dummy_jpeg_bytes((45, 95, 130)))
            p2.write_bytes(_dummy_jpeg_bytes((120, 100, 80)))
            out_slides = brand.render_carousel([p1, p2], Path(tmp) / 'out', item, slides_data)
            self.assertEqual(len(out_slides), 4)
            for s in out_slides:
                self.assertTrue(s.is_file())
                with Image.open(s) as img:
                    self.assertEqual(img.size, (1080, 1350))

    def test_vivid_photo_pipeline_keeps_upper_photo_unfogged(self):
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        slides_data = site_content.slide_copy(item)
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / 'vivid1.jpg'
            p2 = Path(tmp) / 'vivid2.jpg'
            p1.write_bytes(_dummy_jpeg_bytes((40, 165, 215)))
            p2.write_bytes(_dummy_jpeg_bytes((210, 135, 55)))
            out_slides = brand.render_carousel([p1, p2], Path(tmp) / 'out', item, slides_data)
            with Image.open(out_slides[0]) as s1, Image.open(out_slides[1]) as s2:
                self.assertEqual(s1.size, (1080, 1350))
                self.assertEqual(s2.size, (1080, 1350))
                self.assertIn('icc_profile', s1.info)
                self.assertIn('icc_profile', s2.info)
                r1, g1, b1 = s1.getpixel((540, 300))
                r2, g2, b2 = s2.getpixel((540, 300))
                self.assertGreater(b1, 180)
                self.assertLess(r1, 90)
                self.assertGreater(r2, 180)
                self.assertLess(b2, 90)

    def exercise_carousel(self, failure=False):
        ledger = MemoryLedger()
        client = Mock()
        client.account_info.return_value.username = 'istanbul.highlights'
        client.location_search.return_value = [Mock(name='Hagia Sophia')]
        client.album_upload.return_value = Mock(pk=123, code='confirmed')
        if failure:
            client.album_upload.side_effect = TimeoutError()
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        item['image_url'] = item['images'][0]
        now = datetime.fromisoformat('2026-10-09T09:00:00+00:00')
        env = {'IG_USERNAME': 'istanbul.highlights', 'IG_PASSWORD': 'test-password', 'IG_SESSION': '{}'}
        photos = [_dummy_jpeg_bytes((50, 100, 140)), _dummy_jpeg_bytes((140, 110, 85))]
        with patch.dict(os.environ, env), patch('automatic.select_content', return_value=(item, photos)):
            if failure:
                with self.assertRaises(RuntimeError):
                    automatic.run(now, ledger, lambda: client)
            else:
                automatic.run(now, ledger, lambda: client)
            automatic.run(now, ledger, lambda: client)
        self.assertEqual(client.album_upload.call_count, 1)
        self.assertEqual(ledger.posts[0]['status'], 'uncertain' if failure else 'published')
        self.assertEqual(ledger.posts[0]['format'], 'carousel')

    def test_single_carousel_per_slot(self):
        self.exercise_carousel()

    def test_uncertain_never_retries(self):
        self.exercise_carousel(True)

    def test_reel_slot_uses_clip_upload_and_falls_back_when_no_ffmpeg(self):
        ledger = MemoryLedger()
        client = Mock()
        client.account_info.return_value.username = 'istanbul.highlights'
        client.location_search.return_value = []
        client.clip_upload.return_value = Mock(pk=456, code='reelcode')
        client.album_upload.return_value = Mock(pk=789, code='carouselcode')
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        item['image_url'] = item['images'][0]
        now_reel = datetime.fromisoformat('2026-10-09T15:00:00+00:00')
        env = {'IG_USERNAME': 'istanbul.highlights', 'IG_PASSWORD': 'test-password', 'IG_SESSION': '{}'}
        photos = [_dummy_jpeg_bytes((50, 100, 140)), _dummy_jpeg_bytes((140, 110, 85))]

        with (
            patch.dict(os.environ, env),
            patch('automatic.select_content', return_value=(item, photos)),
            patch('automatic.reels.ffmpeg_available', return_value=True),
            patch('automatic.reels.render_reel', return_value=True),
        ):
            automatic.run(now_reel, ledger, lambda: client)
        self.assertEqual(client.clip_upload.call_count, 1)
        self.assertEqual(ledger.posts[0]['format'], 'reel')
        self.assertIn('/reel/reelcode/', ledger.posts[0]['instagram_url'])

        ledger2 = MemoryLedger()
        with (
            patch.dict(os.environ, env),
            patch('automatic.select_content', return_value=(item, photos)),
            patch('automatic.reels.ffmpeg_available', return_value=False),
        ):
            automatic.run(now_reel, ledger2, lambda: client)
        self.assertEqual(client.album_upload.call_count, 1)
        self.assertEqual(ledger2.posts[0]['format'], 'carousel')

    def test_failed_ledger_commit_never_uploads(self):
        ledger = MemoryLedger()
        ledger.insert = Mock(side_effect=RuntimeError('cannot commit'))
        client = Mock()
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        item['image_url'] = item['images'][0]
        with patch.dict(os.environ, {'IG_USERNAME': 'istanbul.highlights', 'IG_PASSWORD': 'x', 'IG_SESSION': '{}'}), patch(
            'automatic.select_content', return_value=(item, [_dummy_jpeg_bytes()])
        ):
            with self.assertRaises(RuntimeError):
                automatic.run(datetime.fromisoformat('2026-10-09T09:00:00+00:00'), ledger, lambda: client)
        client.album_upload.assert_not_called()
        client.photo_upload.assert_not_called()

    def test_no_upload_route(self):
        from panel.app import create_app

        with patch.dict(os.environ, {'PANEL_PASSWORD': 'test', 'PANEL_SESSION_SECRET': 'test'}):
            app = create_app()
            app.config['SESSION_COOKIE_SECURE'] = False
            client = app.test_client()
            self.assertEqual(client.get('/health').status_code, 200)
            self.assertEqual(client.get('/').status_code, 302)
            with client.session_transaction() as session:
                session['owner'] = True
                session['csrf'] = 'token'
            self.assertEqual(client.post('/preview', data={'csrf': 'token'}).status_code, 404)
            with patch('panel.app.Ledger') as ledger:
                ledger.return_value.rows.return_value = []
                html = client.get('/').data.decode()
                self.assertIn('12:00', html)
                self.assertIn('18:00', html)
                self.assertNotIn('type="file"', html)

    def test_password_only_connection_never_publishes(self):
        from instagram_connection import connect

        client = Mock()
        client.account_info.return_value.username = 'istanbul.highlights'
        with patch.dict(os.environ, {'IG_USERNAME': 'istanbul.highlights', 'IG_PASSWORD': 'test-only', 'IG_SESSION': ''}):
            self.assertIs(connect(lambda: client), client)
        client.set_settings.assert_not_called()
        client.photo_upload.assert_not_called()

    def test_music_selection_skips_explicit_and_recent_tracks(self):
        slot = datetime.fromisoformat('2026-12-02T12:00:00+03:00')
        item = {'source_url': 'https://istanbulhighlights.com/en/ayasofya'}
        client = Mock()
        client.search_music.return_value = [
            {'id': '1', 'audio_cluster_id': 101, 'title': 'Explicit Track', 'subtitle': 'Artist A', 'is_explicit': True, 'uri': 'https://cdn.example/1.m4a'},
            {'id': '2', 'audio_cluster_id': 102, 'title': 'Recent Track', 'subtitle': 'Artist B', 'is_explicit': False, 'uri': 'https://cdn.example/2.m4a'},
            {'id': '3', 'audio_cluster_id': 103, 'title': 'Bosphorus Chill', 'subtitle': 'Istanbul Trio', 'is_explicit': False, 'uri': 'https://cdn.example/3.m4a', 'highlight_start_times_in_ms': [15000], 'duration_in_ms': 45000},
            {'id': '4', 'title': 'Missing Cluster', 'subtitle': 'Artist D', 'is_explicit': False, 'uri': 'https://cdn.example/4.m4a'},
        ]
        history = [{'scheduled_at': '2026-12-01T12:00:00+03:00', 'status': 'published', 'music_id': '2', 'music': 'Recent Track — Artist B'}]
        picked = music.select_track(client, slot, item, fmt='carousel', history=history)
        self.assertEqual(music.track_id(picked), '3')
        self.assertEqual(music.track_cluster_id(picked), '103')
        self.assertEqual(music.track_audio_url(picked), 'https://cdn.example/3.m4a')
        self.assertEqual(music.track_highlight_start_ms(picked, 10000), 15000)
        self.assertEqual(music.track_highlight_start_ms({'highlight_start_times_in_ms': [40000], 'duration_in_ms': 45000}, 10000), 35000)
        self.assertEqual(music.track_label(picked), 'Bosphorus Chill — Istanbul Trio')

        cands = music.candidate_tracks(
            client,
            slot,
            item,
            fmt='reel',
            history=[{'scheduled_at': '2026-12-01T12:00:00+03:00', 'status': 'published', 'music_id': '2'}],
            require_audio_url=True,
        )
        self.assertEqual([music.track_id(t) for t in cands], ['3', '2'])

        # Fallback to trending when search returns empty, and None on errors.
        client.search_music.return_value = []
        client.music_trending.return_value = {
            'items': [{'track': {'id': '9', 'audio_cluster_id': 909, 'title': 'Golden Horn', 'display_artist': 'Galata Acoustic', 'is_explicit': False}}]
        }
        picked2 = music.select_track(client, slot, item, fmt='reel', history=[])
        self.assertEqual(music.track_id(picked2), '9')
        self.assertEqual(music.candidate_tracks(client, slot, item, fmt='reel', history=[], require_audio_url=True), [])

        client.music_trending.side_effect = RuntimeError('network')
        self.assertIsNone(music.select_track(client, slot, item, fmt='reel', history=[]))

    def test_carousel_and_reel_use_with_music_endpoints_when_track_available(self):
        item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
        item['image_url'] = item['images'][0]
        photos = [_dummy_jpeg_bytes((50, 100, 140)), _dummy_jpeg_bytes((140, 110, 85))]
        env = {'IG_USERNAME': 'istanbul.highlights', 'IG_PASSWORD': 'test-password', 'IG_SESSION': '{}'}
        track = {
            'id': '777',
            'audio_cluster_id': 555666,
            'title': 'Sunset Bosphorus',
            'subtitle': 'Chill Mix',
            'is_explicit': False,
            'uri': 'https://cdn.example/track.m4a',
            'highlight_start_times_in_ms': [15000],
            'duration_in_ms': 45000,
        }

        # Carousel with music
        ledger_c = MemoryLedger()
        client_c = Mock()
        client_c.account_info.return_value.username = 'istanbul.highlights'
        client_c.location_search.return_value = []
        client_c.search_music.return_value = [track]
        client_c.album_upload_with_music.return_value = Mock(pk=101, code='car101')
        with patch.dict(os.environ, env), patch('automatic.select_content', return_value=(item, photos)):
            automatic.run(datetime.fromisoformat('2026-10-09T09:00:00+00:00'), ledger_c, lambda: client_c)
        self.assertEqual(client_c.album_upload_with_music.call_count, 1)
        _, c_kwargs = client_c.album_upload_with_music.call_args
        self.assertEqual(c_kwargs['audio_asset_start_time'], 15000)
        self.assertEqual(c_kwargs['overlap_duration'], 30000)
        client_c.album_upload.assert_not_called()
        self.assertEqual(ledger_c.posts[0]['music'], 'Sunset Bosphorus — Chill Mix')
        self.assertEqual(ledger_c.posts[0]['music_id'], '777')

        # Reel with downloaded & muxed music
        ledger_r = MemoryLedger()
        client_r = Mock()
        client_r.account_info.return_value.username = 'istanbul.highlights'
        client_r.location_search.return_value = []
        client_r.search_music.return_value = [track]
        client_r.clip_upload_with_music.return_value = Mock(pk=202, code='reel202')
        with tempfile.TemporaryDirectory() as tmp:
            fake_audio = Path(tmp) / 'track_audio.m4a'
            fake_audio.write_bytes(b'M4A' * 5000)
            with (
                patch.dict(os.environ, env),
                patch('automatic.select_content', return_value=(item, photos)),
                patch('automatic.reels.ffmpeg_available', return_value=True),
                patch('automatic.music.download_track_audio', return_value=fake_audio),
                patch('automatic.reels.effective_audio_start_ms', return_value=15000),
                patch('automatic.reels.render_reel', return_value=True) as mock_render,
            ):
                automatic.run(datetime.fromisoformat('2026-10-09T15:00:00+00:00'), ledger_r, lambda: client_r)
        self.assertEqual(mock_render.call_args.kwargs['audio_path'], fake_audio)
        self.assertEqual(mock_render.call_args.kwargs['audio_start_ms'], 15000)
        self.assertEqual(client_r.clip_upload_with_music.call_count, 1)
        _, kwargs = client_r.clip_upload_with_music.call_args
        self.assertEqual(kwargs['audio_asset_start_time'], 15000)
        self.assertEqual(kwargs['overlap_duration'], 10000)
        self.assertEqual(kwargs['original_volume'], 0.0)
        self.assertEqual(kwargs['music_volume'], 1.0)
        self.assertIsNotNone(kwargs['thumbnail'])
        client_r.clip_upload.assert_not_called()
        self.assertEqual(ledger_r.posts[0]['music'], 'Sunset Bosphorus — Chill Mix')

        # Reel falls back to clip_upload (no fake music metadata) if audio download fails
        ledger_fb = MemoryLedger()
        client_fb = Mock()
        client_fb.account_info.return_value.username = 'istanbul.highlights'
        client_fb.location_search.return_value = []
        client_fb.search_music.return_value = [track]
        client_fb.clip_upload.return_value = Mock(pk=303, code='reel303')
        with (
            patch.dict(os.environ, env),
            patch('automatic.select_content', return_value=(item, photos)),
            patch('automatic.reels.ffmpeg_available', return_value=True),
            patch('automatic.music.download_track_audio', return_value=None),
            patch('automatic.reels.render_reel', return_value=True) as mock_render_fb,
        ):
            automatic.run(datetime.fromisoformat('2026-10-09T15:00:00+00:00'), ledger_fb, lambda: client_fb)
        self.assertIsNone(mock_render_fb.call_args.kwargs['audio_path'])
        self.assertEqual(client_fb.clip_upload.call_count, 1)
        client_fb.clip_upload_with_music.assert_not_called()
        self.assertIsNone(ledger_fb.posts[0]['music'])

    def test_download_track_audio_and_reel_mux_args(self):
        track = {'id': '88', 'audio_cluster_id': 99, 'title': 'Lo-Fi', 'uri': 'https://cdn.example/song.m4a'}
        with tempfile.TemporaryDirectory() as tmp:
            fake_resp = Mock()
            fake_resp.iter_content.return_value = [b'x' * 12000]
            with patch('music.requests.get', return_value=fake_resp):
                audio_file = music.download_track_audio(Mock(), track, tmp)
            self.assertIsNotNone(audio_file)
            self.assertTrue(audio_file.is_file())

            p1 = Path(tmp) / 'a.jpg'
            p2 = Path(tmp) / 'b.jpg'
            p1.write_bytes(_dummy_jpeg_bytes((45, 95, 130)))
            p2.write_bytes(_dummy_jpeg_bytes((120, 100, 80)))
            item = site_content.place('https://istanbulhighlights.com/en/ayasofya', HTML)
            slides_data = site_content.slide_copy(item)
            out_mp4 = Path(tmp) / 'reel.mp4'
            out_thumb = Path(tmp) / 'thumb.jpg'

            def fake_run(cmd, **kwargs):
                out_mp4.write_bytes(b'0' * 60000)
                return Mock(returncode=0)

            with (
                patch('reels.ffmpeg_available', return_value=True),
                patch('reels._probe_audio_duration', return_value=30.0),
                patch('reels.subprocess.run', side_effect=fake_run) as mock_sub,
            ):
                ok = reels.render_reel(
                    [p1, p2], out_mp4, out_thumb, item, slides_data, audio_path=audio_file, audio_start_ms=15000
                )
            self.assertTrue(ok)
            cmd = mock_sub.call_args.args[0]
            self.assertIn('15.000', cmd)
            self.assertIn('[aout]', cmd)
            self.assertNotIn('anullsrc=channel_layout=stereo:sample_rate=44100', cmd)

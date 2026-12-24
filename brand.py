"""Full-bleed Bosphorus turquoise editorial carousels & 9:16 Reels frames."""
import base64
import io
from pathlib import Path
from PIL import Image, ImageCms, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageStat

_SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()


def _save_vivid_jpeg(image, destination):
    rgb = image.convert('RGB') if image.mode != 'RGB' else image
    rgb.save(destination, 'JPEG', quality=96, subsampling=0, optimize=True, icc_profile=_SRGB_ICC)

PAPER = '#F7FAF9'
INK = '#173443'
ACCENT = '#106773'
TEAL_BRIGHT = '#56C2CE'
MUTED = '#526775'
DARK = '#0D1F2A'
WHITE = '#FFFFFF'
CREAM = '#E6F2F0'

_FONT_CACHE = {}


def font(size, serif=False, bold=False):
    name = ('PlayfairDisplay-Bold' if bold else 'PlayfairDisplay-Regular') if serif else 'PlusJakartaSans-Regular'
    key = (name, size)
    if key not in _FONT_CACHE:
        path = Path(__file__).resolve().parent / 'fonts' / (name + '.ttf.b64')
        _FONT_CACHE[key] = base64.b64decode(path.read_text())
    return ImageFont.truetype(io.BytesIO(_FONT_CACHE[key]), size)


def tracked_width(draw, text, face, spacing):
    return sum(draw.textlength(char, font=face) for char in text) + max(0, len(text) - 1) * spacing


def tracked_text(draw, text, x, baseline, face, spacing, fill):
    for char in text:
        draw.text((x, baseline), char, font=face, fill=fill, anchor='ls')
        x += draw.textlength(char, font=face) + spacing
    return x


def logo(size=120, bg=PAPER):
    asset = Path(__file__).resolve().parent / 'assets' / 'ih-logo-mark.png'
    image = Image.new('RGBA', (size, size), bg)
    if asset.is_file():
        with Image.open(asset) as emblem:
            mark = emblem.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
            image.alpha_composite(mark)
            return image
    d = ImageDraw.Draw(image)
    d.ellipse((size * .10, size * .10, size * .90, size * .90), outline=ACCENT, width=max(2, round(size * .03)))
    f = font(round(size * .34), True, True)
    d.text((size / 2, size / 2), 'IH', font=f, fill=ACCENT, anchor='mm')
    return image


def enhance_photo(image):
    rgb = ImageOps.exif_transpose(image).convert('RGB')
    lo, hi = ImageStat.Stat(rgb.convert('L')).extrema[0]
    if hi - lo >= 25:
        auto = ImageOps.autocontrast(rgb, cutoff=(0.4, 0.4))
        rgb = Image.blend(rgb, auto, 0.7)
    mean_luma = ImageStat.Stat(rgb.convert('L')).mean[0]
    if mean_luma < 105:
        gamma = max(0.78, min(0.94, mean_luma / 115.0))
        lut = [round(255 * ((i / 255.0) ** gamma)) for i in range(256)]
        rgb = rgb.point(lut * 3)
    sat_mean = ImageStat.Stat(rgb.convert('HSV')).mean[1]
    if sat_mean < 65:
        sat_factor = 1.32
    elif sat_mean < 105:
        sat_factor = 1.24
    else:
        sat_factor = 1.15
    rgb = ImageEnhance.Color(rgb).enhance(sat_factor)
    rgb = ImageEnhance.Contrast(rgb).enhance(1.14)
    return rgb


def _fit_photo(source, size):
    with Image.open(source) as img:
        enhanced = enhance_photo(img)
        fitted = ImageOps.fit(enhanced, size, method=Image.Resampling.LANCZOS)
        return fitted.filter(ImageFilter.UnsharpMask(radius=1.3, percent=125, threshold=2))


def _apply_vertical_gradient(canvas, y_start, y_end, top_rgba, bottom_rgba, power=1.85):
    w, _ = canvas.size
    h = max(1, y_end - y_start)
    strip = Image.new('RGBA', (1, h))
    px = strip.load()
    for i in range(h):
        t = (i / max(1, h - 1)) ** power
        px[0, i] = (
            round(top_rgba[0] + (bottom_rgba[0] - top_rgba[0]) * t),
            round(top_rgba[1] + (bottom_rgba[1] - top_rgba[1]) * t),
            round(top_rgba[2] + (bottom_rgba[2] - top_rgba[2]) * t),
            round(top_rgba[3] + (bottom_rgba[3] - top_rgba[3]) * t),
        )
    overlay = strip.resize((w, h), Image.Resampling.BILINEAR)
    base = canvas.convert('RGBA')
    base.alpha_composite(overlay, (0, y_start))
    return base


def _wrap_text(draw, text, face, max_width, max_lines=4):
    words = (text or '').split()
    if not words:
        return []
    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = current + ' ' + word
        if draw.textlength(candidate, font=face) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines:
                break
    else:
        lines.append(current)
        return lines[:max_lines]

    if len(lines) == max_lines:
        last = lines[-1]
        while last and draw.textlength(last + '…', font=face) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = (last + '…') if not last.endswith('…') else last
    else:
        lines.append(current)
    return lines[:max_lines]


def _draw_lines(draw, lines, x, y, face, fill, line_height, align='left', max_width=None):
    cur_y = y
    for line in lines:
        if align == 'center' and max_width is not None:
            lw = draw.textlength(line, font=face)
            draw.text((x + (max_width - lw) / 2, cur_y), line, font=face, fill=fill)
        else:
            draw.text((x, cur_y), line, font=face, fill=fill)
        cur_y += line_height
    return cur_y


def _draw_pill(canvas_rgba, x, y, text, face, bg_rgba, text_color, outline_rgba=None, pad_x=24, pad_y=12, align_right=False):
    d = ImageDraw.Draw(canvas_rgba)
    tw = d.textlength(text, font=face)
    th = face.size
    pw = round(tw + pad_x * 2)
    ph = round(th + pad_y * 2)
    left = (x - pw) if align_right else x
    overlay = Image.new('RGBA', canvas_rgba.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle((left, y, left + pw, y + ph), radius=ph // 2, fill=bg_rgba, outline=outline_rgba, width=2 if outline_rgba else 0)
    canvas_rgba.alpha_composite(overlay)
    d = ImageDraw.Draw(canvas_rgba)
    d.text((left + pw / 2, y + ph / 2), text, font=face, fill=text_color, anchor='mm')
    return pw, ph


def render_free_design(
    source,
    destination,
    headline='Istanbul',
    subtitle='',
    kicker='ISTANBUL GUIDE · 2026',
    slide_badge=None,
    swipe_hint=False,
):
    canvas = _fit_photo(source, (1080, 1350))
    rgba = canvas.convert('RGBA')
    measure_draw = ImageDraw.Draw(rgba)
    max_w = 952
    h_size = 64
    lines = []
    while h_size >= 44:
        h_face = font(h_size, serif=True, bold=True)
        lines = _wrap_text(measure_draw, headline, h_face, max_w, max_lines=3)
        if len(lines) <= 3 and all(measure_draw.textlength(line, font=h_face) <= max_w for line in lines):
            if len(lines) <= 2 or h_size <= 54:
                break
        h_size -= 4
    h_face = font(h_size, serif=True, bold=True)
    h_lh = round(h_size * 1.16)

    sub_face = font(29, serif=False)
    sub_lines = _wrap_text(measure_draw, subtitle, sub_face, max_w, max_lines=2) if subtitle else []
    sub_lh = 40

    footer_y = 1265
    sub_h = len(sub_lines) * sub_lh + (18 if sub_lines else 0)
    head_h = len(lines) * h_lh
    headline_y = footer_y - 34 - sub_h - head_h

    grad_top = max(780, headline_y - 110)
    rgba = _apply_vertical_gradient(rgba, grad_top, 1350, (13, 31, 42, 0), (13, 31, 42, 228))

    kicker_face = font(21, serif=False)
    _draw_pill(
        rgba, 64, 58, kicker.upper(), kicker_face,
        bg_rgba=(13, 31, 42, 195), text_color=TEAL_BRIGHT,
        outline_rgba=(86, 194, 206, 150), pad_x=22, pad_y=11,
    )
    if slide_badge:
        _draw_pill(
            rgba, 1080 - 64, 58, slide_badge, font(21, serif=False),
            bg_rgba=(13, 31, 42, 185), text_color=WHITE,
            outline_rgba=(255, 255, 255, 90), pad_x=20, pad_y=11, align_right=True,
        )

    d = ImageDraw.Draw(rgba)
    d.rounded_rectangle((64, headline_y - 24, 160, headline_y - 18), radius=3, fill=TEAL_BRIGHT)
    after_h = _draw_lines(d, lines, 64, headline_y, h_face, WHITE, h_lh)
    if sub_lines:
        _draw_lines(d, sub_lines, 64, after_h + 12, sub_face, CREAM, sub_lh)

    d.line((64, footer_y - 16, 1016, footer_y - 16), fill=(255, 255, 255, 55), width=2)
    d.text((64, footer_y + 18), 'ISTANBUL HIGHLIGHTS', font=font(22, serif=False), fill=WHITE, anchor='lm')
    if swipe_hint:
        _draw_pill(
            rgba, 1016, footer_y - 3, 'SWIPE FOR TIPS  →', font(20, serif=False),
            bg_rgba=(16, 103, 115, 235), text_color=WHITE, pad_x=20, pad_y=10, align_right=True,
        )
    else:
        d.text((1016, footer_y + 18), 'istanbulhighlights.com', font=font(24, serif=True), fill=TEAL_BRIGHT, anchor='rm')

    _save_vivid_jpeg(rgba, destination)
    return True


def _render_split_editorial_slide(source, destination, label, heading, body, slide_badge):
    photo_h = 770
    top_photo = _fit_photo(source, (1080, photo_h))
    canvas = Image.new('RGB', (1080, 1350), PAPER)
    canvas.paste(top_photo, (0, 0))
    rgba = canvas.convert('RGBA')
    ImageDraw.Draw(rgba).line((0, photo_h, 1080, photo_h), fill=TEAL_BRIGHT, width=3)

    _draw_pill(
        rgba, 1080 - 60, 52, slide_badge, font(21, serif=False),
        bg_rgba=(13, 31, 42, 185), text_color=WHITE,
        outline_rgba=(255, 255, 255, 90), pad_x=20, pad_y=10, align_right=True,
    )

    d = ImageDraw.Draw(rgba)
    d.text((68, 792), label.upper(), font=font(22, serif=False), fill=ACCENT)
    d.rounded_rectangle((68, 833, 148, 838), radius=2, fill=ACCENT)

    h_size = 46
    h_face = font(h_size, serif=True, bold=True)
    h_lines = _wrap_text(d, heading, h_face, 944, max_lines=2)
    y_after_h = _draw_lines(d, h_lines, 68, 856, h_face, INK, round(h_size * 1.18))

    b_face = font(30, serif=False)
    b_lines = _wrap_text(d, body, b_face, 944, max_lines=6)
    _draw_lines(d, b_lines, 68, y_after_h + 16, b_face, MUTED, 42)

    d.line((68, 1252, 1012, 1252), fill='#D5E5E4', width=2)
    d.text((68, 1288), '@istanbul.highlights', font=font(22, serif=False), fill=ACCENT, anchor='lm')
    d.text((1012, 1288), 'SWIPE  →', font=font(20, serif=False), fill=MUTED, anchor='rm')

    _save_vivid_jpeg(rgba, destination)


def _render_cta_slide(source, destination, item, slides_data, size=(1080, 1350), badge='4 / 4'):
    w, h = size
    bg = _fit_photo(source, size).filter(ImageFilter.GaussianBlur(14))
    bg = ImageEnhance.Brightness(bg).enhance(0.52)
    rgba = bg.convert('RGBA')

    card_mx = 76
    card_my = round(h * 0.16)
    card_w = w - card_mx * 2
    card_h = h - card_my * 2

    overlay = Image.new('RGBA', size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle((card_mx, card_my, card_mx + card_w, card_my + card_h), radius=36, fill=(247, 250, 249, 246), outline=(213, 229, 228, 255), width=2)
    rgba.alpha_composite(overlay)

    ih_logo = logo(124, bg=(0, 0, 0, 0))
    rgba = bg.convert('RGBA')
    rgba.alpha_composite(overlay)
    rgba.alpha_composite(ih_logo, (round((w - 124) / 2), card_my + 42))
    d = ImageDraw.Draw(rgba)
    cy = card_my + 188
    kface = font(20, serif=False)
    kw = d.textlength(slides_data['kicker'], font=kface) + 44
    _draw_pill(
        rgba, round((w - kw) / 2), cy, slides_data['kicker'], kface,
        bg_rgba=(229, 242, 240, 255), text_color=ACCENT,
        outline_rgba=(16, 103, 115, 90), pad_x=22, pad_y=10,
    )
    d = ImageDraw.Draw(rgba)

    head_face = font(50, serif=True, bold=True)
    head_lines = _wrap_text(d, slides_data['cta_headline'], head_face, card_w - 110, max_lines=3)
    cy_text = _draw_lines(d, head_lines, card_mx + 55, cy + 72, head_face, INK, 60, align='center', max_width=card_w - 110)

    sub_face = font(30, serif=False)
    sub_lines = _wrap_text(d, slides_data['cta_sub'], sub_face, card_w - 120, max_lines=3)
    cy_sub = _draw_lines(d, sub_lines, card_mx + 60, cy_text + 22, sub_face, MUTED, 43, align='center', max_width=card_w - 120)

    btn_text = 'Link in Bio · istanbulhighlights.com'
    btn_face = font(25, serif=False)
    bw = d.textlength(btn_text, font=btn_face) + 64
    btn_y = min(card_my + card_h - 148, cy_sub + 36)
    _draw_pill(
        rgba, round((w - bw) / 2), btn_y, btn_text, btn_face,
        bg_rgba=(16, 103, 115, 255), text_color=WHITE, pad_x=32, pad_y=16,
    )

    d = ImageDraw.Draw(rgba)
    d.text((w / 2, card_my + card_h - 46), f'{badge} · @istanbul.highlights', font=font(22, serif=False), fill=ACCENT, anchor='mm')
    _save_vivid_jpeg(rgba, destination)


def render_carousel(image_paths, output_dir, item, slides_data):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    sources = list(image_paths)
    p1 = sources[0]
    p2 = sources[1 % len(sources)]
    p3 = sources[2 % len(sources)]

    slide_1 = out / 'slide_1.jpg'
    slide_2 = out / 'slide_2.jpg'
    slide_3 = out / 'slide_3.jpg'
    slide_4 = out / 'slide_4.jpg'

    render_free_design(
        p1,
        slide_1,
        headline=slides_data['hook'],
        subtitle=slides_data['subtitle'],
        kicker=slides_data['kicker'],
        slide_badge='1 / 4',
        swipe_hint=True,
    )
    _render_split_editorial_slide(
        p2,
        slide_2,
        label=slides_data['story_label'],
        heading=item['title'],
        body=slides_data['story_text'],
        slide_badge='2 / 4',
    )
    _render_split_editorial_slide(
        p3,
        slide_3,
        label=slides_data['tip_label'],
        heading=slides_data.get('tip_heading', 'Plan Your Visit'),
        body=slides_data['tip_text'],
        slide_badge='3 / 4',
    )
    _render_cta_slide(p1, slide_4, item, slides_data, size=(1080, 1350), badge='4 / 4')
    return [slide_1, slide_2, slide_3, slide_4]


def _render_reel_text_frame(source, destination, kicker, headline, body, footer_badge):
    # Safe zones for 1080x1920 IG Reels: keep text inside y=290..1460.
    canvas = _fit_photo(source, (1080, 1920))
    rgba = canvas.convert('RGBA')
    measure_draw = ImageDraw.Draw(rgba)
    max_w = 936
    h_size = 66
    lines = []
    while h_size >= 46:
        h_face = font(h_size, serif=True, bold=True)
        lines = _wrap_text(measure_draw, headline, h_face, max_w, max_lines=3)
        if len(lines) <= 3 and all(measure_draw.textlength(l, font=h_face) <= max_w for l in lines):
            break
        h_size -= 4
    h_face = font(h_size, serif=True, bold=True)
    h_lh = round(h_size * 1.18)

    b_face = font(34, serif=False)
    b_lines = _wrap_text(measure_draw, body, b_face, max_w, max_lines=4) if body else []
    b_lh = 48

    safe_bottom = 1435
    body_h = len(b_lines) * b_lh + (22 if b_lines else 0)
    head_h = len(lines) * h_lh
    start_y = safe_bottom - 66 - body_h - head_h

    grad_top = max(1020, start_y - 130)
    rgba = _apply_vertical_gradient(rgba, grad_top, 1920, (13, 31, 42, 0), (13, 31, 42, 232))

    kface = font(24, serif=False)
    _draw_pill(
        rgba, 72, 280, kicker.upper(), kface,
        bg_rgba=(13, 31, 42, 195), text_color=TEAL_BRIGHT,
        outline_rgba=(86, 194, 206, 165), pad_x=24, pad_y=12,
    )

    d = ImageDraw.Draw(rgba)
    d.rounded_rectangle((72, start_y - 24, 176, start_y - 18), radius=3, fill=TEAL_BRIGHT)
    after_h = _draw_lines(d, lines, 72, start_y, h_face, WHITE, h_lh)
    if b_lines:
        _draw_lines(d, b_lines, 72, after_h + 16, b_face, CREAM, b_lh)

    d.text((72, safe_bottom), footer_badge, font=font(24, serif=False), fill=TEAL_BRIGHT, anchor='lm')
    _save_vivid_jpeg(rgba, destination)


def render_reel_frames(image_paths, output_dir, item, slides_data):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    sources = list(image_paths)
    p1 = sources[0]
    p2 = sources[1 % len(sources)]
    p3 = sources[2 % len(sources)]

    f1 = out / 'reel_1.jpg'
    f2 = out / 'reel_2.jpg'
    f3 = out / 'reel_3.jpg'
    f4 = out / 'reel_4.jpg'
    thumb = out / 'reel_thumb.jpg'

    _render_reel_text_frame(
        p1, f1,
        kicker=slides_data['kicker'],
        headline=slides_data['hook'],
        body=slides_data['subtitle'],
        footer_badge='ISTANBUL HIGHLIGHTS · @istanbul.highlights',
    )
    _render_reel_text_frame(
        p2, f2,
        kicker=slides_data['story_label'],
        headline=item['title'],
        body=slides_data['story_text'],
        footer_badge='SAVE FOR YOUR 2026 TRIP ↓',
    )
    _render_reel_text_frame(
        p3, f3,
        kicker=slides_data['tip_label'],
        headline=slides_data.get('tip_heading', 'Plan Your Visit'),
        body=slides_data['tip_text'],
        footer_badge='FREE AUDIO GUIDE IN BIO · @istanbul.highlights',
    )
    _render_cta_slide(p1, f4, item, slides_data, size=(1080, 1920), badge='SAVE & FOLLOW')
    thumb.write_bytes(f1.read_bytes())
    return [f1, f2, f3, f4], thumb

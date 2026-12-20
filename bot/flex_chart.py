"""Balance line chart drawn inside a LINE Flex Message, so the chat does not have to download an image.

With an ImageMessage the viewer's own LINE app downloads the PNG from our URL.  LINE for Windows never
requested DormBot's PNGs (none of its requests show up in the ngrok log) and showed an empty picture, so the
chart is now part of the message itself.

Flex has no line element.  The plot is cut into narrow columns, and each column gets one box that covers the
height the line passes through there.  Side by side, the boxes look like a continuous line.
"""
import math
from datetime import datetime, timedelta

from linebot.v3.messaging import FlexContainer, FlexMessage

from common import config

COLUMNS = 84            # LINE limits a bubble to 30 KB of JSON; this stays around 20 KB
PLOT_HEIGHT = 190       # px
LINE_WIDTH = 3          # px
LINE, NO_DATA, INK, GREY, GRID, FRAME = '#2563EB', '#BFDBFE', '#111827', '#6B7280', '#E5E7EB', '#9CA3AF'

def _box(contents=(), layout='vertical', **style):
    return {'type': 'box', 'layout': layout, 'contents': list(contents), **style}

def _at(left, top, width, height, color):
    return _box(position='absolute', offsetStart=left, offsetTop=top, width=width, height=height, backgroundColor=color)

def _label(text, **style):
    return {'type': 'text', 'text': text, 'size': '10px', 'color': GREY, **style}

def _value_step(span):
    """Smallest 1/2/5 step that needs at most 8 grid lines."""
    power = 10 ** math.floor(math.log10(span / 8))
    return next(m * power for m in (1, 2, 5, 10) if span / (m * power) <= 8)

def _hour_ticks(start, end):
    hours = (end - start).total_seconds() / 3600
    step = next((h for h in (1, 2, 3, 6) if hours / h <= 8), 6)
    t = start.replace(hour=0, minute=0, second=0)
    while t <= end:
        if t >= start:
            yield t
        t += timedelta(hours=step)

def balance_chart(room, records, time_format):
    """FlexMessage with the balance curve.  records: [(timestamp string, balance), ...], oldest first."""
    points = [(datetime.strptime(t, time_format), float(b)) for t, b in records]
    if points[0][0] == points[-1][0]:       # no time span yet: start the line one update earlier
        points = [(points[0][0] - timedelta(minutes=config.METER_POLL_MINUTES), points[0][1])] + points
    start, end = points[0][0], points[-1][0]
    seconds = (end - start).total_seconds()
    low, high = min(b for _, b in points), max(b for _, b in points)
    span = max(high - low, 0.5)                 # do not blow tiny changes up to full height
    bottom = (low + high) / 2 - span * 0.55     # 5% margin above and below
    span *= 1.1

    def x_of(t):
        return (t - start).total_seconds() / seconds

    def y_of(balance):          # px from the top of the plot
        return (1 - (balance - bottom) / span) * (PLOT_HEIGHT - LINE_WIDTH)

    # line
    xy = [(x_of(t), y_of(b)) for t, b in points]
    gap = 2 * config.METER_POLL_MINUTES * 60 / seconds      # longer than this between records = no data
    columns, has_gap = [], False
    for c in range(COLUMNS):
        left, right = c / COLUMNS, (c + 1) / COLUMNS
        ys, missing = [], True
        for (x0, y0), (x1, y1) in zip(xy, xy[1:]):
            if x1 < left or x0 > right:
                continue
            for x in (max(x0, left), min(x1, right)):
                ys.append(y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y1)
            missing = missing and x1 - x0 > gap
        has_gap = has_gap or missing
        top = round(min(ys))
        columns.append(_at(f'{left * 100:.1f}%', f'{top}px', f'{100 / COLUMNS + 0.1:.1f}%',
                           f'{round(max(ys)) - top + LINE_WIDTH}px', NO_DATA if missing else LINE))

    # grid and axis labels
    step = _value_step(span)
    digits = max(0, -math.floor(math.log10(step) + 1e-9))
    grid, y_labels, x_labels = [], [], []
    for k in range(math.ceil(bottom / step), math.floor((bottom + span) / step) + 1):
        y = round(y_of(k * step) + LINE_WIDTH / 2)
        grid.append(_at('0px', f'{y}px', '100%', '1px', GRID))
        y_labels.append(_box([_label(f'{k * step:.{digits}f}', align='end')], position='absolute',
                             offsetTop=f'{max(y - 7, 0)}px', offsetStart='0px', width='30px'))
    for t in _hour_ticks(start, end):
        x = x_of(t) * 100
        grid.append(_at(f'{x:.1f}%', '0px', '1px', f'{PLOT_HEIGHT}px', GRID))
        if 5 <= x <= 95:    # a label at the very edge would run into its neighbour
            x_labels.append(_box([_label(f'{t:%H:%M}', align='center')], position='absolute', offsetTop='0px',
                                 offsetStart=f'{min(max(x - 7, 0), 86):.1f}%', width='14%'))

    period = f'{start:%m/%d %H:%M} – {end:%m/%d %H:%M}' + ('　淺色：這段沒有資料' if has_gap else '')
    body = _box([
        {'type': 'text', 'text': f'{room} 過去 24 小時餘額（元）', 'weight': 'bold', 'size': 'md', 'color': INK},
        _label(period, margin='xs', size='11px'),
        _box([_box(y_labels, width='36px', height=f'{PLOT_HEIGHT}px'),
              _box(grid + columns, flex=1, height=f'{PLOT_HEIGHT}px', borderWidth='1px', borderColor=FRAME)],
             layout='horizontal', margin='lg'),
        _box([_box(width='36px', height='16px'), _box(x_labels, flex=1, height='16px')],
             layout='horizontal', margin='sm'),
    ], paddingAll='16px')
    bubble = {'type': 'bubble', 'size': 'giga', 'body': body}
    return FlexMessage(altText=f'{room} 過去 24 小時餘額圖表', contents=FlexContainer.from_dict(bubble))

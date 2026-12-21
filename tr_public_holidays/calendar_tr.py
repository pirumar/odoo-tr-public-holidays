"""Turkish public holidays under Law No. 2429 (Ulusal Bayram ve Genel Tatiller Hakkında Kanun).

Half days start at 13:00: the eve of both religious feasts (arefe) and 28 October.
The first days of the feasts follow the calendar of Diyanet İşleri Başkanlığı.
"""
from collections import namedtuple
from datetime import date, time, timedelta

FIRST_YEAR, LAST_YEAR = 2025, 2032
# Diyanet has announced its calendar up to this year; later dates are calculated and may move by a day.
ANNOUNCED_UNTIL = 2027
HALF_DAY_START = time(13, 0)

RAMAZAN = {2025: (3, 30), 2026: (3, 20), 2027: (3, 9), 2028: (2, 26),
           2029: (2, 14), 2030: (2, 4), 2031: (1, 24), 2032: (1, 14)}
KURBAN = {2025: (6, 6), 2026: (5, 27), 2027: (5, 16), 2028: (5, 5),
          2029: (4, 24), 2030: (4, 13), 2031: (4, 2), 2032: (3, 22)}
FIXED = [
    (1, 1, 'Yılbaşı', "New Year's Day"),
    (4, 23, 'Ulusal Egemenlik ve Çocuk Bayramı', "National Sovereignty and Children's Day"),
    (5, 1, 'Emek ve Dayanışma Günü', 'Labour and Solidarity Day'),
    (5, 19, "Atatürk'ü Anma, Gençlik ve Spor Bayramı", 'Commemoration of Atatürk, Youth and Sports Day'),
    (7, 15, 'Demokrasi ve Millî Birlik Günü', 'Democracy and National Unity Day'),
    (8, 30, 'Zafer Bayramı', 'Victory Day'),
    (10, 29, 'Cumhuriyet Bayramı', 'Republic Day'),
]

Holiday = namedtuple('Holiday', 'day key name_tr name_en half tentative saturday')


def get_holidays(year):
    """Return one ``Holiday`` per day off of ``year``, sorted by day.

    Holidays sharing a day are merged and a full day wins over a half day. The Saturday that
    follows a holiday ending on a Friday (article 2/D of the law) is flagged ``saturday``.
    """
    if not FIRST_YEAR <= year <= LAST_YEAR:
        return []
    tentative = year > ANNOUNCED_UNTIL
    rows = [(date(year, m, d), f'{m:02}{d:02}', tr, en, False, False) for m, d, tr, en in FIXED]
    rows.append((date(year, 10, 28), '1028', 'Cumhuriyet Bayramı arefesi', 'Republic Day eve', True, False))
    for firsts, key, tr, en, length in (
        (RAMAZAN, 'ramazan', 'Ramazan Bayramı', 'Ramadan Feast', 3),
        (KURBAN, 'kurban', 'Kurban Bayramı', 'Sacrifice Feast', 4),
    ):
        first = date(year, *firsts[year])
        rows.append((first - timedelta(1), f'{key}-0', f'{tr} arefesi', f'{en} eve', True, tentative))
        rows += [(first + timedelta(i), f'{key}-{i + 1}', f'{tr} {i + 1}. gün', f'{en}, day {i + 1}', False, tentative)
                 for i in range(length)]

    days = {}
    for row in sorted(rows):
        days.setdefault(row[0], []).append(row)
    result = [
        Holiday(day, f'{year}:' + '+'.join(r[1] for r in same), ' / '.join(r[2] for r in same),
                ' / '.join(r[3] for r in same), all(r[4] for r in same), any(r[5] for r in same), False)
        for day, same in days.items()
    ]
    for holiday in list(result):
        saturday = holiday.day + timedelta(1)
        if holiday.day.weekday() == 4 and not holiday.half and saturday not in days:
            result.append(Holiday(saturday, f'{year}:sat-{saturday:%m%d}', 'Tatili izleyen cumartesi',
                                  'Saturday after a public holiday', False, holiday.tentative, True))
    return sorted(result)

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen


FIRST = date(2018, 1, 1)
LAST = date(2026, 11, 16)
ORIGINAL_FIRST = date(2025, 11, 16)
ASSETS = ('BTC', 'ETH')


def epoch(day: date) -> int:
    return int(datetime.combine(day, time.min, timezone.utc).timestamp())


def prepare(raw_directory: Path, output: Path, download: bool) -> None:
    output.mkdir(parents=True, exist_ok=True)
    metadata = {'source': 'Yahoo Finance chart API', 'timezone': 'UTC', 'symbols': {}}
    values = {}
    for asset, raw_file in zip(ASSETS, ('b-yahoo', 'e-yahoo'), strict=True):
        ticker = f'{asset}-USD'
        url = (
            f'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}'
            f'?period1={epoch(FIRST)}&period2={epoch(LAST)}&interval=1d'
        )
        if download:
            with urlopen(Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30) as response:
                raw = response.read()
        else:
            raw = (raw_directory / raw_file).read_bytes()
        result = json.loads(raw)['chart']['result'][0]
        assert result['meta']['symbol'] == ticker and result['meta']['currency'] == 'USD'
        closes = result['indicators']['quote'][0]['close']
        data = {}
        for stamp, value in zip(result['timestamp'], closes, strict=True):
            day = datetime.fromtimestamp(stamp, timezone.utc).date()
            if FIRST <= day <= LAST and value is not None:
                if day in data or not 0 < value < float('inf'):
                    raise ValueError(f'Invalid or duplicate close for {ticker} on {day}')
                data[day] = value
        values[asset] = data
        metadata['symbols'][ticker] = {'url': url, 'raw_sha256': hashlib.sha256(raw).hexdigest()}
    days = [FIRST + timedelta(days=i) for i in range((LAST - FIRST).days + 1)]
    if any(set(series) != set(days) for series in values.values()):
        raise ValueError('Daily coverage differs from expected UTC calendar')
    metadata['datasets'] = {}
    for name, subset in (
        ('yahoo_daily_btc_eth', days),
        ('yahoo_before_original', [day for day in days if day < ORIGINAL_FIRST]),
    ):
        path = output / f'{name}.csv'
        with path.open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file, lineterminator='\n')
            writer.writerow(('date', 'symbol', 'close', 'quote_currency'))
            for day in subset:
                for asset in ASSETS:
                    writer.writerow((day.isoformat(), asset, values[asset][day], 'USD'))
        metadata['datasets'][path.name] = {
            'start': subset[0].isoformat(), 'end': subset[-1].isoformat(),
            'paired_days': len(subset), 'missing_paired_days': 0,
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    (output / 'source.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Prepare Yahoo Finance daily BTC and ETH closes')
    parser.add_argument('output', type=Path)
    parser.add_argument('--raw-directory', type=Path)
    args = parser.parse_args()
    prepare(args.raw_directory, args.output, download=args.raw_directory is None)

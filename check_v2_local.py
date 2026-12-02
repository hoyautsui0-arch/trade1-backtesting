"""Run the extended-sample v2 checks on an already running local Hardhat node."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_python', type=Path, nargs='?',
                        default=Path(__file__).resolve().parent / 'python')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'runs/v2-check')
    parser.add_argument('--rpc', default='http://127.0.0.1:8545')
    args = parser.parse_args()
    sys.path.insert(0, str(args.project_python.resolve()))
    from anchor import connect, deploy_registry, register
    from audit_performance import audit
    from registry_v2 import digest, dump_json, read_bundle, verify

    runs = Path(__file__).resolve().parent / 'v2'
    w3 = connect(args.rpc)
    if w3.eth.chain_id != 31337:
        raise ValueError('This acceptance demonstration uses a local Hardhat chain')
    address = deploy_registry(w3)
    evidence = {'chain_id': w3.eth.chain_id, 'local_chain': True, 'registry': address, 'bundles': {}}

    def rejected(bundle: Path, expected: str) -> bool:
        try:
            verify(bundle, w3, address)
        except ValueError as error:
            if expected not in str(error):
                raise
            return True
        raise AssertionError(f'Expected rejection containing {expected!r}')

    for name in ('multi_strategy', 'long_history', 'before_original', 'multi_no_code'):
        bundle = runs / name
        _, hashes, _ = read_bundle(bundle, allow_hidden_code=False)
        tx_hash = register(w3, address, hashes)
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        checks = {'receipt_status': receipt.status, 'tx': tx_hash, 'registered': verify(bundle, w3, address)}
        assert receipt.status == 1
        evidence['bundles'][name] = checks
        if name == 'multi_no_code':
            assert checks['registered']['scope'] == 'no-code'
            continue
        public = runs / f'{name}_public'
        checks['public'] = verify(public, w3, address)
        assert checks['public']['scope'] == 'code-withheld'
        assert checks['public']['manifest_hash'] == checks['registered']['manifest_hash']
        targets = ['data/market.csv', 'params.json', 'trades.csv', 'equity_curve.csv']
        if (bundle / 'walk_forward_windows.json').exists():
            targets.append('walk_forward_windows.json')
        with TemporaryDirectory() as directory:
            probe = Path(directory) / 'probe'
            shutil.copytree(public, probe)
            for relative_path in targets:
                path = probe / relative_path
                original = path.read_bytes()
                path.write_bytes(original + b'\n')
                checks[f'changed_{relative_path}_rejected'] = rejected(probe, relative_path)
                path.write_bytes(original)
            missing = probe / 'metrics.json'
            missing_bytes = missing.read_bytes()
            missing.unlink()
            checks['missing_metrics_rejected'] = rejected(probe, 'metrics.json')
            missing.write_bytes(missing_bytes)
            target = targets[-1]
            path = probe / target
            path.write_bytes(path.read_bytes() + b'\n')
            manifest_path = probe / 'manifest.json'
            manifest = json.loads(manifest_path.read_bytes())
            manifest['files'][target] = digest(path.read_bytes())
            dump_json(manifest_path, manifest)
            checks['changed_file_with_rehashed_manifest_rejected'] = rejected(probe, 'Registry hash mismatch')

    args.output.mkdir(parents=True, exist_ok=False)
    registration = evidence['bundles']['multi_strategy']['registered']['registered_at_unix']
    first = datetime.fromtimestamp(registration, timezone.utc).date() + timedelta(days=1)
    nav = args.output / 'synthetic_nav.csv'
    with nav.open('w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(('date', 'strategy_nav', 'benchmark_nav'))
        for offset in range(15):
            writer.writerow((first + timedelta(days=offset), 100 - 2 * offset, 100))
    for name, strategy in (('multi_strategy', 'equal_mix'), ('long_history', 'rolling_ma')):
        report = audit(runs / f'{name}_public', w3, address, nav, strategy,
                       'Synthetic decline fixture', 'synthetic', 0.05)
        assert report['decay_signal'] and report['registration_precedes_forward_window']
        evidence['bundles'][name]['audit'] = {
            'decay_signal': report['decay_signal'],
            'excess_return_change': report['excess_return_change'],
        }
        dump_json(args.output / f'{name}_audit.json', report)
    dump_json(args.output / 'local_chain_evidence.json', evidence)
    print({name: checks['registered']['scope'] for name, checks in evidence['bundles'].items()})


if __name__ == '__main__':
    main()

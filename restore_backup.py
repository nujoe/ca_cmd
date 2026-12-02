"""Reassemble the encrypted exhibition backup from a Git checkout (Python 3)."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfileobj
import tempfile


def restore(manifest_path, output):
    spec = json.loads(manifest_path.read_text(encoding='utf-8'))
    whole = hashlib.sha256()
    with tempfile.TemporaryFile(dir=output.parent) as staging:
        for index, part in enumerate(spec['parts'], 1):
            expected_name = f'backup.age.part{index:03d}'
            if part['name'] != expected_name:
                raise ValueError(f'Unexpected part name at index {index}')
            h = hashlib.sha256()
            size = 0
            with (manifest_path.parent / expected_name).open('rb') as source:
                while block := source.read(1024 * 1024):
                    h.update(block)
                    whole.update(block)
                    size += len(block)
                    staging.write(block)
            if size != part['size'] or h.hexdigest() != part['sha256']:
                raise ValueError(f'Damaged part: {expected_name}')
        if staging.tell() != spec['size'] or whole.hexdigest() != spec['sha256']:
            raise ValueError('Full backup checksum mismatch')
        staging.seek(0)
        with output.open('xb') as dest:
            try:
                copyfileobj(staging, dest, 1024 * 1024)
            except BaseException:
                dest.close()
                output.unlink()
                raise
    print(f'Verified {len(spec["parts"])} parts: {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path, help='A new .age file')
    args = parser.parse_args()
    restore(args.manifest, args.output)

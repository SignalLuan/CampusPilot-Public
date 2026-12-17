"""CLI wrapper sharing the actual import inventory parser."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.importing.inventory import NoticeParser, inspect
if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('html', type=Path); p.add_argument('url'); p.add_argument('--root-id'); p.add_argument('--body-class'); p.add_argument('--block-plugin'); p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    args.output.write_text(json.dumps(inspect(args.html.read_text(encoding='utf-8-sig'), args.url, args.root_id, args.body_class, args.block_plugin), ensure_ascii=False, indent=2), encoding='utf-8')

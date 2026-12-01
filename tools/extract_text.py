"""Extract the game's localisation table (TextAsset "KORRIDOR Textual Content") to data/ - on the player's machine,
so the release does not carry the game's text. Read-only on the game files.
Usage: python -I extract_text.py <KORRIDOR_Data dir> <out.csv>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unity_assets as U  # noqa: E402

NAME = 'KORRIDOR Textual Content'


def main(data_dir, out_path):
    for fn in sorted(os.listdir(data_dir)):
        if not (fn.endswith('.assets') or fn.startswith('level')):
            continue
        try:
            f = U.SerializedFile(os.path.join(data_dir, fn))
        except Exception:
            continue
        for o in f.objects:
            if o['cid'] != 49:                         # TextAsset: m_Name, m_Script (the text)
                continue
            r = f.reader(o)
            try:
                if r.string() != NAME:
                    continue
                n = r.u('i')
                text = f.b[r.p:r.p + n]
            except Exception:
                continue
            with open(out_path, 'wb') as out:
                out.write(text)
            print('text: %d bytes from %s' % (len(text), fn))
            return
    raise SystemExit('TextAsset "%s" not found' % NAME)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])

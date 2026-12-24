import json
import sys
from common import ROOT, verify_views

def main():
    args = sys.argv[1:]
    if args not in ([], ['--uploads'], [str(ROOT)]):
        raise SystemExit('Unexpected source guard path or option')
    try:
        print(json.dumps(verify_views(uploads=args == ['--uploads'])))
    except Exception as exc:
        raise SystemExit('Photo share guard refused access: ' + str(exc))

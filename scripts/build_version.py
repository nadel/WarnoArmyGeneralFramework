"""Reserve the next test-build version for a campaign."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from warno_ag.build_version import reserve_next_build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign')
    args = parser.parse_args()
    print(reserve_next_build(args.campaign))


if __name__ == '__main__':
    main()

"""Local operator CLI; prints a new invite once, never writes plaintext to logs."""
import argparse
from pathlib import Path
from .service import AccountService


def main():
    parser=argparse.ArgumentParser(description='Issue a CampusPilot trial registration invite locally')
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--uses',type=int,default=1)
    parser.add_argument('--hours',type=int,default=24)
    args=parser.parse_args()
    print(AccountService(args.database).issue_invite(uses=args.uses,lifetime=args.hours*3600))


if __name__=='__main__':main()

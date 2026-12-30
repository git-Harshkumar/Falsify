#!/usr/bin/env python3
"""Generator with a syntax error: an unclosed parenthesis on purpose."""

import argparse


def main(
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    print("never gets here")


if __name__ == "__main__":
    main()

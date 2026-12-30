#!/usr/bin/env python3
"""Oracle: O(n^2), obviously correct. Counts each string, then walks arr in order."""
import sys

def main():
    toks = sys.stdin.read().split()
    n, k = int(toks[0]), int(toks[1])
    arr = toks[2:2 + n]
    seen = 0
    for i in range(n):
        if arr.count(arr[i]) == 1:
            seen += 1
            if seen == k:
                print(arr[i])
                return
    print("")

if __name__ == "__main__":
    main()

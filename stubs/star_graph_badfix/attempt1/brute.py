#!/usr/bin/env python3
"""Brute force for "Find Center of Star Graph": count the degree of every node and
return the only one connected to all the others."""

import sys


def main():
    data = [int(token) for token in sys.stdin.read().split()]
    n = data[0]
    degree = {}
    for index in range(1, len(data), 2):
        for label in (data[index], data[index + 1]):
            degree[label] = degree.get(label, 0) + 1
    for label, count in degree.items():
        if count == n - 1:
            print(label)
            return
    print(max(degree, key=degree.get))


main()

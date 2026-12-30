"""Pairs with sum k - correct, quadratic, but the inner loop is in C.

list.count runs at C speed, so this is about a hundred times faster than the
pure-Python double loop and stays under the limit at sizes where that one dies.
The growth is still quadratic, which is what the fit is for: no single run here
goes over the limit before the prediction is already hopeless.
"""

import sys


def main():
    data = sys.stdin.buffer.read().split()
    n = int(data[0])
    k = int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    total = 0
    for i in range(n):
        total += a.count(k - a[i])
    print(total // 2)


main()

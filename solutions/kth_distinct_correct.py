import sys

def main():
    toks = sys.stdin.read().split()
    n, k = int(toks[0]), int(toks[1])
    arr = toks[2:2 + n]
    from collections import Counter
    c = Counter(arr)
    seen = 0
    for w in arr:
        if c[w] == 1:
            seen += 1
            if seen == k:
                print(w)
                return
    print("")

main()

# Pairs with sum k

Given n integers a1 ... an and an integer k, count the pairs (i, j) such that
i < j and ai + aj = k.

## Input

    line 1: n k
    line 2: n integers

## Output

One integer: the number of such pairs.

## Constraints

    1 <= n <= 200000
    |ai| <= 2 * 10^9
    |k|  <= 4 * 10^9

## Samples

    input           output
    5 5
    1 2 3 4 5       2

    4 0
    -1 1 0 0        2

    1 7
    7               0

Note that a pair is a pair of indices, not of values: with -1 1 0 0 and k = 0,
both (-1, 1) and the two zeros count.

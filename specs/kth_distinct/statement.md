# 2053. Kth Distinct String in an Array

A distinct string is a string that is present only once in an array.

Given an array of strings arr, and an integer k, return the kth distinct string present in arr. If there are fewer than k distinct strings, return an empty string "".

Note that the strings are considered in the order in which they appear in the array.

## Input format (this harness)

Line 1: n k, where n is the number of strings and k is as described.
Line 2: n strings separated by single spaces.

## Output format

Print the kth distinct string, or an empty line if there are fewer than k distinct strings.

## Constraints

1 <= k <= arr.length <= 1000
1 <= arr[i].length <= 5
arr[i] consists of lowercase English letters.

// The duplicate bug from pair_sum_dups.py, in LeetCode's shape: sort, walk from
// both ends, and step both pointers the moment a pair matches.
#include <bits/stdc++.h>
using namespace std;

class Solution {
public:
    long long countPairs(vector<int>& a, long long k) {
        sort(a.begin(), a.end());
        long long i = 0, j = (long long)a.size() - 1, count = 0;
        while (i < j) {
            long long total = a[i] + a[j];
            if (total == k) { count++; i++; j--; }
            else if (total < k) i++;
            else j--;
        }
        return count;
    }
};

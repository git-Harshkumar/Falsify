// Two parameters of different kinds, and a k that does not fit in 32 bits:
// vector<int>& a and long long k, no main.
#include <bits/stdc++.h>
using namespace std;

class Solution {
public:
    long long countPairs(vector<int>& a, long long k) {
        unordered_map<long long,long long> counts;
        for (int value : a) counts[value]++;
        long long total = 0;
        for (auto& entry : counts) {
            long long partner = k - entry.first;
            auto found = counts.find(partner);
            if (found == counts.end()) continue;
            if (partner == entry.first) total += entry.second * (entry.second - 1) / 2;
            else if (partner > entry.first) total += entry.second * found->second;
        }
        return total;
    }
};

// LeetCode's shape for a matrix problem: one nested vector, no main. The sum of
// a row can pass 2^31, so the accumulator is long long.
class Solution {
public:
    vector<long long> rowSums(vector<vector<int>>& grid) {
        vector<long long> totals;
        for (const vector<int>& row : grid) {
            long long total = 0;
            for (int cell : row) total += cell;
            totals.push_back(total);
        }
        return totals;
    }
};

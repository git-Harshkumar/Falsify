// The same shape, and the bug this fixture exists for: the accumulator is an
// int, so a row of ten values near 10^9 wraps negative.
class Solution {
public:
    vector<long long> rowSums(vector<vector<int>>& grid) {
        vector<long long> totals;
        for (const vector<int>& row : grid) {
            int total = 0;
            for (int cell : row) total += cell;
            totals.push_back(total);
        }
        return totals;
    }
};

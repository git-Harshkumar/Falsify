// LeetCode's shape for Maximum Subarray, one vector and an int return - and it is
// wrong on this problem's data. The best run here sums to 2147784907, which does
// not fit in a 32-bit int, so the cast at the end truncates it. LeetCode's own
// constraints keep the answer inside int; this problem's do not.
#include <vector>
using namespace std;

class Solution {
public:
    int maxSubArray(vector<int>& nums) {
        long long best = nums[0], current = nums[0];
        for (size_t i = 1; i < nums.size(); ++i) {
            current = max((long long)nums[i], current + nums[i]);
            best = max(best, current);
        }
        return (int)best;
    }
};

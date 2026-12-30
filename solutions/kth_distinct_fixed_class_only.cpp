// The same problem, the same LeetCode shape, and the two bugs gone: the strings
// are visited in the order they appear in the array, and the k-th one is taken
// when it is found instead of being overwritten by every later pair.
class Solution {
public:
    string kthDistinct(vector<string>& arr, int k) {
        unordered_map<string,int> count;
        for (const string& word : arr) count[word]++;
        int seen = 0;
        for (const string& word : arr) {
            if (count[word] != 1) continue;
            if (++seen == k) return word;
        }
        return "";
    }
};

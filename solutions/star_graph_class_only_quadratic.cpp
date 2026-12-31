class Solution {
public:
    // Correct, and O(n^2): every node's degree is counted by scanning every edge,
    // with no early exit, so the work is n * (n - 1) comparisons.
    int findCenter(vector<vector<int>>& edges) {
        int n = (int)edges.size() + 1;
        int best = 1, bestDegree = 0;
        for (int node = 1; node <= n; ++node) {
            int degree = 0;
            for (auto& edge : edges) {
                if (edge[0] == node || edge[1] == node) ++degree;
            }
            if (degree > bestDegree) { bestDegree = degree; best = node; }
        }
        return best;
    }
};

class Solution {
public:
    // The centre is in the first edge, so take the larger of its two nodes.
    int findCenter(vector<vector<int>>& edges) {
        return max(edges[0][0], edges[0][1]);
    }
};

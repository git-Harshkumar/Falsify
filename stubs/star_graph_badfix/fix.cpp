```cpp
class Solution {
public:
    // Still takes the larger of the first edge's two nodes.
    int findCenter(vector<vector<int>>& edges) {
        return max(edges[0][0], edges[0][1]);
    }
};
```

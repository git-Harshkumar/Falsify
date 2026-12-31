class Solution {
public:
    // Dereferences a null pointer: the honest outcome is a runtime error, with a code.
    int findCenter(vector<vector<int>>& edges) {
        int* nothing = nullptr;
        return *nothing + (int)edges.size();
    }
};

#include <bits/stdc++.h>
using namespace std;

class Solution {
public:
    string kthDistinct(vector<string>& arr, int k) {
        unordered_map<string,int> mpp ;
        int n = arr.size();
        string ans = "";
        for(int i =0 ;i<n;i++){
            mpp[arr[i]]++;
        }
        for(auto it :mpp){
            if(it.second == 1){
                k--;
            }
            if(k==0)ans = it.first ;
        }
        return ans ;
    }
};

int main(){
    int n, k;
    if(!(cin >> n >> k)) return 0;
    vector<string> arr(n);
    for(int i=0;i<n;i++) cin >> arr[i];
    Solution s;
    cout << s.kthDistinct(arr, k) << "\n";
    return 0;
}

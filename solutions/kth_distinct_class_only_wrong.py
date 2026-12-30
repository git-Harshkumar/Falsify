from typing import List


class Solution:
    def kthDistinct(self, arr: List[str], k: int) -> str:
        # The C++ logic in Python: it walks a set instead of the array, so
        # "k-th distinct" is decided in hash order, exactly like unordered_map.
        counts = {}
        for word in arr:
            counts[word] = counts.get(word, 0) + 1
        answer = ""
        for word in set(arr):
            if counts[word] == 1:
                k -= 1
            if k == 0:
                answer = word
        return answer

from typing import List


class Solution:
    def kthDistinct(self, arr: List[str], k: int) -> str:
        counts = {}
        for word in arr:
            counts[word] = counts.get(word, 0) + 1
        seen = 0
        for word in arr:
            if counts[word] != 1:
                continue
            seen += 1
            if seen == k:
                return word
        return ""

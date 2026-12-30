from typing import List


class Solution:
    def distinctCounts(self, n: int, values: List[int]) -> int:
        return len(set(values))

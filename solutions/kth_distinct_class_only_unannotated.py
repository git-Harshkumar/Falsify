# The same submission without type annotations. The wrapper has to decide what
# the parameters are from the problem's input format, and it says in the report
# which convention it used.


class Solution:
    def kthDistinct(self, arr, k):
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

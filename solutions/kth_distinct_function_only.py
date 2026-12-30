# The plain-function form, which is what a student writes when the judge takes a
# function instead of a class. No class, no main, no stdin: just the answer.


def kth_distinct(arr, k):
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

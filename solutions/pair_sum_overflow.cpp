// Pairs with sum k - WRONG on large values.
// Everything else is right: it counts duplicates properly because it checks
// every pair. The bug is the accumulator - a_i + a_j past 2^31-1 is computed in
// an int, wraps negative, and the equality test silently fails.
#include <cstdio>
#include <vector>

int main() {
    long long n = 0, k = 0;
    if (std::scanf("%lld %lld", &n, &k) != 2) return 0;
    std::vector<long long> a(n);
    for (long long i = 0; i < n; ++i) std::scanf("%lld", &a[i]);

    long long answer = 0;
    for (long long i = 0; i < n; ++i) {
        for (long long j = i + 1; j < n; ++j) {
            int total = static_cast<int>(a[i] + a[j]);   // BUG: 32-bit accumulator
            if (total == k) ++answer;
        }
    }
    std::printf("%lld\n", answer);
    return 0;
}

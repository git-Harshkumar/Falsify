# 1791. Find Center of Star Graph

You are given an undirected star graph consisting of `n` nodes labeled from `1` to `n`.
A star graph is a graph where there is one center node and exactly `n - 1` edges that
connect the center node with every other node.

You are given a 2D integer array `edges` where `edges[i] = [u_i, v_i]` indicates that
there is an edge between the nodes `u_i` and `v_i`. Return the center of the given star
graph.

## Input format

The first line holds `n`, the number of nodes. Each of the next `n - 1` lines holds two
integers `u` and `v`, an edge between node `u` and node `v`.

## Output format

One integer: the label of the center node.

## Constraints

- `3 <= n <= 100000`
- `1 <= u_i, v_i <= n`
- `edges.length == n - 1`
- The given edges form a star graph.

from itertools import combinations

from passive_scope import count_subtrees


def test_counts_match_exhaustive_connected_subsets_on_tree():
    graph = {0: [1, 2, 99], 1: [0, 3, 4], 2: [0, 5], 3: [1], 4: [1], 5: [2], 6: []}
    for budget in range(7):
        _, counts = count_subtrees(graph, 0, budget)
        expected = 0
        for chosen in combinations(range(1, 7), budget):
            reached = {0}
            for _ in chosen:
                reached.update({x for x in chosen if reached.intersection(graph[x])})
            expected += len(reached) == budget + 1
        assert counts[-1] == expected


def test_diamond_counts_only_spanning_tree_paths_and_never_duplicates():
    # Either parent reaches 3. BFS chooses 1, dropping the set {0,2,3}.
    graph = {0: [1, 2], 1: [0, 3], 2: [0, 3], 3: [1, 2]}
    assert count_subtrees(graph, 0, 3) == (3, [1, 2, 2, 1])

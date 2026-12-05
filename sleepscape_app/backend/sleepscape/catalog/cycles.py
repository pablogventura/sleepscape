"""Cycle detection for composite sources."""


def find_cycle(edges: dict[str, list[str]]) -> list[str] | None:
    """Return one cycle as a list of ids, or None.

    `edges` maps a source id to the ids it contains. Missing nodes are leaves.
    """
    white, gray, black = 0, 1, 2
    color: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        color[node] = gray
        stack.append(node)
        for child in edges.get(node, []):
            state = color.get(child, white)
            if state == gray:
                cycle = stack[stack.index(child) :] + [child]
                return cycle
            if state == white:
                found = visit(child)
                if found:
                    return found
        stack.pop()
        color[node] = black
        return None

    for node in list(edges):
        if color.get(node, white) == white:
            found = visit(node)
            if found:
                return found
    return None

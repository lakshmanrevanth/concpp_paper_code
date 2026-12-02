"""Shelf-aisle workspace for the TurtleBot 4 runs: a crop of the paper's benchmark map.

Source: warehouse-20-40-10-2-2 (164 x 340 cells) from the MAPF benchmark set
(Stern et al., SoCS 2019, movingai.com/benchmarks/mapf), workspace W7 in Table I of
Mitra & Saha "Online Concurrent Multi-Robot Coverage Path Planning", one of the four
workspaces the paper covers with TurtleBots.

Crop: map rows 3..14, columns 56..67 (0-based, row 0 = first map line). It holds only
the shelf pattern of the map: shelves 2 cells deep (two racks back to back), aisles 2
cells wide, a 2-cell cross aisle splitting every shelf. 'T' = shelf, '.' = free.
Rows are listed top (north) to bottom (south); cell (x, y) has y = 0 at the bottom.
"""

WAREHOUSE_CROP = [
    'TTTTT..TTTTT',
    'TTTTT..TTTTT',
    '............',
    '............',
    'TTTTT..TTTTT',
    'TTTTT..TTTTT',
    '............',
    '............',
    'TTTTT..TTTTT',
    'TTTTT..TTTTT',
    '............',
    '............',
]
CROP_SOURCE = {'map': 'warehouse-20-40-10-2-2', 'rows': [3, 14], 'cols': [56, 67]}


def layout_cells(rows):
    """'T' cells of a top-to-bottom row list -> sorted (x, y) with y = 0 at the bottom."""
    h = len(rows)
    return sorted((x, h - 1 - r) for r, line in enumerate(rows) for x, ch in enumerate(line) if ch == 'T')


def shelf_boxes(cells):
    """Merge obstacle cells into rectangles (x0, y0, x1, y1), inclusive cell ranges:
    horizontal runs first, then runs with the same extent in consecutive rows. One
    Gazebo box per rectangle looks like a rack instead of a row of separate crates."""
    cells = set(cells)
    runs = []
    for y in sorted({c[1] for c in cells}):
        xs = sorted(x for x, yy in cells if yy == y)
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            runs.append((start, y, prev))
            if x is not None:
                start = prev = x
    boxes = []
    for x0, y, x1 in runs:
        for k, (bx0, by0, bx1, by1) in enumerate(boxes):
            if (bx0, bx1) == (x0, x1) and by1 == y - 1:
                boxes[k] = (bx0, by0, bx1, y)
                break
        else:
            boxes.append((x0, y, x1, y))
    return boxes


def free_connected(grid, obstacles):
    """True when all free cells form one 4-connected region (the paper assumes it)."""
    obst = set(obstacles)
    free = [(x, y) for x in range(grid) for y in range(grid) if (x, y) not in obst]
    if not free:
        return False
    seen, todo = {free[0]}, [free[0]]
    while todo:
        x, y = todo.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= n[0] < grid and 0 <= n[1] < grid and n not in obst and n not in seen:
                seen.add(n)
                todo.append(n)
    return len(seen) == len(free)

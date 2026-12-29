import os
import time
import random
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.spinner import Spinner
from kivy.uix.widget import Widget
from kivy.uix.popup import Popup
from kivy.uix.gridlayout import GridLayout
from kivy.graphics import Color, Rectangle, Line
from kivy.core.text import Label as CoreLabel
from kivy.metrics import dp

Window.clearcolor = (0.93, 0.95, 0.98, 1)


class SearchBudgetExceeded(Exception):
    pass


# ==================== АВТОПОДБОР ШРИФТА ДЛЯ КНОПОК ====================

def _fit_button_font(btn, max_fs=14, min_fs=7):
    if not btn.text or btn.width <= 0 or btn.height <= 0:
        return
    w = max(1, btn.width - dp(6))
    h = max(1, btn.height - dp(4))
    fs_w = w / (len(btn.text) * 0.56)
    fs_h = h * 0.62
    fs = min(max_fs, fs_w, fs_h)
    btn.font_size = dp(max(min_fs, fs))


class FitButton(Button):
    def __init__(self, max_fs=14, min_fs=7, **kwargs):
        self._max_fs = max_fs
        self._min_fs = min_fs
        super().__init__(**kwargs)
        self.bind(size=lambda *a: _fit_button_font(self, max_fs, min_fs),
                  text=lambda *a: _fit_button_font(self, max_fs, min_fs))
        Clock.schedule_once(lambda dt: _fit_button_font(self, max_fs, min_fs), 0)


class FitToggleButton(ToggleButton):
    def __init__(self, max_fs=14, min_fs=7, **kwargs):
        self._max_fs = max_fs
        self._min_fs = min_fs
        super().__init__(**kwargs)
        self.bind(size=lambda *a: _fit_button_font(self, max_fs, min_fs),
                  text=lambda *a: _fit_button_font(self, max_fs, min_fs))
        Clock.schedule_once(lambda dt: _fit_button_font(self, max_fs, min_fs), 0)


# ==================== ЛОГИКА ГЕНЕРАЦИИ ====================

def neighbors(n, r, c):
    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nr, nc = r + dr, c + dc
        if 0 <= nr < n and 0 <= nc < n:
            yield nr, nc


def random_latin(n, rng):
    base = [[(r + c) % n + 1 for c in range(n)] for r in range(n)]
    rows = list(range(n))
    cols = list(range(n))
    sym = list(range(1, n + 1))
    rng.shuffle(rows)
    rng.shuffle(cols)
    rng.shuffle(sym)
    return [[sym[base[rows[r]][cols[c]] - 1] for c in range(n)] for r in range(n)]


def build_cages(n, sol, rng, max_cage_size, size_weights):
    owner = [[-1] * n for _ in range(n)]
    cages = []
    size_list = [s for s in size_weights if s <= max_cage_size]
    weight_list = [size_weights[s] for s in size_list]
    if not size_list:
        size_list = [2]
        weight_list = [1]

    def count_free_neighbors(r, c):
        return sum(1 for nr, nc in neighbors(n, r, c) if owner[nr][nc] == -1)

    cells = [(r, c) for r in range(n) for c in range(n)]
    rng.shuffle(cells)
    cells.sort(key=lambda rc: count_free_neighbors(*rc))

    for r, c in cells:
        if owner[r][c] != -1:
            continue
        desired = rng.choices(size_list, weights=weight_list, k=1)[0]
        cid = len(cages)
        cage = [(r, c)]
        owner[r][c] = cid
        used = {sol[r][c]}

        while len(cage) < desired:
            frontier = []
            for rr, cc in cage:
                for nr, nc in neighbors(n, rr, cc):
                    if owner[nr][nc] == -1 and sol[nr][nc] not in used:
                        frontier.append((nr, nc))
            if not frontier:
                break
            best_score = None
            best_cell = None
            for nr, nc in frontier:
                score = count_free_neighbors(nr, nc) * 1000 + rng.random() * 999
                if best_score is None or score < best_score:
                    best_score = score
                    best_cell = (nr, nc)
            nr, nc = best_cell
            owner[nr][nc] = cid
            cage.append((nr, nc))
            used.add(sol[nr][nc])
        cages.append(cage)
    return cages


def merge_singles(n, cages, sol, max_cage_size):
    cages = [list(cg) for cg in cages if cg]
    if not any(len(cg) == 1 for cg in cages):
        return cages
    owner = {}
    for cid, cg in enumerate(cages):
        for cell in cg:
            owner[cell] = cid

    changed = True
    while changed:
        changed = False
        for cid in range(len(cages)):
            if len(cages[cid]) != 1:
                continue
            r, c = cages[cid][0]
            d = sol[r][c]
            candidates = []
            for nr, nc in neighbors(n, r, c):
                other = owner.get((nr, nc))
                if other is None or other == cid or not cages[other]:
                    continue
                if len(cages[other]) + 1 > max_cage_size:
                    continue
                if any(sol[rr][cc] == d for rr, cc in cages[other]):
                    continue
                candidates.append((len(cages[other]), other))
            if not candidates:
                continue
            candidates.sort()
            _, other = candidates[0]
            cages[other].append((r, c))
            owner[(r, c)] = other
            cages[cid] = []
            changed = True
    return [cg for cg in cages if cg]


def choose_op(cells, sol, allowed_ops, rng):
    vals = [sol[r][c] for r, c in cells]
    if len(vals) == 1:
        return "=", vals[0]
    if len(vals) == 2:
        a, b = vals
        options = []
        if "*" in allowed_ops:
            options.extend([("*", a * b)] * 4)
        if "+" in allowed_ops:
            options.extend([("+", a + b)] * 3)
        if a != b:
            if "-" in allowed_ops:
                options.append(("-", abs(a - b)))
            if "/" in allowed_ops and max(a, b) % min(a, b) == 0:
                options.append(("/", max(a, b) // min(a, b)))
        if not options:
            options = [("+", a + b)]
        return rng.choice(options)
    options = []
    if "+" in allowed_ops:
        options.append(("+", sum(vals)))
    if "*" in allowed_ops:
        p = 1
        for v in vals:
            p *= v
        options.append(("*", p))
    if not options:
        options = [("+", sum(vals))]
    return rng.choice(options)


def count_solutions(puzzle, n, limit=2, node_budget=None):
    cell_cage = [[-1] * n for _ in range(n)]
    for cid, cg in enumerate(puzzle):
        for r, c in cg["cells"]:
            cell_cage[r][c] = cid

    FULL = (1 << n) - 1

    def bit(d):
        return 1 << (d - 1)

    row_mask = [0] * n
    col_mask = [0] * n
    cage_mask = [0] * len(puzzle)
    cage_vals = [[] for _ in puzzle]
    assigned = [[0] * n for _ in range(n)]
    nodes = 0

    def cage_ok(cid):
        cg = puzzle[cid]
        vals = cage_vals[cid]
        k = len(vals)
        size = len(cg["cells"])
        op = cg["op"]
        target = cg["target"]
        if k == 0:
            return True
        if op == "=":
            return k == 1 and vals[0] == target
        if k == size:
            if op == "+":
                return sum(vals) == target
            if op == "*":
                p = 1
                for v in vals:
                    p *= v
                return p == target
            if op == "-":
                return len(vals) == 2 and abs(vals[0] - vals[1]) == target
            if op == "/":
                if len(vals) != 2:
                    return False
                a, b = vals
                hi, lo = max(a, b), min(a, b)
                return lo != 0 and hi % lo == 0 and hi // lo == target
            return False
        if op == "+":
            s = sum(vals)
            rem = size - k
            return s + rem * 1 <= target <= s + rem * n
        if op == "*":
            p = 1
            for v in vals:
                p *= v
            if target % p != 0:
                return False
            rem = size - k
            if rem == 1:
                q = target // p
                return 1 <= q <= n
            return p <= target <= p * (n ** rem)
        if op == "-":
            if k == 1:
                v = vals[0]
                return (1 <= v - target <= n) or (1 <= v + target <= n)
            return True
        if op == "/":
            if k == 1:
                v = vals[0]
                t = target
                return (v % t == 0 and 1 <= v // t <= n) or (1 <= v * t <= n)
            return True
        return True

    def can_assign(r, c, d):
        cid = cell_cage[r][c]
        b = bit(d)
        if row_mask[r] & b or col_mask[c] & b or cage_mask[cid] & b:
            return False
        cage_vals[cid].append(d)
        ok = cage_ok(cid)
        cage_vals[cid].pop()
        return ok

    def dfs():
        nonlocal nodes
        nodes += 1
        if node_budget is not None and nodes > node_budget:
            raise SearchBudgetExceeded(nodes)

        best = None
        best_bits = 0
        best_count = 10
        for r in range(n):
            for c in range(n):
                if assigned[r][c]:
                    continue
                cid = cell_cage[r][c]
                used = row_mask[r] | col_mask[c] | cage_mask[cid]
                avail = FULL & ~used
                filtered = 0
                x = avail
                while x:
                    b = x & -x
                    x -= b
                    d = b.bit_length()
                    if can_assign(r, c, d):
                        filtered |= b
                cnt = filtered.bit_count()
                if cnt == 0:
                    return 0
                if cnt < best_count:
                    best = (r, c)
                    best_bits = filtered
                    best_count = cnt
                    if cnt == 1:
                        break
            if best_count == 1:
                break

        if best is None:
            return 1

        r, c = best
        cid = cell_cage[r][c]
        total = 0
        x = best_bits
        while x:
            b = x & -x
            x -= b
            d = b.bit_length()

            assigned[r][c] = d
            row_mask[r] |= b
            col_mask[c] |= b
            cage_mask[cid] |= b
            cage_vals[cid].append(d)

            total += dfs()

            cage_vals[cid].pop()
            cage_mask[cid] ^= b
            row_mask[r] ^= b
            col_mask[c] ^= b
            assigned[r][c] = 0

            if total >= limit:
                return total
        return total

    return dfs(), nodes


DIFFICULTY = {
    "easy":   {"min_nodes": 0,   "max_singles": 4},
    "medium": {"min_nodes": 50,  "max_singles": 2},
    "hard":   {"min_nodes": 150, "max_singles": 1},
    "expert": {"min_nodes": 300, "max_singles": 0},
}

SIZE_WEIGHTS = {
    2: {2: 1},
    3: {2: 5, 3: 3},
    4: {2: 4, 3: 4, 4: 2},
    5: {2: 3, 3: 3, 4: 3, 5: 2},
    6: {2: 2, 3: 3, 4: 3, 5: 2, 6: 1},
}


def generate_puzzle(n, max_cage_size, allowed_ops, difficulty,
                    seed=None, max_tries=15, node_budget=8000,
                    phase_time_limit=6.0, progress_cb=None):
    if not allowed_ops:
        allowed_ops = {"+", "-", "*", "/"}
    allowed_ops = set(allowed_ops)
    if not (allowed_ops & {"+", "*"}):
        max_cage_size = 2
    max_cage_size = max(2, min(max_cage_size, n))
    dp_cfg = DIFFICULTY.get(difficulty, DIFFICULTY["medium"])
    rng = random.Random(seed)
    best = None

    ladder = [
        (max_cage_size, dp_cfg["max_singles"], dp_cfg["min_nodes"]),
        (max_cage_size, dp_cfg["max_singles"] + 2, dp_cfg["min_nodes"] // 4),
        (max_cage_size, dp_cfg["max_singles"] + 4, 0),
    ]
    if max_cage_size > 3:
        ladder.append((3, dp_cfg["max_singles"] + 3, 0))
    ladder.append((2, max(dp_cfg["max_singles"], 1 if n % 2 else 0) + 2, 0))

    for phase, (mc, ms, mn) in enumerate(ladder):
        if n % 2 == 1 and mc == 2 and ms == 0:
            ms = 1
        size_weights = SIZE_WEIGHTS.get(mc, SIZE_WEIGHTS[6])
        phase_start = time.time()
        phase_best = None
        reason = "попытки кончились"

        for attempt in range(1, max_tries + 1):
            if time.time() - phase_start > phase_time_limit:
                reason = "лимит времени"
                break
            if progress_cb:
                progress_cb(
                    f"Фаза {phase + 1}/{len(ladder)} (клетка<={mc}, одиночек<={ms}), "
                    f"попытка {attempt}/{max_tries}"
                )
            sol = random_latin(n, rng)
            cages = build_cages(n, sol, rng, mc, size_weights)
            cages = merge_singles(n, cages, sol, mc)
            singles = sum(1 for c in cages if len(c) == 1)
            if singles > ms:
                continue
            puzzle = []
            for cage in cages:
                op, target = choose_op(cage, sol, allowed_ops, rng)
                puzzle.append({"cells": list(cage), "op": op, "target": target})
            try:
                cnt, nodes = count_solutions(puzzle, n, limit=2, node_budget=node_budget)
            except SearchBudgetExceeded:
                continue
            if cnt != 1:
                continue
            if phase_best is None or nodes > phase_best[0]:
                phase_best = (nodes, sol, puzzle)
            if best is None or nodes > best[0]:
                best = (nodes, sol, puzzle)
            if nodes >= mn:
                if progress_cb:
                    progress_cb(
                        f"Готово: фаза {phase + 1}, попытка {attempt}, узлов={nodes}"
                    )
                return sol, puzzle, nodes
        if phase_best is not None and progress_cb:
            progress_cb(
                f"Фаза {phase + 1}: лучший узлов={phase_best[0]} ({reason})"
            )

    if best is not None:
        if progress_cb:
            progress_cb(f"Fallback: узлов={best[0]}")
        return best[1], best[2], best[0]

    raise RuntimeError(
        f"Не удалось сгенерировать {n}x{n} с такими параметрами. "
        f"Попробуйте другой размер, сложность или набор действий."
    )


# ==================== ПОМОЩНИКИ ====================

def build_owner(puzzle, n):
    owner = [[-1] * n for _ in range(n)]
    for cid, cg in enumerate(puzzle):
        for r, c in cg["cells"]:
            owner[r][c] = cid
    return owner


def build_labels(puzzle):
    labels = {}
    for cg in puzzle:
        first = min(cg["cells"], key=lambda rc: (rc[0], rc[1]))
        if cg["op"] == "=":
            labels[first] = str(cg["target"])
        else:
            labels[first] = f"{cg['target']}{cg['op']}"
    return labels


def puzzle_to_html(puzzle, n, solution=None, show_solution=False):
    owner = build_owner(puzzle, n)
    labels = build_labels(puzzle)
    cell_mm = 16
    cells_html = []
    for r in range(n):
        for c in range(n):
            classes = ["cell"]
            cid = owner[r][c]
            if c == n - 1 or owner[r][c + 1] != cid:
                classes.append("tr")
            if r == n - 1 or owner[r + 1][c] != cid:
                classes.append("tb")
            if c == 0 or owner[r][c - 1] != cid:
                classes.append("tl")
            if r == 0 or owner[r - 1][c] != cid:
                classes.append("tt")
            inner = ""
            lab = labels.get((r, c), "")
            if lab:
                inner += f'<span class="op">{lab}</span>'
            if show_solution and solution:
                inner += f'<span class="num">{solution[r][c]}</span>'
            cells_html.append(f'<div class="{" ".join(classes)}">{inner}</div>')

    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>KenKen {n}x{n}</title>
<style>
  @page {{ size: A4 portrait; margin: 15mm; }}
  body {{ font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
         margin: 0; padding: 10mm; }}
  h1 {{ text-align: center; margin: 0 0 8mm; font-size: 20pt; }}
  .grid {{ display: grid; grid-template-columns: repeat({n}, {cell_mm}mm);
           width: fit-content; margin: 0 auto;
           border: 2.5pt solid #000; background: #fff; }}
  .cell {{ width: {cell_mm}mm; height: {cell_mm}mm; box-sizing: border-box;
           position: relative; border: 0.5pt solid #bbb;
           display: flex; align-items: center; justify-content: center; }}
  .tr {{ border-right: 2pt solid #000; }}
  .tb {{ border-bottom: 2pt solid #000; }}
  .tl {{ border-left: 2pt solid #000; }}
  .tt {{ border-top: 2pt solid #000; }}
  .op {{ position: absolute; top: 1mm; left: 1mm;
         font-size: 8pt; font-weight: 600; color: #222; }}
  .num {{ font-size: 16pt; color: #114488; }}
  .no-print {{ text-align: center; margin-top: 10mm; }}
  @media print {{ body {{ padding: 0; }} .num {{ color: #000; }} .no-print {{ display: none; }} }}
</style></head>
<body>
  <h1>KenKen {n}x{n}</h1>
  <div class="grid">{"".join(cells_html)}</div>
  <div class="no-print">
    <button onclick="window.print()" style="font-size:16pt; padding:8px 24px;">Печать / Сохранить PDF</button>
  </div>
</body></html>"""


def get_save_dir():
    candidates = []
    try:
        from android.storage import primary_external_storage_path
        candidates.append(os.path.join(primary_external_storage_path(), 'Download'))
    except Exception:
        pass
    try:
        from jnius import autoclass
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        context = PythonActivity.mActivity
        ext = context.getExternalFilesDir(None)
        if ext is not None:
            candidates.append(ext.getAbsolutePath())
    except Exception:
        pass
    candidates.append(os.getcwd())
    for d in candidates:
        try:
            os.makedirs(d, exist_ok=True)
            test = os.path.join(d, '.write_test')
            with open(test, 'w') as f:
                f.write('x')
            os.remove(test)
            return d
        except Exception:
            continue
    return os.getcwd()


def cage_op_ok(op, target, vals):
    if op == '=':
        return len(vals) == 1 and vals[0] == target
    if op == '+':
        return sum(vals) == target
    if op == '*':
        p = 1
        for v in vals:
            p *= v
        return p == target
    if op == '-':
        return len(vals) == 2 and abs(vals[0] - vals[1]) == target
    if op == '/':
        if len(vals) != 2:
            return False
        hi, lo = max(vals), min(vals)
        return lo != 0 and hi % lo == 0 and hi // lo == target
    return False


def compute_errors(n, puzzle, user_grid, solution):
    errors = set()
    for r in range(n):
        vals = [user_grid[r][c] for c in range(n) if user_grid[r][c] != 0]
        counts = {}
        for v in vals:
            counts[v] = counts.get(v, 0) + 1
        for v, cnt in counts.items():
            if cnt > 1:
                for c in range(n):
                    if user_grid[r][c] == v:
                        errors.add((r, c))

    for c in range(n):
        vals = [user_grid[r][c] for r in range(n) if user_grid[r][c] != 0]
        counts = {}
        for v in vals:
            counts[v] = counts.get(v, 0) + 1
        for v, cnt in counts.items():
            if cnt > 1:
                for r in range(n):
                    if user_grid[r][c] == v:
                        errors.add((r, c))

    for cg in puzzle:
        cells = cg['cells']
        vals = [user_grid[r][c] for r, c in cells]
        counts = {}
        for v in vals:
            if v != 0:
                counts[v] = counts.get(v, 0) + 1
        for v, cnt in counts.items():
            if cnt > 1:
                for r, c in cells:
                    if user_grid[r][c] == v:
                        errors.add((r, c))
        if all(v != 0 for v in vals):
            if not cage_op_ok(cg['op'], cg['target'], vals):
                for r, c in cells:
                    errors.add((r, c))

    all_filled = all(user_grid[r][c] != 0 for r in range(n) for c in range(n))
    solved = all_filled and user_grid == solution
    if solved:
        errors.clear()
    return errors, all_filled, solved


# ==================== ВИДЖЕТ ПОЛЯ ====================

class KenKenWidget(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.puzzle = None
        self.solution = None
        self.n = 9
        self.show_solution = False
        self.selected = None
        self.error_cells = set()
        self.solved = False
        self.user_grid = []
        self._text_cache = {}
        self.bind(size=self._on_size, pos=self._on_size)

    def _on_size(self, *args):
        self.redraw()

    def set_data(self, puzzle, solution, n):
        self.puzzle = puzzle
        self.solution = solution
        self.n = n
        self.user_grid = [[0] * n for _ in range(n)]
        self.selected = None
        self.error_cells = set()
        self.solved = False
        self._text_cache = {}
        self.redraw()

    def _get_texture(self, text, font_size):
        key = (str(text), int(font_size))
        if key not in self._text_cache:
            lbl = CoreLabel(text=str(text), font_size=font_size)
            lbl.refresh()
            self._text_cache[key] = lbl.texture
        return self._text_cache[key]

    def _draw_text(self, text, x, y, font_size, color=(0, 0, 0, 1), anchor='bl'):
        if text is None or str(text) == '':
            return
        tex = self._get_texture(text, font_size)
        if tex is None:
            return
        if anchor == 'center':
            x -= tex.width / 2
            y -= tex.height / 2
        elif anchor == 'tl':
            y -= tex.height
        Color(*color)
        Rectangle(texture=tex, pos=(x, y), size=tex.size)

    def _cell_geometry(self):
        if not self.puzzle or self.width <= 0 or self.height <= 0:
            return None
        n = self.n
        pad = dp(8)
        avail = min(self.width, self.height) - 2 * pad
        if avail <= 0:
            return None
        cell = avail / n
        x0 = (self.width - cell * n) / 2
        y0 = (self.height - cell * n) / 2
        return x0, y0, cell

    def on_touch_down(self, touch):
        if not self.puzzle or not self.user_grid:
            return super().on_touch_down(touch)
        if self.show_solution:
            return super().on_touch_down(touch)
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        geom = self._cell_geometry()
        if geom is None:
            return super().on_touch_down(touch)
        x0, y0, cell = geom
        n = self.n
        if touch.x < x0 or touch.x >= x0 + n * cell or touch.y < y0 or touch.y >= y0 + n * cell:
            return super().on_touch_down(touch)
        c = int((touch.x - x0) / cell)
        r = n - 1 - int((touch.y - y0) / cell)
        if 0 <= r < n and 0 <= c < n:
            self.selected = (r, c)
            self.redraw()
            return True
        return super().on_touch_down(touch)

    def redraw(self):
        self.canvas.clear()
        Color(1, 1, 1, 1)
        Rectangle(pos=(0, 0), size=self.size)

        if not self.puzzle:
            self._draw_text('Нажмите «Сгенерировать»',
                            self.width / 2, self.height / 2,
                            dp(16), (0.5, 0.5, 0.5, 1), 'center')
            return

        geom = self._cell_geometry()
        if geom is None:
            return
        x0, y0, cell = geom
        n = self.n
        owner = build_owner(self.puzzle, n)
        labels = build_labels(self.puzzle)

        Color(0.85, 0.85, 0.85, 1)
        for i in range(n + 1):
            x = x0 + i * cell
            Line(points=[x, y0, x, y0 + n * cell], width=max(1, cell * 0.01))
            y = y0 + i * cell
            Line(points=[x0, y, x0 + n * cell, y], width=max(1, cell * 0.01))

        Color(0, 0, 0, 1)
        w_thick = max(dp(2), cell * 0.05)
        for r in range(n):
            for c in range(n):
                cid = owner[r][c]
                x1 = x0 + c * cell
                y1 = y0 + (n - 1 - r) * cell
                x2 = x1 + cell
                y2 = y1 + cell
                if c == n - 1 or owner[r][c + 1] != cid:
                    Line(points=[x2, y1, x2, y2], width=w_thick)
                if r == n - 1 or owner[r + 1][c] != cid:
                    Line(points=[x1, y1, x2, y1], width=w_thick)
                if c == 0 or owner[r][c - 1] != cid:
                    Line(points=[x1, y1, x1, y2], width=w_thick)
                if r == 0 or owner[r - 1][c] != cid:
                    Line(points=[x1, y2, x2, y2], width=w_thick)

        if not self.show_solution and self.error_cells:
            Color(1, 0, 0, 0.2)
            for (r, c) in self.error_cells:
                x1 = x0 + c * cell
                y1 = y0 + (n - 1 - r) * cell
                Rectangle(pos=(x1, y1), size=(cell, cell))

        fs_op = max(dp(8), cell * 0.18)
        for (r, c), label in labels.items():
            x1 = x0 + c * cell
            y2 = y0 + (n - 1 - r) * cell + cell
            self._draw_text(label, x1 + dp(2), y2 - dp(1), fs_op,
                            (0.1, 0.1, 0.1, 1), 'tl')

        fs_num = max(dp(14), cell * 0.45)
        if self.show_solution and self.solution:
            for r in range(n):
                for c in range(n):
                    x1 = x0 + c * cell
                    y1 = y0 + (n - 1 - r) * cell
                    self._draw_text(str(self.solution[r][c]),
                                    x1 + cell / 2, y1 + cell / 2,
                                    fs_num, (0.07, 0.27, 0.53, 1), 'center')
        elif self.user_grid:
            for r in range(n):
                for c in range(n):
                    d = self.user_grid[r][c]
                    if d == 0:
                        continue
                    color = (0.8, 0.1, 0.1, 1) if (r, c) in self.error_cells else (0.1, 0.1, 0.1, 1)
                    x1 = x0 + c * cell
                    y1 = y0 + (n - 1 - r) * cell
                    self._draw_text(str(d), x1 + cell / 2, y1 + cell / 2,
                                    fs_num, color, 'center')

        if not self.show_solution and self.selected:
            r, c = self.selected
            x1 = x0 + c * cell
            y1 = y0 + (n - 1 - r) * cell
            Color(1, 0.75, 0, 1)
            Line(rectangle=(x1, y1, cell, cell), width=max(dp(2), cell * 0.05))


# ==================== ПРИЛОЖЕНИЕ ====================

class KenKenApp(App):
    def build(self):
        self.title = 'KenKen'

        # Верхний отступ dp(34) — под статус-бар Android (edge-to-edge на API 35/36)
        root = BoxLayout(orientation='vertical',
                         padding=[dp(6), dp(34), dp(6), dp(8)],
                         spacing=dp(4))

        # --- Строка 1: параметры ---
        row1 = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))

        l1 = Label(text='Поле', size_hint_x=None, width=dp(36),
                   font_size=dp(12), shorten=True)
        self.sp_grid = Spinner(text='9', values=('4', '5', '6', '7', '8', '9'),
                               size_hint_x=None, width=dp(46), font_size=dp(12))
        l2 = Label(text='Клет.', size_hint_x=None, width=dp(38),
                   font_size=dp(12), shorten=True)
        self.sp_cage = Spinner(text='4', values=('2', '3', '4', '5', '6'),
                               size_hint_x=None, width=dp(46), font_size=dp(12))
        l3 = Label(text='Сложн.', size_hint_x=None, width=dp(44),
                   font_size=dp(12), shorten=True)
        self.sp_diff = Spinner(text='medium',
                               values=('easy', 'medium', 'hard', 'expert'),
                               size_hint_x=1, font_size=dp(12))
        for w in (l1, self.sp_grid, l2, self.sp_cage, l3, self.sp_diff):
            row1.add_widget(w)
        root.add_widget(row1)

        # --- Строка 2: операции + генерация ---
        row2 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.tb_add = FitToggleButton(text='+', state='down',
                                      size_hint_x=None, width=dp(42), max_fs=16)
        self.tb_sub = FitToggleButton(text='−', state='down',
                                      size_hint_x=None, width=dp(42), max_fs=16)
        self.tb_mul = FitToggleButton(text='×', state='down',
                                      size_hint_x=None, width=dp(42), max_fs=16)
        self.tb_div = FitToggleButton(text='÷', state='down',
                                      size_hint_x=None, width=dp(42), max_fs=16)
        row2.add_widget(self.tb_add)
        row2.add_widget(self.tb_sub)
        row2.add_widget(self.tb_mul)
        row2.add_widget(self.tb_div)

        self.btn_gen = FitButton(text='Сгенерировать', max_fs=15)
        self.btn_gen.bind(on_release=self.on_generate)
        row2.add_widget(self.btn_gen)
        root.add_widget(row2)

        # --- Поле ---
        self.widget = KenKenWidget()
        self.widget.size_hint_y = 1
        root.add_widget(self.widget)

        # --- Цифровая панель ---
        self.digit_grid = GridLayout(cols=5, size_hint_y=None,
                                     height=dp(84), spacing=dp(2), padding=dp(1))
        root.add_widget(self.digit_grid)

        # --- Кнопки действий ---
        self.btn_row = BoxLayout(size_hint_y=None, height=dp(42),
                                 spacing=dp(3), padding=dp(1))
        self.btn_check = FitButton(text='Проверить', max_fs=13)
        self.btn_check.bind(on_release=self.on_check)
        self.btn_row.add_widget(self.btn_check)

        self.btn_clear = FitButton(text='Очистить', max_fs=13)
        self.btn_clear.bind(on_release=self.on_clear)
        self.btn_row.add_widget(self.btn_clear)

        self.tb_hints = FitToggleButton(text='Подсказки: ВКЛ', state='down', max_fs=12)
        self.tb_hints.bind(state=self.on_toggle_hints)
        self.btn_row.add_widget(self.tb_hints)

        self.tb_solution = FitToggleButton(text='Решение', state='normal', max_fs=13)
        self.tb_solution.bind(state=self.on_toggle_solution)
        self.btn_row.add_widget(self.tb_solution)

        self.btn_html = FitButton(text='HTML', max_fs=13, disabled=True)
        self.btn_html.bind(on_release=self.on_save_html)
        self.btn_row.add_widget(self.btn_html)

        root.add_widget(self.btn_row)

        # --- Статус ---
        self.status = Label(text='Готово к генерации', size_hint_y=None,
                            height=dp(24), font_size=dp(11),
                            halign='center', valign='middle', shorten=True)
        self.status.bind(size=lambda *a: setattr(self.status, 'text_size', (self.status.width, None)))
        root.add_widget(self.status)

        self.rebuild_digits(9)
        return root

    def on_start(self):
        try:
            from android.permissions import request_permissions, Permission
            request_permissions([Permission.WRITE_EXTERNAL_STORAGE])
        except Exception:
            pass

    def rebuild_digits(self, n):
        self.digit_grid.clear_widgets()
        for d in range(1, n + 1):
            btn = FitButton(text=str(d), max_fs=18, min_fs=10)
            btn.bind(on_release=lambda inst, digit=d: self.on_digit(digit))
            self.digit_grid.add_widget(btn)
        erase = FitButton(text='Стереть', max_fs=13, min_fs=9)
        erase.bind(on_release=lambda inst: self.on_erase())
        self.digit_grid.add_widget(erase)
        rows = (n + 1 + 4) // 5
        self.digit_grid.height = rows * dp(40) + dp(4)

    def on_digit(self, d):
        if self.btn_gen.disabled:
            return
        if not self.widget.puzzle:
            self.status.text = 'Сначала сгенерируйте'
            return
        if self.widget.show_solution:
            return
        if self.widget.selected is None:
            self.status.text = 'Выберите клетку'
            return
        r, c = self.widget.selected
        if self.widget.user_grid[r][c] == d:
            self.widget.user_grid[r][c] = 0
        else:
            self.widget.user_grid[r][c] = d
        self.update_errors()

    def on_erase(self):
        if self.btn_gen.disabled:
            return
        if not self.widget.puzzle or self.widget.show_solution:
            return
        if self.widget.selected is None:
            return
        r, c = self.widget.selected
        self.widget.user_grid[r][c] = 0
        self.update_errors()

    def update_errors(self):
        if not self.widget.puzzle or self.widget.show_solution:
            return
        errors, all_filled, solved = compute_errors(
            self.widget.n, self.widget.puzzle,
            self.widget.user_grid, self.widget.solution
        )
        hints_on = (self.tb_hints.state == 'down')
        self.widget.error_cells = errors if hints_on else set()
        self.widget.solved = solved

        if solved:
            self.status.text = 'Решено!'
        elif all_filled:
            if hints_on and errors:
                self.status.text = 'Есть ошибки'
            else:
                self.status.text = 'Нажмите Проверить'
        else:
            filled = sum(1 for row in self.widget.user_grid for v in row if v != 0)
            total = self.widget.n * self.widget.n
            self.status.text = f'Заполнено {filled}/{total}'
        self.widget.redraw()

    def on_check(self, *args):
        if self.btn_gen.disabled or not self.widget.puzzle:
            return
        errors, all_filled, solved = compute_errors(
            self.widget.n, self.widget.puzzle,
            self.widget.user_grid, self.widget.solution
        )
        self.widget.error_cells = errors
        self.widget.solved = solved
        if solved:
            self.status.text = 'Решено!'
        elif not all_filled:
            self.status.text = 'Заполните все клетки'
        else:
            self.status.text = f'Есть ошибки: {len(errors)} клеток'
        self.widget.redraw()

    def on_clear(self, *args):
        if self.btn_gen.disabled or not self.widget.puzzle:
            return
        n = self.widget.n
        self.widget.user_grid = [[0] * n for _ in range(n)]
        self.widget.error_cells = set()
        self.widget.selected = None
        self.widget.solved = False
        self.widget.show_solution = False
        self.tb_solution.state = 'normal'
        self.status.text = 'Очищено'
        self.widget.redraw()

    def on_toggle_solution(self, instance, value):
        if self.btn_gen.disabled:
            return
        self.widget.show_solution = (value == 'down')
        if self.widget.show_solution:
            self.widget.selected = None
            self.widget.error_cells = set()
            self.status.text = 'Показано решение'
            self.widget.redraw()
        else:
            self.update_errors()

    def on_toggle_hints(self, instance, value):
        if value == 'down':
            self.tb_hints.text = 'Подсказки: ВКЛ'
        else:
            self.tb_hints.text = 'Подсказки: ВЫКЛ'
        if self.btn_gen.disabled or not self.widget.puzzle:
            return
        if value == 'down':
            self.update_errors()
        else:
            self.widget.error_cells = set()
            if self.widget.user_grid and not self.widget.show_solution:
                filled = sum(1 for row in self.widget.user_grid for v in row if v != 0)
                total = self.widget.n * self.widget.n
                self.status.text = f'Подсказки выкл. Заполнено {filled}/{total}'
            self.widget.redraw()

    def on_generate(self, *args):
        if self.btn_gen.disabled:
            return
        n = int(self.sp_grid.text)
        max_cage = int(self.sp_cage.text)
        diff = self.sp_diff.text

        ops = set()
        if self.tb_add.state == 'down':
            ops.add('+')
        if self.tb_sub.state == 'down':
            ops.add('-')
        if self.tb_mul.state == 'down':
            ops.add('*')
        if self.tb_div.state == 'down':
            ops.add('/')

        if not ops:
            self.show_popup('Ошибка', 'Выберите хотя бы одно действие.')
            return

        self.btn_gen.disabled = True
        self.btn_html.disabled = True
        self.btn_check.disabled = True
        self.btn_clear.disabled = True
        self.tb_solution.disabled = True
        self.tb_hints.disabled = True
        self.status.text = 'Генерация...'

        def worker():
            try:
                def progress(msg):
                    Clock.schedule_once(
                        lambda dt, m=msg: setattr(self.status, 'text', m), 0
                    )
                sol, puzzle, nodes = generate_puzzle(
                    n, max_cage, ops, diff, progress_cb=progress
                )
                Clock.schedule_once(
                    lambda dt: self.on_done(sol, puzzle, nodes, n), 0
                )
            except Exception as e:
                Clock.schedule_once(
                    lambda dt, err=e: self.on_error(err), 0
                )

        threading.Thread(target=worker, daemon=True).start()

    def on_done(self, sol, puzzle, nodes, n):
        self.widget.set_data(puzzle, sol, n)
        self.widget.show_solution = False
        self.tb_solution.state = 'normal'
        self.rebuild_digits(n)
        self.btn_gen.disabled = False
        self.btn_html.disabled = False
        self.btn_check.disabled = False
        self.btn_clear.disabled = False
        self.tb_solution.disabled = False
        self.tb_hints.disabled = False
        self.status.text = f'Готово. Узлов: {nodes}, клеток: {len(puzzle)}'

    def on_error(self, err):
        self.btn_gen.disabled = False
        self.btn_check.disabled = False
        self.btn_clear.disabled = False
        self.tb_solution.disabled = False
        self.tb_hints.disabled = False
        self.btn_html.disabled = True
        self.status.text = f'Ошибка: {err}'
        self.show_popup('Ошибка генерации', str(err))

    def on_save_html(self, *args):
        if not self.widget.puzzle:
            return
        try:
            html = puzzle_to_html(
                self.widget.puzzle,
                self.widget.n,
                self.widget.solution,
                self.widget.show_solution
            )
            d = get_save_dir()
            path = os.path.join(d, 'kenken.html')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(html)
            self.status.text = f'Сохранено: {path}'

            content = BoxLayout(orientation='vertical', padding=dp(10), spacing=dp(10))
            lbl = Label(text=f'Файл сохранён:\n{path}', halign='center', valign='middle',
                        font_size=dp(13))
            lbl.bind(size=lambda *a: setattr(lbl, 'text_size', (lbl.width, None)))
            content.add_widget(lbl)

            btn_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(10))
            btn_open = FitButton(text='Открыть', max_fs=14)
            btn_ok = FitButton(text='OK', max_fs=14)
            btn_row.add_widget(btn_open)
            btn_row.add_widget(btn_ok)
            content.add_widget(btn_row)

            popup = Popup(title='HTML сохранён', content=content,
                          size_hint=(0.9, 0.45))
            btn_ok.bind(on_release=popup.dismiss)

            def open_file(*a):
                try:
                    import webbrowser
                    webbrowser.open('file://' + path)
                except Exception as e:
                    self.show_popup('Ошибка', str(e))

            btn_open.bind(on_release=open_file)
            popup.open()
        except Exception as e:
            self.show_popup('Ошибка', str(e))

    def show_popup(self, title, message):
        content = BoxLayout(orientation='vertical', padding=dp(10), spacing=dp(10))
        lbl = Label(text=str(message), halign='center', valign='middle', font_size=dp(13))
        lbl.bind(size=lambda *a: setattr(lbl, 'text_size', (lbl.width, None)))
        content.add_widget(lbl)
        btn = FitButton(text='OK', size_hint_y=None, height=dp(42), max_fs=14)
        content.add_widget(btn)
        popup = Popup(title=title, content=content, size_hint=(0.85, 0.4))
        btn.bind(on_release=popup.dismiss)
        popup.open()


if __name__ == '__main__':
    KenKenApp().run()

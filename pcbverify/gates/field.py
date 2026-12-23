"""2-D electrostatic solver for the cross-section of a trace: impedance and delay per length."""
import math

import numpy as np

C0 = 299_792_458.0
MODEL_ERROR = 0.03            # checked against closed forms in tests/test_gates.py


def _axis(marks, lo, hi, fine, coarse):
    """Grid lines that hit every mark, fine next to it and growing by 25% away from it."""
    marks = sorted({round(m, 9) for m in marks if lo <= m <= hi} | {lo, hi})
    out = [lo]
    for a, b in zip(marks, marks[1:]):
        left, right, dl, dr = [a], [b], fine, fine
        while right[-1] - left[-1] > dl + dr:
            left.append(left[-1] + dl)
            right.append(right[-1] - dr)
            dl, dr = min(dl * 1.25, coarse), min(dr * 1.25, coarse)
        n = max(1, round((right[-1] - left[-1]) / max(dl, fine)))
        mid = np.linspace(left[-1], right[-1], n + 1)[1:-1]
        out += left[1:] + list(mid) + right[::-1]
    return np.unique(np.round(out, 9))


def _capacitance(xs, ys, eps, conductors):
    """Energy at the given conductor voltages, in units of eps0 per length: sum of C V^2."""
    nx, ny = len(xs), len(ys)
    dx, dy = np.diff(xs), np.diff(ys)
    v, fixed = np.zeros((nx, ny)), np.zeros((nx, ny), bool)
    for x0, y0, x1, y1, volts in conductors:
        i = (xs >= x0 - 1e-9) & (xs <= x1 + 1e-9)
        j = (ys >= y0 - 1e-9) & (ys <= y1 + 1e-9)
        v[np.ix_(i, j)], fixed[np.ix_(i, j)] = volts, True
    e = np.zeros((nx + 1, ny + 1))
    e[1:-1, 1:-1] = eps
    dX, dY = np.pad(dx, 1), np.pad(dy, 1)
    gx = (e[1:-1, :-1] * dY[:-1] + e[1:-1, 1:] * dY[1:]) / 2 / dx[:, None]          # between columns i and i+1
    gy = (e[:-1, 1:-1] * dX[:-1, None] + e[1:, 1:-1] * dX[1:, None]) / 2 / dy[None, :]  # between rows j and j+1
    # Column by column elimination: exact, and fast because each column is small.
    diag = np.zeros((nx, ny))
    diag[:-1] += gx; diag[1:] += gx; diag[:, :-1] += gy; diag[:, 1:] += gy
    row = np.arange(ny)
    inv, rhs = np.zeros((nx, ny, ny)), np.zeros((nx, ny))
    for i in range(nx):
        free = ~fixed[i]
        m = np.zeros((ny, ny))
        m[row, row] = np.where(free, diag[i], 1.0)
        m[row[:-1], row[1:]] = np.where(free[:-1], -gy[i], 0)
        m[row[1:], row[:-1]] = np.where(free[1:], -gy[i], 0)
        r = np.where(free, 0.0, v[i])
        if i:
            k = np.where(free, gx[i - 1], 0)
            m -= k[:, None] * inv[i - 1] * up[None, :]
            r = r + k * (inv[i - 1] @ rhs[i - 1])
        inv[i], rhs[i] = np.linalg.inv(m), r
        up = np.where(free, gx[i], 0) if i < nx - 1 else None
    u = np.zeros((nx, ny))
    u[-1] = inv[-1] @ rhs[-1]
    for i in range(nx - 2, -1, -1):
        u[i] = inv[i] @ (rhs[i] + np.where(fixed[i], 0, gx[i]) * u[i + 1])
    return float((gx * np.diff(u, axis=0) ** 2).sum() + (gy * np.diff(u, axis=1) ** 2).sum())


def line(w, t, h, er, gap=None, coplanar=None, h2=None, er2=None, mask=0.0, mask_er=3.8):
    """Impedance of a trace over a plane, all in mm.

    gap: spacing to the other half of a differential pair (the result is then differential).
    coplanar: spacing to ground copper on the same layer. h2, er2: a second plane above (stripline).
    Returns (ohms, uncertainty, delay in ps/mm)."""
    if min(w, t, h, er) <= 0 or (gap is not None and gap <= 0) or (coplanar is not None and coplanar <= 0):
        raise ValueError("width, thickness, height, gap and permittivity must be positive")
    half = w if gap is None else w + gap / 2
    reach = half + 12 * (h if h2 is None else min(h, h2)) + 4 * w
    top = h + t + h2 if h2 is not None else h + t + 12 * h + 4 * w
    lines = [(-w / 2, w / 2, 1.0)] if gap is None else [(-gap / 2 - w, -gap / 2, -1.0), (gap / 2, gap / 2 + w, 1.0)]
    edges = [x for l in lines for x in l[:2]]
    grounds = [(-reach, 0, reach, 0, 0.0)]
    if h2 is not None:
        grounds.append((-reach, top, reach, top, 0.0))
    if coplanar is not None:
        a, b = min(edges) - coplanar, max(edges) + coplanar
        grounds += [(-reach, h, a, h + t, 0.0), (b, h, reach, h + t, 0.0)]
        edges += [a, b]

    def solve(scale):
        small = min([w, h, gap or w, coplanar or w])
        fine = scale * min(small / 12, max(t / 2, small / 40))
        yf = scale * min(t / 2, h / 12)
        ex = [e + s * mask for e in edges for s in (-1, 1)] if mask else []
        xs = _axis(edges + ex + [-reach, reach], -reach, reach, fine, reach / 12)
        ys = _axis([0, h, h + t] + ([h + mask, h + t + mask] if mask else []) + [top], 0, top, yf, top / 12)
        cx, cy = (xs[1:] + xs[:-1]) / 2, (ys[1:] + ys[:-1]) / 2
        eps = np.ones((len(cx), len(cy)))
        eps[:, cy < h] = er
        if h2 is not None:
            eps[:, cy > h] = er2 or er
        elif mask:
            eps[:, (cy > h) & (cy < h + mask)] = mask_er
            for x0, x1, _ in lines:
                eps[np.ix_((cx > x0 - mask) & (cx < x1 + mask), (cy > h) & (cy < h + t + mask))] = mask_er
        cond = [(a, h, b, h + t, v) for a, b, v in lines] + grounds
        c, c0 = _capacitance(xs, ys, eps, cond), _capacitance(xs, ys, np.ones_like(eps), cond)
        n = len(lines)
        z = n / (C0 * 8.8541878128e-12 * math.sqrt(c / n * (c0 / n)))
        return z, math.sqrt(c / c0) / C0 * 1e9

    (z1, _), (z2, d) = solve(1.0), solve(0.6)
    z = z2 + (z2 - z1) * 0.6 / 0.4 * 0.5          # half of the first-order extrapolation
    return z, MODEL_ERROR * z + abs(z2 - z1), d

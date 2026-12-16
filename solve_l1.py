"""
solve_l1.py - Solve and display the L1 Lagrange point in the
Circular Restricted Three-Body Problem (CR3BP).

Dimensionless rotating-frame units:
    - Distance between primary M1 and secondary M2: 1
    - Primary position:   (-mu, 0),    mass = 1 - mu
    - Secondary position: (1 - mu, 0), mass = mu
    - L1 lies on the x-axis strictly between M1 and M2: -mu < x < 1 - mu

At L1, centrifugal force balances the net gravitational pull of M1 and M2:
    f(x) = x - (1 - mu) / (x + mu)^2 + mu / (1 - mu - x)^2 = 0
"""

from __future__ import annotations

import sys


def force_balance_l1(x: float, mu: float) -> float:
    """Net radial acceleration (centrifugal + gravity) on the x-axis between M1 and M2."""
    r1 = x + mu          # distance to M1 (> 0)
    r2 = (1.0 - mu) - x  # distance to M2 (> 0)
    return x - (1.0 - mu) / (r1 * r1) + mu / (r2 * r2)


def solve_l1(mu: float, tol: float = 1e-12, max_iter: int = 100) -> float:
    """Find the x-coordinate of L1 using bisection on (-mu, 1 - mu)."""
    if not (0.0 < mu < 0.5):
        raise ValueError(f"mu must be in (0, 0.5), got {mu}")

    lo = -mu + 1e-9
    hi = (1.0 - mu) - 1e-9
    f_lo = force_balance_l1(lo, mu)

    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        f_mid = force_balance_l1(mid, mu)
        if abs(f_mid) < tol or (hi - lo) * 0.5 < tol:
            return mid
        if (f_lo <= 0.0 and f_mid <= 0.0) or (f_lo >= 0.0 and f_mid >= 0.0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid

    return 0.5 * (lo + hi)


def print_l1_info(name: str, mu: float) -> None:
    x_l1 = solve_l1(mu)
    r1 = x_l1 + mu
    r2 = (1.0 - mu) - x_l1
    residual = force_balance_l1(x_l1, mu)
    print(f"[{name}]  mu = {mu:.8g}")
    print(f"  L1 position      : ({x_l1:.10f}, 0.0)")
    print(f"  Distance from M1 : {r1:.10f}")
    print(f"  Distance from M2 : {r2:.10f}")
    print(f"  Force residual   : {residual:.3e}")
    print()


def main() -> None:
    if len(sys.argv) > 1:
        mu = float(sys.argv[1])
        print_l1_info("Custom System", mu)
        return

    systems = [
        ("Sun - Earth", 3.00348e-6),
        ("Sun - Jupiter", 9.53875e-4),
        ("Earth - Moon", 0.0121505856),
        ("Game Stage 1 (exaggerated)", 0.035),
    ]
    for name, mu in systems:
        print_l1_info(name, mu)


if __name__ == "__main__":
    main()

"""
library.py - Physics engine, Roche potential renderer, and game entities
for the Station-Keeping (Lagrange Point Survival Puzzle) game.

Uses the Planar Circular Restricted Three-Body Problem (CR3BP) in a
co-rotating reference frame with dimensionless units:
    G * (m1 + m2) = 1,  distance(m1, m2) = 1,  angular velocity omega = 1.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

try:
    import pygame
except ImportError:  # Allows headless unit testing of pure-math physics
    pygame = None  # type: ignore


# =============================================================================
# 1. CR3BP Physics Engine (Pure Python / Math)
# =============================================================================

class CR3BPSystem:
    """Circular Restricted Three-Body Problem in the rotating frame."""

    def __init__(self, mu: float, softening: float = 1e-4) -> None:
        """
        Args:
            mu: Mass parameter m2 / (m1 + m2), typically in (0, 0.5).
            softening: Small softening length to prevent numerical blow-up
                       very close to a primary body.
        """
        self.mu = float(mu)
        self.softening_sq = softening * softening
        self.p1 = (-self.mu, 0.0)          # Primary body (mass 1 - mu)
        self.p2 = (1.0 - self.mu, 0.0)     # Secondary body (mass mu)
        self.lagrange_points = self._solve_lagrange_points()
        self.lagrange_C = {
            name: 2.0 * self.omega(pt[0], pt[1])
            for name, pt in self.lagrange_points.items()
        }

    def omega(self, x: float, y: float) -> float:
        """Effective potential (Roche / pseudo-potential) Omega(x, y)."""
        mu = self.mu
        dx1 = x + mu
        dx2 = x - (1.0 - mu)
        r1 = math.sqrt(dx1 * dx1 + y * y + self.softening_sq)
        r2 = math.sqrt(dx2 * dx2 + y * y + self.softening_sq)
        return 0.5 * (x * x + y * y) + (1.0 - mu) / r1 + mu / r2

    def jacobi_constant(self, x: float, y: float, vx: float, vy: float) -> float:
        """Jacobi integral C = 2*Omega(x, y) - (vx^2 + vy^2)."""
        return 2.0 * self.omega(x, y) - (vx * vx + vy * vy)

    def acceleration(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        ext_ax: float = 0.0,
        ext_ay: float = 0.0,
    ) -> Tuple[float, float]:
        """Total acceleration in the rotating frame (gravity + centrifugal + Coriolis + ext)."""
        mu = self.mu
        dx1 = x + mu
        dx2 = x - (1.0 - mu)
        r1_sq = dx1 * dx1 + y * y + self.softening_sq
        r2_sq = dx2 * dx2 + y * y + self.softening_sq
        r1_cub = r1_sq * math.sqrt(r1_sq)
        r2_cub = r2_sq * math.sqrt(r2_sq)

        grav_x = -(1.0 - mu) * dx1 / r1_cub - mu * dx2 / r2_cub
        grav_y = -(1.0 - mu) * y / r1_cub - mu * y / r2_cub

        # Rotating frame terms: centrifugal (+x, +y) and Coriolis (+2*vy, -2*vx)
        ax = 2.0 * vy + x + grav_x + ext_ax
        ay = -2.0 * vx + y + grav_y + ext_ay
        return ax, ay

    def step_rk4(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        dt: float,
        ext_ax: float = 0.0,
        ext_ay: float = 0.0,
    ) -> Tuple[float, float, float, float]:
        """Advance state (x, y, vx, vy) by dt using 4th-order Runge-Kutta."""
        ax1, ay1 = self.acceleration(x, y, vx, vy, ext_ax, ext_ay)
        k1_x, k1_y, k1_vx, k1_vy = vx, vy, ax1, ay1

        half_dt = 0.5 * dt
        x2 = x + half_dt * k1_x
        y2 = y + half_dt * k1_y
        vx2 = vx + half_dt * k1_vx
        vy2 = vy + half_dt * k1_vy
        ax2, ay2 = self.acceleration(x2, y2, vx2, vy2, ext_ax, ext_ay)
        k2_x, k2_y, k2_vx, k2_vy = vx2, vy2, ax2, ay2

        x3 = x + half_dt * k2_x
        y3 = y + half_dt * k2_y
        vx3 = vx + half_dt * k2_vx
        vy3 = vy + half_dt * k2_vy
        ax3, ay3 = self.acceleration(x3, y3, vx3, vy3, ext_ax, ext_ay)
        k3_x, k3_y, k3_vx, k3_vy = vx3, vy3, ax3, ay3

        x4 = x + dt * k3_x
        y4 = y + dt * k3_y
        vx4 = vx + dt * k3_vx
        vy4 = vy + dt * k3_vy
        ax4, ay4 = self.acceleration(x4, y4, vx4, vy4, ext_ax, ext_ay)
        k4_x, k4_y, k4_vx, k4_vy = vx4, vy4, ax4, ay4

        c = dt / 6.0
        nx = x + c * (k1_x + 2.0 * k2_x + 2.0 * k3_x + k4_x)
        ny = y + c * (k1_y + 2.0 * k2_y + 2.0 * k3_y + k4_y)
        nvx = vx + c * (k1_vx + 2.0 * k2_vx + 2.0 * k3_vx + k4_vx)
        nvy = vy + c * (k1_vy + 2.0 * k2_vy + 2.0 * k3_vy + k4_vy)
        return nx, ny, nvx, nvy

    def predict_trajectory(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        dt: float,
        steps: int,
        ext_ax: float = 0.0,
        ext_ay: float = 0.0,
        stop_r1: float = 0.03,
        stop_r2: float = 0.015,
    ) -> List[Tuple[float, float]]:
        """Predict future unpowered path for HUD trajectory preview."""
        pts: List[Tuple[float, float]] = [(x, y)]
        cx, cy, cvx, cvy = x, y, vx, vy
        r1_sq_min = stop_r1 * stop_r1
        r2_sq_min = stop_r2 * stop_r2
        p1x, p2x = self.p1[0], self.p2[0]
        for _ in range(steps):
            cx, cy, cvx, cvy = self.step_rk4(cx, cy, cvx, cvy, dt, ext_ax, ext_ay)
            pts.append((cx, cy))
            if (cx - p1x) ** 2 + cy * cy < r1_sq_min:
                break
            if (cx - p2x) ** 2 + cy * cy < r2_sq_min:
                break
        return pts

    def _domega_dx_axis(self, x: float) -> float:
        """dOmega/dx along y = 0 (exact without softening for root finding)."""
        mu = self.mu
        dx1 = x + mu
        dx2 = x - (1.0 - mu)
        return (
            x
            - (1.0 - mu) * math.copysign(1.0, dx1) / (dx1 * dx1)
            - mu * math.copysign(1.0, dx2) / (dx2 * dx2)
        )

    def _bisect(self, lo: float, hi: float, iters: int = 80) -> float:
        flo = self._domega_dx_axis(lo)
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            fmid = self._domega_dx_axis(mid)
            if (flo <= 0.0 and fmid <= 0.0) or (flo >= 0.0 and fmid >= 0.0):
                lo, flo = mid, fmid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def _solve_lagrange_points(self) -> dict[str, Tuple[float, float]]:
        mu = self.mu
        eps = 1e-6
        # L1: between -mu and 1 - mu
        x_l1 = self._bisect(-mu + eps, 1.0 - mu - eps)
        # L2: beyond 1 - mu
        x_l2 = self._bisect(1.0 - mu + eps, 2.5)
        # L3: beyond -mu on the negative side
        x_l3 = self._bisect(-2.5, -mu - eps)
        # L4, L5: equilateral triangle vertices
        x_tri = 0.5 - mu
        y_tri = 0.5 * math.sqrt(3.0)
        return {
            "L1": (x_l1, 0.0),
            "L2": (x_l2, 0.0),
            "L3": (x_l3, 0.0),
            "L4": (x_tri, y_tri),
            "L5": (x_tri, -y_tri),
        }

    def lyapunov_initial_velocity(
        self, l_name: str, dx: float
    ) -> Tuple[float, float]:
        """
        Compute approximate linearized planar Lyapunov (halo-like) orbit
        initial velocity for a small x-offset dx from L1 or L2.
        """
        lx, _ = self.lagrange_points[l_name]
        mu = self.mu
        r1 = abs(lx + mu)
        r2 = abs(lx - (1.0 - mu))
        # c2 parameter in linearized CR3BP around collinear points
        c2 = (1.0 - mu) / (r1 ** 3) + mu / (r2 ** 3)
        # Oscillatory eigenvalue frequency s
        disc = math.sqrt(max(0.0, 9.0 * c2 * c2 - 8.0 * c2))
        s_sq = 0.5 * (2.0 - c2 + disc)
        s = math.sqrt(max(1e-6, s_sq))
        # Amplitude ratio tau = -(s^2 + 2*c2 + 1) / (2*s)
        tau = -(s * s + 2.0 * c2 + 1.0) / (2.0 * s)
        # Starting at (lx + dx, 0) with vy = tau * s * dx gives a nearly closed loop
        vy = tau * s * dx
        return 0.0, vy


# =============================================================================
# 2. Camera & Coordinate Projection
# =============================================================================

class Camera:
    """Maps rotating-frame world coordinates (x, y) to screen pixels."""

    def __init__(
        self,
        screen_w: int,
        screen_h: int,
        center: Tuple[float, float] = (0.0, 0.0),
        scale: float = 350.0,
    ) -> None:
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.cx = float(center[0])
        self.cy = float(center[1])
        self.scale = float(scale)  # pixels per dimensionless unit

    def world_to_screen(self, x: float, y: float) -> Tuple[int, int]:
        sx = int(round(self.screen_w * 0.5 + (x - self.cx) * self.scale))
        sy = int(round(self.screen_h * 0.5 - (y - self.cy) * self.scale))
        return sx, sy

    def world_to_screen_f(self, x: float, y: float) -> Tuple[float, float]:
        sx = self.screen_w * 0.5 + (x - self.cx) * self.scale
        sy = self.screen_h * 0.5 - (y - self.cy) * self.scale
        return sx, sy

    def screen_to_world(self, sx: float, sy: float) -> Tuple[float, float]:
        x = self.cx + (sx - self.screen_w * 0.5) / self.scale
        y = self.cy - (sy - self.screen_h * 0.5) / self.scale
        return x, y

    def world_radius_to_px(self, r: float) -> int:
        return max(1, int(round(r * self.scale)))

    def view_bounds(self) -> Tuple[float, float, float, float]:
        """Returns (xmin, xmax, ymin, ymax) in world coordinates."""
        hw = (self.screen_w * 0.5) / self.scale
        hh = (self.screen_h * 0.5) / self.scale
        return self.cx - hw, self.cx + hw, self.cy - hh, self.cy + hh


# =============================================================================
# 3. Roche Potential Contour Renderer (Marching Squares)
# =============================================================================

# Lookup table mapping 4-bit corner mask (bl=1, br=2, tr=4, tl=8) to edge pairs.
# Edges: 0=bottom(bl-br), 1=right(br-tr), 2=top(tr-tl), 3=left(tl-bl)
_MS_TABLE: Tuple[Tuple[Tuple[int, int], ...], ...] = (
    (),
    ((3, 0),),
    ((0, 1),),
    ((3, 1),),
    ((1, 2),),
    ((3, 0), (1, 2)),
    ((0, 2),),
    ((3, 2),),
    ((2, 3),),
    ((2, 0),),
    ((0, 1), (2, 3)),
    ((2, 1),),
    ((1, 3),),
    ((1, 0),),
    ((0, 3),),
    (),
)


def extract_contour_segments(
    grid: Sequence[Sequence[float]],
    xs: Sequence[float],
    ys: Sequence[float],
    level: float,
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Extract iso-contour line segments for `grid == level` using Marching Squares."""
    rows = len(ys)
    cols = len(xs)
    segments: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

    for j in range(rows - 1):
        row0 = grid[j]
        row1 = grid[j + 1]
        y0 = ys[j]
        y1 = ys[j + 1]
        for i in range(cols - 1):
            v_bl = row0[i]
            v_br = row0[i + 1]
            v_tr = row1[i + 1]
            v_tl = row1[i]

            mask = 0
            if v_bl >= level:
                mask |= 1
            if v_br >= level:
                mask |= 2
            if v_tr >= level:
                mask |= 4
            if v_tl >= level:
                mask |= 8

            if mask == 0 or mask == 15:
                continue

            x0 = xs[i]
            x1 = xs[i + 1]

            def interp(edge: int) -> Tuple[float, float]:
                if edge == 0:  # bottom: bl -> br
                    denom = v_br - v_bl
                    t = (level - v_bl) / denom if abs(denom) > 1e-12 else 0.5
                    return (x0 + t * (x1 - x0), y0)
                elif edge == 1:  # right: br -> tr
                    denom = v_tr - v_br
                    t = (level - v_br) / denom if abs(denom) > 1e-12 else 0.5
                    return (x1, y0 + t * (y1 - y0))
                elif edge == 2:  # top: tr -> tl
                    denom = v_tl - v_tr
                    t = (level - v_tr) / denom if abs(denom) > 1e-12 else 0.5
                    return (x1 + t * (x0 - x1), y1)
                else:  # left: tl -> bl
                    denom = v_bl - v_tl
                    t = (level - v_tl) / denom if abs(denom) > 1e-12 else 0.5
                    return (x0, y1 + t * (y0 - y1))

            for e1, e2 in _MS_TABLE[mask]:
                segments.append((interp(e1), interp(e2)))

    return segments


class PotentialFieldRenderer:
    """
    Pre-computes and caches the Roche potential (2*Omega) background shading
    and zero-velocity contour lines onto a pygame.Surface for 60 FPS rendering.
    """

    def __init__(self, system: CR3BPSystem, cols: int = 128, rows: int = 80) -> None:
        self.system = system
        self.cols = cols
        self.rows = rows
        self._cache_key: Optional[Tuple[int, int, float, float, float]] = None
        self._surface: Optional["pygame.Surface"] = None
        self._grid: List[List[float]] = []
        self._xs: List[float] = []
        self._ys: List[float] = []

    def _build_cache(self, camera: Camera) -> None:
        assert pygame is not None
        w, h = camera.screen_w, camera.screen_h
        xmin, xmax, ymin, ymax = camera.view_bounds()

        cols, rows = self.cols, self.rows
        dx = (xmax - xmin) / (cols - 1)
        dy = (ymax - ymin) / (rows - 1)
        xs = [xmin + i * dx for i in range(cols)]
        ys = [ymin + j * dy for j in range(rows)]

        omega = self.system.omega
        grid: List[List[float]] = []
        for y in ys:
            row = [2.0 * omega(x, y) for x in xs]
            grid.append(row)

        self._xs = xs
        self._ys = ys
        self._grid = grid

        surf = pygame.Surface((w, h))
        surf.fill((6, 9, 18))

        # Subtle potential topography shading (low-res cell fill)
        c_l1 = self.system.lagrange_C["L1"]
        c_l2 = self.system.lagrange_C["L2"]
        c_l3 = self.system.lagrange_C["L3"]
        c_l4 = self.system.lagrange_C["L4"]  # global minimum of 2*Omega (hilltop of U_eff)

        # Render soft topographic cells onto a small surface then smoothscale
        shade = pygame.Surface((cols - 1, rows - 1))
        span = max(0.25, c_l1 - c_l4)
        for j in range(rows - 1):
            row0 = grid[j]
            sy = rows - 2 - j  # flip Y for screen coords
            for i in range(cols - 1):
                val = row0[i]
                # Normalized elevation: 0 at L4/L5 plateau, 1 at L1 saddle, >1 deep gravity well
                t = (val - c_l4) / span
                if t <= 1.0:
                    # Ridge / L4-L5 plateau (deep indigo -> slate teal)
                    u = max(0.0, min(1.0, t))
                    r = int(16 - 8 * u)
                    g = int(20 + 10 * (1.0 - abs(u - 0.5) * 2.0))
                    b = int(42 + 12 * (1.0 - u))
                else:
                    # Gravity well interior (darker navy -> rich cyan tint near bodies)
                    u = min(1.0, math.log1p(t - 1.0) * 0.45)
                    r = int(8 + 6 * u)
                    g = int(14 + 22 * u)
                    b = int(30 + 38 * u)
                shade.set_at((i, sy), (r, g, b))

        scaled = pygame.transform.smoothscale(shade, (w, h))
        surf.blit(scaled, (0, 0))

        # Subtle background starfield (deterministic per camera seed)
        rng = random.Random(42)
        for _ in range(140):
            sx = rng.randint(0, w - 1)
            sy = rng.randint(0, h - 1)
            br = rng.randint(60, 155)
            surf.set_at((sx, sy), (br, br, min(255, br + 25)))

        # Choose contour levels: critical L1/L2/L3 separatrices + evenly/log-spaced levels
        regular_levels: List[float] = []
        # Levels around L4 -> L1
        for k in range(1, 9):
            frac = k / 9.0
            regular_levels.append(c_l4 + (c_l1 - c_l4) * (frac ** 1.25))
        # Levels deeper inside the wells (above L1)
        for step in (0.04, 0.10, 0.22, 0.45, 0.85, 1.5, 2.6, 4.2):
            regular_levels.append(c_l1 + step)

        # Draw regular contours
        w2s = camera.world_to_screen
        for lv in regular_levels:
            segs = extract_contour_segments(grid, xs, ys, lv)
            color = (34, 58, 92) if lv > c_l1 else (44, 52, 92)
            for p0, p1 in segs:
                pygame.draw.line(surf, color, w2s(p0[0], p0[1]), w2s(p1[0], p1[1]), 1)

        # Highlight critical Lagrange separatrices (L1, L2, L3)
        critical = [
            (c_l3, (78, 72, 128), 1),
            (c_l2, (72, 124, 158), 1),
            (c_l1, (96, 165, 200), 2),
        ]
        for lv, color, width in critical:
            segs = extract_contour_segments(grid, xs, ys, lv)
            for p0, p1 in segs:
                pygame.draw.line(surf, color, w2s(p0[0], p0[1]), w2s(p1[0], p1[1]), width)

        self._surface = surf

    def draw(
        self,
        screen: "pygame.Surface",
        camera: Camera,
        craft_jacobi: Optional[float] = None,
        show_zvc: bool = True,
    ) -> None:
        key = (
            camera.screen_w,
            camera.screen_h,
            round(camera.cx, 5),
            round(camera.cy, 5),
            round(camera.scale, 2),
        )
        if self._cache_key != key or self._surface is None:
            self._build_cache(camera)
            self._cache_key = key

        assert self._surface is not None
        screen.blit(self._surface, (0, 0))

        # Optionally draw the spacecraft's live Zero-Velocity Curve (2*Omega = C_craft)
        if show_zvc and craft_jacobi is not None and self._grid:
            segs = extract_contour_segments(
                self._grid, self._xs, self._ys, craft_jacobi
            )
            w2s = camera.world_to_screen
            for p0, p1 in segs:
                pygame.draw.line(
                    screen, (110, 215, 195), w2s(p0[0], p0[1]), w2s(p1[0], p1[1]), 1
                )


# =============================================================================
# 4. Game Entities (Spacecraft, Disturbances, Trojan Asteroids, Particles)
# =============================================================================

@dataclass
class ThrusterParticle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: Tuple[int, int, int]


class Spacecraft:
    """JWST-inspired space telescope with RCS pulse thrusters and Delta-V budget."""

    def __init__(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        delta_v_max: float = 0.65,
        thrust_accel: float = 0.45,
    ) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.delta_v_max = float(delta_v_max)
        self.delta_v = float(delta_v_max)
        self.thrust_accel = float(thrust_accel)
        self.trail: deque[Tuple[float, float]] = deque(maxlen=260)
        self.particles: List[ThrusterParticle] = []
        self.last_thrust_dir: Tuple[float, float] = (0.0, 0.0)
        self.is_thrusting = False
        self.hit_flash = 0.0
        self._trail_timer = 0.0

    def apply_rcs(
        self, dir_x: float, dir_y: float, dt: float, fine_mode: bool = False
    ) -> Tuple[float, float]:
        """
        Compute RCS acceleration vector and consume Delta-V.
        Returns (rcs_ax, rcs_ay).
        """
        mag = math.hypot(dir_x, dir_y)
        if mag < 1e-6 or self.delta_v <= 0.0:
            self.is_thrusting = False
            self.last_thrust_dir = (0.0, 0.0)
            return 0.0, 0.0

        nx, ny = dir_x / mag, dir_y / mag
        scale = 0.28 if fine_mode else 1.0
        accel = self.thrust_accel * scale
        dv_needed = accel * dt

        if dv_needed > self.delta_v:
            accel = self.delta_v / max(dt, 1e-6)
            self.delta_v = 0.0
        else:
            self.delta_v -= dv_needed

        self.is_thrusting = True
        self.last_thrust_dir = (nx, ny)

        # Spawn exhaust particles opposite to thrust direction
        count = 1 if fine_mode else 2
        for _ in range(count):
            spread = random.uniform(-0.35, 0.35)
            ang = math.atan2(-ny, -nx) + spread
            spd = random.uniform(0.18, 0.42) * (0.6 if fine_mode else 1.0)
            col = (140, 235, 255) if not fine_mode else (180, 255, 220)
            self.particles.append(
                ThrusterParticle(
                    x=self.x,
                    y=self.y,
                    vx=self.vx + math.cos(ang) * spd,
                    vy=self.vy + math.sin(ang) * spd,
                    life=random.uniform(0.18, 0.36),
                    max_life=0.36,
                    color=col,
                )
            )

        return nx * accel, ny * accel

    def update_visuals(self, dt: float) -> None:
        self._trail_timer += dt
        if self._trail_timer >= 0.015:
            self._trail_timer = 0.0
            self.trail.append((self.x, self.y))

        if self.hit_flash > 0.0:
            self.hit_flash = max(0.0, self.hit_flash - dt)

        alive: List[ThrusterParticle] = []
        for p in self.particles:
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.life -= dt
            if p.life > 0.0:
                alive.append(p)
        self.particles = alive

    def draw(
        self,
        screen: "pygame.Surface",
        camera: Camera,
        primary_pos: Tuple[float, float],
    ) -> None:
        assert pygame is not None

        # 1. Orbit trail
        if len(self.trail) >= 2:
            n = len(self.trail)
            pts = [camera.world_to_screen(px, py) for px, py in self.trail]
            for i in range(n - 1):
                fade = (i + 1) / n
                col = (
                    int(40 + 80 * fade),
                    int(130 + 110 * fade),
                    int(175 + 75 * fade),
                )
                pygame.draw.line(screen, col, pts[i], pts[i + 1], 2 if fade > 0.7 else 1)

        # 2. Thruster particles
        for p in self.particles:
            sx, sy = camera.world_to_screen(p.x, p.y)
            ratio = max(0.0, p.life / p.max_life)
            col = (
                int(p.color[0] * ratio),
                int(p.color[1] * ratio),
                int(p.color[2] * ratio),
            )
            pygame.draw.circle(screen, col, (sx, sy), max(1, int(3 * ratio)))

        # 3. JWST-style telescope icon (sunshield faces primary star)
        cx, cy = camera.world_to_screen_f(self.x, self.y)
        # Angle from craft toward primary (in screen coordinates, Y is flipped)
        dx_p = primary_pos[0] - self.x
        dy_p = -(primary_pos[1] - self.y)
        sun_ang = math.atan2(dy_p, dx_p)
        cos_a, sin_a = math.cos(sun_ang), math.sin(sun_ang)

        def rot(lx: float, ly: float) -> Tuple[int, int]:
            return (
                int(round(cx + lx * cos_a - ly * sin_a)),
                int(round(cy + lx * sin_a + ly * cos_a)),
            )

        # Active RCS plume triangle
        if self.is_thrusting:
            tx, ty = self.last_thrust_dir
            # Exhaust goes opposite to thrust (remember screen Y is inverted)
            ex_ang = math.atan2(ty, -tx)
            tip = (
                int(round(cx + math.cos(ex_ang) * 20)),
                int(round(cy + math.sin(ex_ang) * 20)),
            )
            side1 = (
                int(round(cx + math.cos(ex_ang + 0.45) * 7)),
                int(round(cy + math.sin(ex_ang + 0.45) * 7)),
            )
            side2 = (
                int(round(cx + math.cos(ex_ang - 0.45) * 7)),
                int(round(cy + math.sin(ex_ang - 0.45) * 7)),
            )
            pygame.draw.polygon(screen, (110, 240, 255), [tip, side1, side2])

        # 5-layer Kapton sunshield (diamond/kite facing primary)
        shield_outer = [rot(9, 0), rot(1, 13), rot(-6, 0), rot(1, -13)]
        shield_inner = [rot(6, 0), rot(0, 9), rot(-4, 0), rot(0, -9)]
        shield_col = (255, 120, 120) if self.hit_flash > 0 else (188, 170, 215)
        pygame.draw.polygon(screen, shield_col, shield_outer)
        pygame.draw.polygon(screen, (230, 215, 245), shield_inner, 1)

        # Golden hexagonal primary mirror (mounted on the dark side away from primary)
        mirror_pts = []
        for k in range(6):
            a = k * math.pi / 3.0
            mirror_pts.append(rot(-5.0 + 4.8 * math.cos(a), 4.8 * math.sin(a)))
        pygame.draw.polygon(screen, (245, 200, 65), mirror_pts)
        pygame.draw.polygon(screen, (255, 238, 150), mirror_pts, 1)

        # Secondary mirror tripod dot
        sec = rot(-11.0, 0.0)
        pygame.draw.line(screen, (200, 200, 210), rot(-5, -3), sec, 1)
        pygame.draw.line(screen, (200, 200, 210), rot(-5, 3), sec, 1)
        pygame.draw.circle(screen, (255, 255, 255), sec, 2)


class SolarWindDisturbance:
    """Radially outward solar radiation pressure + periodic solar flares."""

    def __init__(
        self,
        base_strength: float = 0.0,
        flare_strength: float = 0.0,
        flare_interval: float = 16.0,
        flare_duration: float = 4.5,
    ) -> None:
        self.base_strength = base_strength
        self.flare_strength = flare_strength
        self.flare_interval = flare_interval
        self.flare_duration = flare_duration
        self.timer = flare_interval * 0.55
        self.flare_active = False
        self.flare_warning = False
        self.current_strength = base_strength
        self._streaks: List[Tuple[float, float, float]] = [
            (random.uniform(-1.5, 1.5), random.uniform(-1.0, 1.0), random.uniform(0.3, 1.0))
            for _ in range(36)
        ]

    def update(self, dt: float) -> None:
        if self.flare_strength <= 0.0:
            self.current_strength = self.base_strength
            self.flare_active = False
            self.flare_warning = False
            return

        self.timer -= dt
        if self.flare_active:
            self.current_strength = self.base_strength + self.flare_strength
            if self.timer <= 0.0:
                self.flare_active = False
                self.timer = self.flare_interval
        else:
            self.current_strength = self.base_strength
            self.flare_warning = self.timer <= 2.5
            if self.timer <= 0.0:
                self.flare_active = True
                self.flare_warning = False
                self.timer = self.flare_duration

    def acceleration_at(
        self, x: float, y: float, primary_pos: Tuple[float, float]
    ) -> Tuple[float, float]:
        if self.current_strength <= 0.0:
            return 0.0, 0.0
        dx = x - primary_pos[0]
        dy = y - primary_pos[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-4:
            return 0.0, 0.0
        return (dx / dist) * self.current_strength, (dy / dist) * self.current_strength

    def draw(
        self,
        screen: "pygame.Surface",
        camera: Camera,
        primary_pos: Tuple[float, float],
        sim_time: float,
    ) -> None:
        if self.base_strength <= 0.0 and self.flare_strength <= 0.0:
            return
        assert pygame is not None
        xmin, xmax, ymin, ymax = camera.view_bounds()
        w_span = xmax - xmin
        h_span = ymax - ymin

        intensity = 1.0 if self.flare_active else (0.55 if self.flare_warning else 0.25)
        col = (
            int(255 * intensity),
            int((170 if self.flare_active else 210) * intensity),
            int(80 * intensity),
        )
        speed = 0.65 if self.flare_active else 0.22

        for idx, (ox, oy, phase) in enumerate(self._streaks):
            # Animate streaks flowing away from primary
            t = (sim_time * speed + phase) % 1.0
            wx = xmin + ((ox * 0.5 + 0.5 + t) % 1.0) * w_span
            wy = ymin + ((oy * 0.5 + 0.5 + idx * 0.037) % 1.0) * h_span
            dx = wx - primary_pos[0]
            dy = wy - primary_pos[1]
            d = max(1e-4, math.hypot(dx, dy))
            ux, uy = dx / d, dy / d
            seg_len = (0.045 if self.flare_active else 0.025) * w_span
            p0 = camera.world_to_screen(wx, wy)
            p1 = camera.world_to_screen(wx + ux * seg_len, wy + uy * seg_len)
            pygame.draw.line(screen, col, p0, p1, 2 if self.flare_active else 1)


@dataclass
class Micrometeoroid:
    """Fast-moving debris that imparts an impulsive velocity kick on impact."""

    x: float
    y: float
    vx: float
    vy: float
    impulse: float
    radius: float
    life: float = 12.0

    def update(self, dt: float) -> None:
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt

    def draw(self, screen: "pygame.Surface", camera: Camera) -> None:
        assert pygame is not None
        sx, sy = camera.world_to_screen(self.x, self.y)
        tail = camera.world_to_screen(self.x - self.vx * 0.14, self.y - self.vy * 0.14)
        pygame.draw.line(screen, (255, 145, 70), tail, (sx, sy), 2)
        pygame.draw.circle(screen, (255, 225, 175), (sx, sy), max(3, camera.world_radius_to_px(self.radius)))


class TrojanAsteroid:
    """Asteroid orbiting near L4 or L5 following genuine CR3BP dynamics."""

    def __init__(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        radius: float = 0.028,
        seed: int = 0,
    ) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.radius = float(radius)
        self.trail: deque[Tuple[float, float]] = deque(maxlen=90)
        self._trail_accum = 0.0
        rng = random.Random(seed)
        self.shape_offsets = [rng.uniform(0.75, 1.2) for _ in range(8)]
        self.rot_angle = rng.uniform(0.0, math.tau)
        self.rot_speed = rng.uniform(-1.5, 1.5)

    def step(self, system: CR3BPSystem, dt: float) -> None:
        self.x, self.y, self.vx, self.vy = system.step_rk4(
            self.x, self.y, self.vx, self.vy, dt
        )
        self.rot_angle += self.rot_speed * dt
        self._trail_accum += dt
        if self._trail_accum >= 0.05:
            self._trail_accum = 0.0
            self.trail.append((self.x, self.y))

    def draw(self, screen: "pygame.Surface", camera: Camera) -> None:
        assert pygame is not None
        if len(self.trail) >= 2:
            pts = [camera.world_to_screen(px, py) for px, py in self.trail]
            pygame.draw.lines(screen, (95, 78, 72), False, pts, 1)

        cx, cy = camera.world_to_screen_f(self.x, self.y)
        r_px = max(5, camera.world_radius_to_px(self.radius))
        poly = []
        n = len(self.shape_offsets)
        for i, mult in enumerate(self.shape_offsets):
            ang = self.rot_angle + (i / n) * math.tau
            poly.append(
                (int(round(cx + math.cos(ang) * r_px * mult)),
                 int(round(cy + math.sin(ang) * r_px * mult)))
            )
        pygame.draw.polygon(screen, (135, 118, 108), poly)
        pygame.draw.polygon(screen, (195, 175, 155), poly, 1)

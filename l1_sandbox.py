"""
l1_sandbox.py - Minimal CR3BP L1 particle simulator.

Click anywhere to drop a test mass in the rotating frame and watch how it
moves around M1, M2, and the L1 saddle point.

Controls:
    Left Click         : Drop a particle with zero initial velocity
    Left Drag & Release: Drop a particle with initial velocity
    Right Click / L    : Drop a particle right at L1
    C                  : Clear all particles
    ESC                : Quit
"""

from __future__ import annotations

import math
import pygame

from solve_l1 import solve_l1

WIDTH, HEIGHT = 800, 600
FPS = 60

MU = 0.05               # Mass ratio m2 / (m1 + m2)
SCALE = 450.0           # Pixels per unit length
CENTER = (0.45, 0.0)    # World coordinate at screen center
DT = 0.008              # Simulation time step per frame
SOFTENING_SQ = 1e-4     # Prevents division by zero very close to M1/M2


def world_to_screen(x: float, y: float) -> tuple[int, int]:
    sx = int(WIDTH / 2 + (x - CENTER[0]) * SCALE)
    sy = int(HEIGHT / 2 - (y - CENTER[1]) * SCALE)
    return sx, sy


def screen_to_world(sx: int, sy: int) -> tuple[float, float]:
    x = CENTER[0] + (sx - WIDTH / 2) / SCALE
    y = CENTER[1] - (sy - HEIGHT / 2) / SCALE
    return x, y


def acceleration(x: float, y: float, vx: float, vy: float) -> tuple[float, float]:
    """CR3BP acceleration in the rotating frame."""
    dx1 = x + MU
    dx2 = x - (1.0 - MU)
    r1_sq = dx1 * dx1 + y * y + SOFTENING_SQ
    r2_sq = dx2 * dx2 + y * y + SOFTENING_SQ
    r1_cub = r1_sq * math.sqrt(r1_sq)
    r2_cub = r2_sq * math.sqrt(r2_sq)

    ax = 2.0 * vy + x - (1.0 - MU) * dx1 / r1_cub - MU * dx2 / r2_cub
    ay = -2.0 * vx + y - (1.0 - MU) * y / r1_cub - MU * y / r2_cub
    return ax, ay


def step_rk4(x: float, y: float, vx: float, vy: float, dt: float) -> tuple[float, float, float, float]:
    ax1, ay1 = acceleration(x, y, vx, vy)
    ax2, ay2 = acceleration(x + 0.5 * dt * vx, y + 0.5 * dt * vy, vx + 0.5 * dt * ax1, vy + 0.5 * dt * ay1)
    ax3, ay3 = acceleration(
        x + 0.5 * dt * (vx + 0.5 * dt * ax1),
        y + 0.5 * dt * (vy + 0.5 * dt * ay1),
        vx + 0.5 * dt * ax2,
        vy + 0.5 * dt * ay2,
    )
    ax4, ay4 = acceleration(
        x + dt * (vx + 0.5 * dt * ax2),
        y + dt * (vy + 0.5 * dt * ay2),
        vx + dt * ax3,
        vy + dt * ay3,
    )

    nx = x + (dt / 6.0) * (vx + 2 * (vx + 0.5 * dt * ax1) + 2 * (vx + 0.5 * dt * ax2) + (vx + dt * ax3))
    ny = y + (dt / 6.0) * (vy + 2 * (vy + 0.5 * dt * ay1) + 2 * (vy + 0.5 * dt * ay2) + (vy + dt * ay3))
    nvx = vx + (dt / 6.0) * (ax1 + 2 * ax2 + 2 * ax3 + ax4)
    nvy = vy + (dt / 6.0) * (ay1 + 2 * ay2 + 2 * ay3 + ay4)
    return nx, ny, nvx, nvy


class Particle:
    def __init__(self, x: float, y: float, vx: float = 0.0, vy: float = 0.0) -> None:
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.trail: list[tuple[float, float]] = [(x, y)]
        self.alive = True

    def update(self) -> None:
        # 2 substeps per frame for smooth, accurate motion
        for _ in range(2):
            self.x, self.y, self.vx, self.vy = step_rk4(
                self.x, self.y, self.vx, self.vy, DT * 0.5
            )
            # Stop if it crashes into M1 or M2, or flies far away
            if math.hypot(self.x + MU, self.y) < 0.04:
                self.alive = False
                return
            if math.hypot(self.x - (1.0 - MU), self.y) < 0.02:
                self.alive = False
                return
            if math.hypot(self.x, self.y) > 4.0:
                self.alive = False
                return

        self.trail.append((self.x, self.y))
        if len(self.trail) > 400:
            self.trail.pop(0)


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("CR3BP L1 - Click to Drop Particle")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("monospace", 14)

    x_l1 = solve_l1(MU)
    particles: list[Particle] = []
    drag_start: tuple[int, int] | None = None

    running = True
    while running:
        clock.tick(FPS)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_c:
                    particles.clear()
                elif event.key == pygame.K_l:
                    particles.append(Particle(x_l1, 0.0, 0.0, 0.0))
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    drag_start = event.pos
                elif event.button == 3:
                    particles.append(Particle(x_l1, 0.0, 0.0, 0.0))
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and drag_start is not None:
                wx, wy = screen_to_world(*drag_start)
                ex, ey = screen_to_world(*event.pos)
                # Dragging gives initial velocity; a simple click gives (0, 0)
                vx = (ex - wx) * 1.5
                vy = (ey - wy) * 1.5
                particles.append(Particle(wx, wy, vx, vy))
                drag_start = None

        for p in particles:
            if p.alive:
                p.update()

        # Draw
        screen.fill((0, 0, 0))

        # Primary M1 and Secondary M2
        pygame.draw.circle(screen, (80, 150, 255), world_to_screen(-MU, 0.0), 18)
        pygame.draw.circle(screen, (230, 170, 80), world_to_screen(1.0 - MU, 0.0), 9)

        # L1 marker (green cross)
        lx, ly = world_to_screen(x_l1, 0.0)
        pygame.draw.line(screen, (0, 255, 120), (lx - 6, ly), (lx + 6, ly), 2)
        pygame.draw.line(screen, (0, 255, 120), (lx, ly - 6), (lx, ly + 6), 2)
        screen.blit(font.render("L1", True, (0, 255, 120)), (lx + 8, ly - 16))

        # Drag velocity arrow preview
        if drag_start is not None:
            pygame.draw.line(screen, (255, 255, 100), drag_start, pygame.mouse.get_pos(), 1)

        # Particles and trails
        for p in particles:
            if len(p.trail) >= 2:
                pts = [world_to_screen(tx, ty) for tx, ty in p.trail]
                pygame.draw.lines(screen, (120, 220, 255), False, pts, 1)
            color = (255, 255, 255) if p.alive else (140, 80, 80)
            pygame.draw.circle(screen, color, world_to_screen(p.x, p.y), 4)

        # Minimal help text
        msg = "Left Click: Drop particle (Drag for velocity) | Right Click / L: Drop at L1 | C: Clear | ESC: Quit"
        screen.blit(font.render(msg, True, (180, 180, 180)), (12, HEIGHT - 24))

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()

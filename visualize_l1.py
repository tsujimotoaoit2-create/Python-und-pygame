"""
visualize_l1.py - Interactive Pygame visualizer for the L1 Lagrange point
in the Circular Restricted Three-Body Problem (CR3BP).

Top panel:
    Rotating-frame x-y view showing primary M1, secondary M2, barycenter,
    and the solved L1 equilibrium point with distances r1 and r2.

Bottom panel:
    1D effective potential U_eff(x) = -Omega(x, 0) along the x-axis,
    clearly illustrating that L1 sits at a local maximum (unstable saddle).

Controls:
    LEFT / RIGHT (or A / D) : Decrease / Increase mass ratio mu
    UP / DOWN               : Fine-adjust mu
    1 - 4                   : Preset systems (Sun-Earth, Earth-Moon, mu=0.05, Binary)
    ESC                     : Quit
"""

from __future__ import annotations

import pygame

from solve_l1 import force_balance_l1, solve_l1


def effective_potential_x(x: float, mu: float) -> float:
    """Effective potential U_eff(x) = -Omega(x, 0) along the x-axis."""
    r1 = abs(x + mu)
    r2 = abs(x - (1.0 - mu))
    if r1 < 1e-4 or r2 < 1e-4:
        return -1e6
    return -(0.5 * x * x + (1.0 - mu) / r1 + mu / r2)


class L1Visualizer:
    WIDTH = 1000
    HEIGHT = 680
    FPS = 60

    # World x-range shown horizontally in both panels
    X_MIN = -0.55
    X_MAX = 1.35

    PRESETS = [
        ("Sun - Earth (mu = 3.00e-6)", 3.00348e-6),
        ("Earth - Moon (mu = 0.01215)", 0.0121505856),
        ("Exaggerated (mu = 0.05)", 0.05),
        ("Binary Star (mu = 0.25)", 0.25),
    ]

    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("CR3BP L1 Lagrange Point Visualizer")
        self.screen = pygame.display.set_mode((self.WIDTH, self.HEIGHT))
        self.clock = pygame.time.Clock()

        self.font_xs = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 12)
        self.font_sm = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 14)
        self.font_md = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 18, bold=True)
        self.font_lg = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 22, bold=True)

        self.mu = 0.0121505856  # Start with Earth-Moon
        self.preset_label = "Earth - Moon (mu = 0.01215)"

    def world_x_to_px(self, x: float) -> int:
        margin_l, margin_r = 70, 50
        usable_w = self.WIDTH - margin_l - margin_r
        t = (x - self.X_MIN) / (self.X_MAX - self.X_MIN)
        return int(round(margin_l + t * usable_w))

    def handle_events(self, dt: float) -> bool:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False
                elif event.key == pygame.K_1:
                    self.preset_label, self.mu = self.PRESETS[0]
                elif event.key == pygame.K_2:
                    self.preset_label, self.mu = self.PRESETS[1]
                elif event.key == pygame.K_3:
                    self.preset_label, self.mu = self.PRESETS[2]
                elif event.key == pygame.K_4:
                    self.preset_label, self.mu = self.PRESETS[3]

        keys = pygame.key.get_pressed()
        changed = False
        # Multiplicative adjustment feels smooth across tiny (1e-6) to large (0.45) mu
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            self.mu = min(0.49, self.mu * (1.0 + 1.4 * dt) + 0.0005 * dt)
            changed = True
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            self.mu = max(1e-6, self.mu / (1.0 + 1.4 * dt))
            changed = True
        if keys[pygame.K_UP]:
            self.mu = min(0.49, self.mu + 0.01 * dt)
            changed = True
        if keys[pygame.K_DOWN]:
            self.mu = max(1e-6, self.mu - 0.01 * dt)
            changed = True
        if changed:
            self.preset_label = "Custom"

        return True

    def draw(self) -> None:
        self.screen.fill((10, 14, 24))

        mu = self.mu
        x_m1 = -mu
        x_m2 = 1.0 - mu
        x_l1 = solve_l1(mu)
        r1 = x_l1 - x_m1
        r2 = x_m2 - x_l1
        residual = force_balance_l1(x_l1, mu)

        # Layout regions
        top_y = 200          # y-center of the 2D orbital axis view
        graph_top = 345
        graph_bottom = 615
        graph_left = 70
        graph_right = self.WIDTH - 50

        # ------------------------------------------------------------------
        # Header & Info
        # ------------------------------------------------------------------
        title = self.font_lg.render(
            "Three-Body Problem: L1 Lagrange Point", True, (130, 225, 255)
        )
        self.screen.blit(title, (24, 16))

        info = (
            f"Preset: {self.preset_label}   |   mu = {mu:.6g}   |   "
            f"x_L1 = {x_l1:.6f}   |   r1 = {r1:.5f},  r2 = {r2:.5f}   |   "
            f"residual = {residual:.1e}"
        )
        self.screen.blit(self.font_sm.render(info, True, (215, 225, 240)), (24, 50))

        # ------------------------------------------------------------------
        # Top Panel: Rotating-Frame 2D View (M1, M2, Barycenter, L1)
        # ------------------------------------------------------------------
        # Horizontal x-axis
        pygame.draw.line(
            self.screen, (55, 70, 98), (graph_left, top_y), (graph_right, top_y), 1
        )
        # Vertical guide at barycenter (x = 0)
        px_origin = self.world_x_to_px(0.0)
        pygame.draw.line(
            self.screen, (45, 58, 82), (px_origin, 95), (px_origin, graph_bottom), 1
        )
        self.screen.blit(
            self.font_xs.render("Barycenter (0, 0)", True, (120, 140, 175)),
            (px_origin - 52, 95),
        )

        # Vertical guide connecting L1 in top view to the peak in bottom potential graph
        px_l1 = self.world_x_to_px(x_l1)
        for y in range(top_y, graph_bottom, 8):
            pygame.draw.line(self.screen, (75, 195, 145), (px_l1, y), (px_l1, min(graph_bottom, y + 4)), 1)

        px_m1 = self.world_x_to_px(x_m1)
        px_m2 = self.world_x_to_px(x_m2)

        # Dimension lines for r1 and r2
        dim_y = top_y + 56
        pygame.draw.line(self.screen, (110, 175, 235), (px_m1, dim_y), (px_l1, dim_y), 2)
        pygame.draw.line(self.screen, (235, 175, 110), (px_l1, dim_y), (px_m2, dim_y), 2)
        for px in (px_m1, px_l1, px_m2):
            pygame.draw.line(self.screen, (160, 180, 210), (px, dim_y - 6), (px, dim_y + 6), 1)

        lbl_r1 = self.font_xs.render(f"r1 = {r1:.4f}", True, (130, 195, 255))
        lbl_r2 = self.font_xs.render(f"r2 = {r2:.4f}", True, (255, 195, 130))
        self.screen.blit(lbl_r1, ((px_m1 + px_l1) // 2 - lbl_r1.get_width() // 2, dim_y + 8))
        self.screen.blit(lbl_r2, ((px_l1 + px_m2) // 2 - lbl_r2.get_width() // 2, dim_y + 8))

        # Primary M1
        r_m1 = max(14, int(28 * (1.0 - mu) ** 0.35))
        pygame.draw.circle(self.screen, (75, 155, 250), (px_m1, top_y), r_m1)
        pygame.draw.circle(self.screen, (210, 235, 255), (px_m1, top_y), r_m1, 2)
        m1_lbl = self.font_sm.render(f"M1 (1-mu)", True, (150, 205, 255))
        self.screen.blit(m1_lbl, (px_m1 - m1_lbl.get_width() // 2, top_y - r_m1 - 22))

        # Secondary M2
        r_m2 = max(7, int(28 * (mu ** 0.35)))
        pygame.draw.circle(self.screen, (235, 175, 95), (px_m2, top_y), r_m2)
        pygame.draw.circle(self.screen, (255, 235, 195), (px_m2, top_y), r_m2, 2)
        m2_lbl = self.font_sm.render("M2 (mu)", True, (255, 210, 145))
        self.screen.blit(m2_lbl, (px_m2 - m2_lbl.get_width() // 2, top_y - r_m2 - 22))

        # L1 marker (bright green cross + ring)
        pygame.draw.circle(self.screen, (80, 250, 165), (px_l1, top_y), 10, 2)
        pygame.draw.line(self.screen, (80, 250, 165), (px_l1 - 7, top_y - 7), (px_l1 + 7, top_y + 7), 2)
        pygame.draw.line(self.screen, (80, 250, 165), (px_l1 - 7, top_y + 7), (px_l1 + 7, top_y - 7), 2)
        l1_lbl = self.font_md.render("L1", True, (95, 255, 175))
        self.screen.blit(l1_lbl, (px_l1 - l1_lbl.get_width() // 2, top_y - 36))

        # ------------------------------------------------------------------
        # Bottom Panel: 1D Effective Potential U_eff(x) = -Omega(x, 0)
        # ------------------------------------------------------------------
        graph_rect = pygame.Rect(
            graph_left, graph_top, graph_right - graph_left, graph_bottom - graph_top
        )
        pygame.draw.rect(self.screen, (14, 20, 34), graph_rect)
        pygame.draw.rect(self.screen, (60, 82, 118), graph_rect, 1)

        g_title = self.font_sm.render(
            "Effective Potential along x-axis:  U_eff(x) = -Omega(x, 0)   (L1 = local maximum / saddle)",
            True,
            (175, 200, 230),
        )
        self.screen.blit(g_title, (graph_left + 10, graph_top + 8))

        u_l1 = effective_potential_x(x_l1, mu)
        u_max = u_l1 + 0.35
        u_min = u_l1 - 2.6

        def u_to_py(u: float) -> int:
            t = (u - u_min) / (u_max - u_min)
            return int(round(graph_bottom - t * (graph_bottom - graph_top)))

        # Draw U_eff(x) curve in continuous segments (skip singularities at M1 and M2)
        segment: list[tuple[int, int]] = []
        samples = 420
        for i in range(samples + 1):
            wx = self.X_MIN + (self.X_MAX - self.X_MIN) * (i / samples)
            if abs(wx - x_m1) < 0.015 or abs(wx - x_m2) < 0.012:
                if len(segment) >= 2:
                    pygame.draw.lines(self.screen, (115, 195, 255), False, segment, 2)
                segment = []
                continue
            u_val = effective_potential_x(wx, mu)
            if u_val < u_min or u_val > u_max:
                if len(segment) >= 2:
                    pygame.draw.lines(self.screen, (115, 195, 255), False, segment, 2)
                segment = []
                continue
            segment.append((self.world_x_to_px(wx), u_to_py(u_val)))
        if len(segment) >= 2:
            pygame.draw.lines(self.screen, (115, 195, 255), False, segment, 2)

        # Highlight L1 peak on the potential curve
        py_l1 = u_to_py(u_l1)
        pygame.draw.circle(self.screen, (90, 255, 170), (px_l1, py_l1), 6)
        pygame.draw.circle(self.screen, (255, 255, 255), (px_l1, py_l1), 6, 1)
        peak_lbl = self.font_xs.render(
            f"L1 peak (U_eff = {u_l1:.4f})", True, (110, 255, 180)
        )
        lbl_x = min(graph_right - peak_lbl.get_width() - 8, px_l1 + 10)
        self.screen.blit(peak_lbl, (lbl_x, max(graph_top + 28, py_l1 - 18)))

        # Footer controls
        controls = (
            "[LEFT / RIGHT or A / D] Adjust mu   "
            "[UP / DOWN] Fine mu   "
            "[1] Sun-Earth   [2] Earth-Moon   [3] mu=0.05   [4] Binary   [ESC] Quit"
        )
        c_surf = self.font_xs.render(controls, True, (165, 185, 210))
        self.screen.blit(c_surf, ((self.WIDTH - c_surf.get_width()) // 2, self.HEIGHT - 34))

        pygame.display.flip()

    def run(self) -> None:
        running = True
        while running:
            dt = min(0.05, self.clock.tick(self.FPS) / 1000.0)
            running = self.handle_events(dt)
            self.draw()
        pygame.quit()


if __name__ == "__main__":
    L1Visualizer().run()

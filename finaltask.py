"""
finaltask.py - Station-Keeping (Lagrange Point Survival Puzzle)

Operate a JWST-inspired space telescope in the rotating frame of the
Circular Restricted Three-Body Problem (CR3BP). Balance gravity, centrifugal
force, and the Coriolis effect against solar wind flares, micrometeoroids,
and Trojan asteroids using limited RCS Delta-V.

Run:
    python3 finaltask.py
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

import pygame

from library import (
    CR3BPSystem,
    Camera,
    Micrometeoroid,
    PotentialFieldRenderer,
    SolarWindDisturbance,
    Spacecraft,
    TrojanAsteroid,
)


# =============================================================================
# Stage Definitions
# =============================================================================

@dataclass
class StageConfig:
    index: int
    title: str
    subtitle: str
    description: str
    mu: float
    primary_name: str
    secondary_name: str
    primary_color: Tuple[int, int, int]
    secondary_color: Tuple[int, int, int]
    primary_radius: float
    secondary_radius: float
    target_lpoint: str
    target_radius: float
    hold_seconds: float
    start_lpoint: str
    start_offset: Tuple[float, float]
    use_lyapunov_vel: bool
    start_vel: Tuple[float, float]
    delta_v_max: float
    thrust_accel: float
    sim_rate: float
    camera_center: Tuple[float, float]
    camera_scale: float
    max_escape_dist: float
    solar_base: float
    solar_flare: float
    flare_interval: float
    meteor_interval: float
    trojan_count: int


def build_stages() -> List[StageConfig]:
    return [
        StageConfig(
            index=1,
            title="STAGE 1: EARTH-MOON L1",
            subtitle="Saddle Point Training",
            description=(
                "Maintain a halo orbit inside the L1 zone for 35s. "
                "L1 is a saddle point: small radial errors grow rapidly!"
            ),
            mu=0.035,
            primary_name="Earth",
            secondary_name="Moon",
            primary_color=(70, 155, 245),
            secondary_color=(195, 200, 210),
            primary_radius=0.075,
            secondary_radius=0.032,
            target_lpoint="L1",
            target_radius=0.16,
            hold_seconds=35.0,
            start_lpoint="L1",
            start_offset=(-0.035, 0.0),
            use_lyapunov_vel=True,
            start_vel=(0.0, 0.0),
            delta_v_max=0.95,
            thrust_accel=0.45,
            sim_rate=0.34,
            camera_center=(0.76, 0.0),
            camera_scale=720.0,
            max_escape_dist=0.95,
            solar_base=0.008,
            solar_flare=0.0,
            flare_interval=20.0,
            meteor_interval=0.0,
            trojan_count=0,
        ),
        StageConfig(
            index=2,
            title="STAGE 2: SUN-EARTH L2",
            subtitle="JWST Halo Survival",
            description=(
                "Hold station at L2 for 50s while surviving solar wind flares "
                "and micrometeoroid impacts with limited Delta-V."
            ),
            mu=0.025,
            primary_name="Sun",
            secondary_name="Earth",
            primary_color=(255, 205, 85),
            secondary_color=(75, 165, 250),
            primary_radius=0.09,
            secondary_radius=0.034,
            target_lpoint="L2",
            target_radius=0.17,
            hold_seconds=50.0,
            start_lpoint="L2",
            start_offset=(0.032, 0.0),
            use_lyapunov_vel=True,
            start_vel=(0.0, 0.0),
            delta_v_max=0.90,
            thrust_accel=0.48,
            sim_rate=0.34,
            camera_center=(1.08, 0.0),
            camera_scale=700.0,
            max_escape_dist=1.05,
            solar_base=0.012,
            solar_flare=0.065,
            flare_interval=13.5,
            meteor_interval=10.5,
            trojan_count=0,
        ),
        StageConfig(
            index=3,
            title="STAGE 3: L4 -> L5 TROJAN TRANSIT",
            subtitle="Advanced Asteroid Navigation",
            description=(
                "Navigate from L4 to L5 while dodging Trojan asteroids orbiting "
                "the stable triangular ridges, then hold L5 for 15s."
            ),
            mu=0.026,  # < critical mu (~0.03852) so L4/L5 Trojans are genuinely stable
            primary_name="Sun",
            secondary_name="Jupiter",
            primary_color=(255, 200, 80),
            secondary_color=(225, 155, 105),
            primary_radius=0.085,
            secondary_radius=0.042,
            target_lpoint="L5",
            target_radius=0.22,
            hold_seconds=15.0,
            start_lpoint="L4",
            start_offset=(-0.05, -0.06),
            use_lyapunov_vel=False,
            start_vel=(0.06, -0.18),
            delta_v_max=1.75,
            thrust_accel=0.58,
            sim_rate=0.45,
            camera_center=(0.30, 0.0),
            camera_scale=305.0,
            max_escape_dist=2.6,
            solar_base=0.006,
            solar_flare=0.0,
            flare_interval=20.0,
            meteor_interval=0.0,
            trojan_count=10,
        ),
    ]


# =============================================================================
# Main Game Class
# =============================================================================

class StationKeepingGame:
    SCREEN_W = 1200
    SCREEN_H = 760
    FPS = 60

    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("Station-Keeping: Lagrange Point Survival")
        self.screen = pygame.display.set_mode((self.SCREEN_W, self.SCREEN_H))
        self.clock = pygame.time.Clock()

        # Fonts (clean monospace/sans fallback available on all OSes)
        self.font_xs = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 12)
        self.font_sm = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 14)
        self.font_md = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 18, bold=True)
        self.font_lg = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 28, bold=True)
        self.font_xl = pygame.font.SysFont("menlo,consolas,dejavusansmono,monospace", 38, bold=True)

        self.stages = build_stages()
        self.stage_idx = 0
        self.show_zvc = True
        self.camera_mode = 0  # 0: stage target, 1: follow craft, 2: full system
        self.time_warp = 1
        self.paused = False
        self.show_briefing = True

        self.load_stage(0)

    def load_stage(self, idx: int, show_briefing: bool = True) -> None:
        self.stage_idx = idx % len(self.stages)
        cfg = self.stages[self.stage_idx]
        self.cfg = cfg
        self.system = CR3BPSystem(cfg.mu)
        self.field_renderer = PotentialFieldRenderer(self.system, cols=124, rows=78)
        self.camera = Camera(
            self.SCREEN_W, self.SCREEN_H, cfg.camera_center, cfg.camera_scale
        )
        self.camera_mode = 0

        # Place spacecraft near starting Lagrange point
        sx0, sy0 = self.system.lagrange_points[cfg.start_lpoint]
        x0 = sx0 + cfg.start_offset[0]
        y0 = sy0 + cfg.start_offset[1]
        if cfg.use_lyapunov_vel:
            vx0, vy0 = self.system.lyapunov_initial_velocity(
                cfg.start_lpoint, cfg.start_offset[0]
            )
            # Slight intentional perturbation so player must actively station-keep
            vx0 += 0.004
            vy0 *= 0.96
        else:
            vx0, vy0 = cfg.start_vel

        self.craft = Spacecraft(
            x0, y0, vx0, vy0,
            delta_v_max=cfg.delta_v_max,
            thrust_accel=cfg.thrust_accel,
        )

        self.solar_wind = SolarWindDisturbance(
            base_strength=cfg.solar_base,
            flare_strength=cfg.solar_flare,
            flare_interval=cfg.flare_interval,
        )
        self.meteors: List[Micrometeoroid] = []
        self.meteor_timer = cfg.meteor_interval * 0.7 if cfg.meteor_interval > 0 else 0.0

        # Spawn Trojan asteroids on genuine tadpole orbits around L4 & L5
        self.trojans: List[TrojanAsteroid] = []
        if cfg.trojan_count > 0:
            self._spawn_trojans(cfg.trojan_count)

        self.state = "PLAYING"  # PLAYING, CLEARED, FAILED
        self.fail_reason = ""
        self.hold_timer = 0.0
        self.elapsed_real = 0.0
        self.sim_time = 0.0
        self.in_target_zone = False
        self.alert_text = ""
        self.alert_timer = 0.0
        self.alert_color = (255, 190, 90)
        self.time_warp = 1
        self.paused = False
        self.show_briefing = show_briefing
        self._predicted_path: List[Tuple[float, float]] = []

    def _spawn_trojans(self, count: int) -> None:
        """Create Trojan asteroids around L4 and L5 in stable tadpole orbits."""
        rng = random.Random(101 + self.cfg.index)
        l4 = self.system.lagrange_points["L4"]
        l5 = self.system.lagrange_points["L5"]
        for i in range(count):
            center = l4 if i % 2 == 0 else l5
            # Small angular offset along the unit circle + tiny radial perturbation
            ang_base = math.atan2(center[1], center[0] + self.system.mu)
            ang = ang_base + rng.uniform(-0.42, 0.42)
            rad = 1.0 + rng.uniform(-0.045, 0.045)
            ax = -self.system.mu + rad * math.cos(ang)
            ay = rad * math.sin(ang)
            # Small initial velocity tangent to tadpole libration
            vx = rng.uniform(-0.045, 0.045)
            vy = rng.uniform(-0.045, 0.045)
            # Ensure not spawning right on top of player's start position
            if math.hypot(ax - self.craft.x, ay - self.craft.y) < 0.22:
                ax += 0.22
            self.trojans.append(
                TrojanAsteroid(ax, ay, vx, vy, radius=rng.uniform(0.024, 0.036), seed=i * 17 + 3)
            )

    def _set_alert(
        self, text: str, duration: float = 2.5, color: Tuple[int, int, int] = (255, 180, 70)
    ) -> None:
        self.alert_text = text
        self.alert_timer = duration
        self.alert_color = color

    def _spawn_meteor(self) -> None:
        """Spawn a micrometeoroid aimed near the spacecraft's neighborhood."""
        ang = random.uniform(0.0, math.tau)
        dist = 0.45
        mx = self.craft.x + math.cos(ang) * dist
        my = self.craft.y + math.sin(ang) * dist
        # Aim near craft with small scatter so player can dodge or brace
        aim_x = self.craft.x + random.uniform(-0.045, 0.045)
        aim_y = self.craft.y + random.uniform(-0.045, 0.045)
        dx, dy = aim_x - mx, aim_y - my
        d = max(1e-4, math.hypot(dx, dy))
        speed = random.uniform(0.32, 0.46)
        self.meteors.append(
            Micrometeoroid(
                x=mx,
                y=my,
                vx=(dx / d) * speed,
                vy=(dy / d) * speed,
                impulse=random.uniform(0.045, 0.075),
                radius=0.011,
            )
        )
        self._set_alert("MICROMETEOROID DETECTED", 2.0, (255, 160, 85))

    def _apply_camera_mode(self) -> None:
        if self.camera_mode == 0:
            self.camera.cx, self.camera.cy = self.cfg.camera_center
            self.camera.scale = self.cfg.camera_scale
        elif self.camera_mode == 1:
            self.camera.cx, self.camera.cy = self.craft.x, self.craft.y
        elif self.camera_mode == 2:
            self.camera.cx, self.camera.cy = 0.30, 0.0
            self.camera.scale = 300.0

    def handle_events(self) -> bool:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                k = event.key
                if k == pygame.K_ESCAPE:
                    return False
                if self.show_briefing:
                    if k in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_h):
                        self.show_briefing = False
                    continue

                if k == pygame.K_h:
                    self.show_briefing = True
                elif k == pygame.K_SPACE:
                    if self.state == "PLAYING":
                        self.paused = not self.paused
                    elif self.state == "CLEARED":
                        self.load_stage(self.stage_idx + 1)
                    elif self.state == "FAILED":
                        self.load_stage(self.stage_idx, show_briefing=False)
                elif k == pygame.K_RETURN:
                    if self.state == "CLEARED":
                        self.load_stage(self.stage_idx + 1)
                    elif self.state == "FAILED":
                        self.load_stage(self.stage_idx, show_briefing=False)
                elif k == pygame.K_r:
                    self.load_stage(self.stage_idx, show_briefing=False)
                elif k == pygame.K_1:
                    self.load_stage(0)
                elif k == pygame.K_2:
                    self.load_stage(1)
                elif k == pygame.K_3:
                    self.load_stage(2)
                elif k == pygame.K_c:
                    self.show_zvc = not self.show_zvc
                elif k == pygame.K_v:
                    self.camera_mode = (self.camera_mode + 1) % 3
                    self._apply_camera_mode()
                elif k == pygame.K_z:
                    self.camera.scale = min(1400.0, self.camera.scale * 1.18)
                elif k == pygame.K_x:
                    self.camera.scale = max(180.0, self.camera.scale / 1.18)
                elif k == pygame.K_LEFTBRACKET:
                    self.time_warp = max(1, self.time_warp // 2)
                elif k == pygame.K_RIGHTBRACKET:
                    self.time_warp = min(4, self.time_warp * 2)
                elif k == pygame.K_t:
                    self.time_warp = 1 if self.time_warp == 4 else self.time_warp * 2
            elif event.type == pygame.MOUSEWHEEL:
                if event.y > 0:
                    self.camera.scale = min(1400.0, self.camera.scale * 1.12)
                elif event.y < 0:
                    self.camera.scale = max(180.0, self.camera.scale / 1.12)
        return True

    def update(self, real_dt: float) -> None:
        if self.show_briefing or self.paused or self.state != "PLAYING":
            return

        if self.alert_timer > 0.0:
            self.alert_timer = max(0.0, self.alert_timer - real_dt)

        # Read thrust controls
        keys = pygame.key.get_pressed()
        dir_x = 0.0
        dir_y = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            dir_x -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            dir_x += 1.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            dir_y += 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            dir_y -= 1.0
        fine_mode = bool(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])

        # Advance simulation in substeps for accurate RK4 integration
        total_real = real_dt * self.time_warp
        sim_dt_total = total_real * self.cfg.sim_rate
        substeps = 4 * self.time_warp
        sub_real = total_real / substeps
        sub_sim = sim_dt_total / substeps

        for _ in range(substeps):
            self.elapsed_real += sub_real
            self.sim_time += sub_sim

            # Update solar wind
            was_flare = self.solar_wind.flare_active
            self.solar_wind.update(sub_real)
            if self.solar_wind.flare_active and not was_flare:
                self._set_alert("SOLAR FLARE ACTIVE - COUNTER THRUST!", 3.5, (255, 130, 60))

            sw_ax, sw_ay = self.solar_wind.acceleration_at(
                self.craft.x, self.craft.y, self.system.p1
            )
            rcs_ax, rcs_ay = self.craft.apply_rcs(dir_x, dir_y, sub_sim, fine_mode)

            self.craft.x, self.craft.y, self.craft.vx, self.craft.vy = self.system.step_rk4(
                self.craft.x,
                self.craft.y,
                self.craft.vx,
                self.craft.vy,
                sub_sim,
                ext_ax=sw_ax + rcs_ax,
                ext_ay=sw_ay + rcs_ay,
            )
            self.craft.update_visuals(sub_sim)

            # Update Trojans
            for ast in self.trojans:
                ast.step(self.system, sub_sim)
                if math.hypot(ast.x - self.craft.x, ast.y - self.craft.y) < ast.radius + 0.014:
                    self.state = "FAILED"
                    self.fail_reason = "Collided with a Trojan asteroid!"
                    return

            # Update Micrometeoroids
            if self.cfg.meteor_interval > 0.0:
                self.meteor_timer -= sub_real
                if self.meteor_timer <= 0.0:
                    self.meteor_timer = self.cfg.meteor_interval * random.uniform(0.75, 1.3)
                    self._spawn_meteor()

            alive_meteors: List[Micrometeoroid] = []
            for m in self.meteors:
                m.update(sub_sim)
                if math.hypot(m.x - self.craft.x, m.y - self.craft.y) < m.radius + 0.018:
                    # Impart impulsive kick along meteor velocity
                    spd = max(1e-4, math.hypot(m.vx, m.vy))
                    self.craft.vx += (m.vx / spd) * m.impulse
                    self.craft.vy += (m.vy / spd) * m.impulse
                    self.craft.hit_flash = 0.45
                    self._set_alert("MICROMETEOROID IMPACT! ORBIT PERTURBED", 2.8, (255, 95, 95))
                    continue
                if m.life > 0.0:
                    alive_meteors.append(m)
            self.meteors = alive_meteors

            # Check body collisions
            d1 = math.hypot(self.craft.x - self.system.p1[0], self.craft.y - self.system.p1[1])
            d2 = math.hypot(self.craft.x - self.system.p2[0], self.craft.y - self.system.p2[1])
            if d1 < self.cfg.primary_radius:
                self.state = "FAILED"
                self.fail_reason = f"Fell into {self.cfg.primary_name}!"
                return
            if d2 < self.cfg.secondary_radius:
                self.state = "FAILED"
                self.fail_reason = f"Impacted {self.cfg.secondary_name}!"
                return

            # Check target zone & escape
            tx, ty = self.system.lagrange_points[self.cfg.target_lpoint]
            dist_target = math.hypot(self.craft.x - tx, self.craft.y - ty)
            self.in_target_zone = dist_target <= self.cfg.target_radius
            if self.in_target_zone:
                self.hold_timer += sub_real
                if self.hold_timer >= self.cfg.hold_seconds:
                    self.hold_timer = self.cfg.hold_seconds
                    self.state = "CLEARED"
                    return
            else:
                # Slowly decay progress on Stage 1/2 if drifting outside, or hold steady on transit
                if self.cfg.start_lpoint == self.cfg.target_lpoint:
                    self.hold_timer = max(0.0, self.hold_timer - sub_real * 0.4)

            if dist_target > self.cfg.max_escape_dist and self.cfg.start_lpoint == self.cfg.target_lpoint:
                self.state = "FAILED"
                self.fail_reason = "Drifted too far from station-keeping zone!"
                return
            if math.hypot(self.craft.x, self.craft.y) > 2.8:
                self.state = "FAILED"
                self.fail_reason = "Ejected from the binary system!"
                return

        # Smooth camera follow if in follow mode
        if self.camera_mode == 1:
            self.camera.cx += (self.craft.x - self.camera.cx) * min(1.0, real_dt * 6.0)
            self.camera.cy += (self.craft.y - self.camera.cy) * min(1.0, real_dt * 6.0)

        # Compute unpowered trajectory preview
        sw_ax, sw_ay = self.solar_wind.acceleration_at(
            self.craft.x, self.craft.y, self.system.p1
        )
        self._predicted_path = self.system.predict_trajectory(
            self.craft.x,
            self.craft.y,
            self.craft.vx,
            self.craft.vy,
            dt=0.032,
            steps=75,
            ext_ax=sw_ax,
            ext_ay=sw_ay,
            stop_r1=self.cfg.primary_radius,
            stop_r2=self.cfg.secondary_radius,
        )

    # -------------------------------------------------------------------------
    # Rendering
    # -------------------------------------------------------------------------

    def draw(self) -> None:
        craft_c = self.system.jacobi_constant(
            self.craft.x, self.craft.y, self.craft.vx, self.craft.vy
        )
        self.field_renderer.draw(
            self.screen, self.camera, craft_jacobi=craft_c, show_zvc=self.show_zvc
        )

        # Solar wind visual streaks
        self.solar_wind.draw(self.screen, self.camera, self.system.p1, self.sim_time)

        # Draw target station-keeping zone
        self._draw_target_zone()

        # Draw all Lagrange point markers (L1-L5)
        self._draw_lagrange_markers()

        # Draw primary and secondary celestial bodies
        self._draw_celestial_bodies()

        # Draw Trojan asteroids
        for ast in self.trojans:
            ast.draw(self.screen, self.camera)

        # Draw trajectory prediction (dotted curve)
        self._draw_trajectory_preview()

        # Draw micrometeoroids
        for m in self.meteors:
            m.draw(self.screen, self.camera)

        # Draw spacecraft
        self.craft.draw(self.screen, self.camera, self.system.p1)

        # Draw HUD & overlays
        self._draw_hud(craft_c)

        if self.show_briefing:
            self._draw_briefing_overlay()
        elif self.paused:
            self._draw_center_modal(
                "PAUSED",
                "Press SPACE to resume, R to restart, or 1-3 to switch stages.",
                (140, 215, 255),
            )
        elif self.state == "CLEARED":
            dv_pct = 100.0 * self.craft.delta_v / max(1e-6, self.craft.delta_v_max)
            self._draw_center_modal(
                "STATION-KEEPING COMPLETE!",
                f"Remaining Delta-V: {dv_pct:.1f}%  |  SPACE/ENTER: Next Stage  |  R: Replay",
                (100, 245, 165),
            )
        elif self.state == "FAILED":
            self._draw_center_modal(
                "MISSION FAILED",
                f"{self.fail_reason}  |  Press R or SPACE to retry.",
                (255, 110, 110),
            )

        pygame.display.flip()

    def _draw_target_zone(self) -> None:
        tx, ty = self.system.lagrange_points[self.cfg.target_lpoint]
        cx, cy = self.camera.world_to_screen(tx, ty)
        r_px = self.camera.world_radius_to_px(self.cfg.target_radius)

        # Translucent halo ring
        ring_surf = pygame.Surface((r_px * 2 + 6, r_px * 2 + 6), pygame.SRCALPHA)
        fill_col = (55, 225, 145, 32) if self.in_target_zone else (245, 195, 75, 22)
        border_col = (80, 245, 165, 185) if self.in_target_zone else (245, 200, 90, 150)
        pygame.draw.circle(ring_surf, fill_col, (r_px + 3, r_px + 3), r_px)
        pygame.draw.circle(ring_surf, border_col, (r_px + 3, r_px + 3), r_px, 2)
        self.screen.blit(ring_surf, (cx - r_px - 3, cy - r_px - 3))

        # Dashed outer warning ring for Stage 1/2
        if self.cfg.start_lpoint == self.cfg.target_lpoint:
            r_warn = int(r_px * 1.45)
            pygame.draw.circle(self.screen, (75, 65, 95), (cx, cy), r_warn, 1)

    def _draw_lagrange_markers(self) -> None:
        for name, (lx, ly) in self.system.lagrange_points.items():
            sx, sy = self.camera.world_to_screen(lx, ly)
            if -40 <= sx <= self.SCREEN_W + 40 and -40 <= sy <= self.SCREEN_H + 40:
                is_target = name == self.cfg.target_lpoint
                col = (110, 255, 180) if is_target else (140, 165, 205)
                sz = 7 if is_target else 5
                pygame.draw.line(self.screen, col, (sx - sz, sy - sz), (sx + sz, sy + sz), 2 if is_target else 1)
                pygame.draw.line(self.screen, col, (sx - sz, sy + sz), (sx + sz, sy - sz), 2 if is_target else 1)
                lbl = self.font_xs.render(name, True, col)
                self.screen.blit(lbl, (sx + 8, sy - 14))

    def _draw_celestial_bodies(self) -> None:
        bodies = [
            (self.system.p1, self.cfg.primary_radius, self.cfg.primary_color, self.cfg.primary_name),
            (self.system.p2, self.cfg.secondary_radius, self.cfg.secondary_color, self.cfg.secondary_name),
        ]
        for (bx, by), rad, col, name in bodies:
            sx, sy = self.camera.world_to_screen(bx, by)
            r_px = max(6, self.camera.world_radius_to_px(rad))
            if -r_px - 40 <= sx <= self.SCREEN_W + r_px + 40 and -r_px - 40 <= sy <= self.SCREEN_H + r_px + 40:
                # Soft atmospheric / solar glow
                glow_r = int(r_px * 1.7)
                glow = pygame.Surface((glow_r * 2 + 2, glow_r * 2 + 2), pygame.SRCALPHA)
                pygame.draw.circle(glow, (*col, 42), (glow_r + 1, glow_r + 1), glow_r)
                pygame.draw.circle(glow, (*col, 85), (glow_r + 1, glow_r + 1), int(r_px * 1.25))
                self.screen.blit(glow, (sx - glow_r - 1, sy - glow_r - 1))

                pygame.draw.circle(self.screen, col, (sx, sy), r_px)
                pygame.draw.circle(self.screen, (255, 255, 255), (sx, sy), r_px, 1)
                lbl = self.font_xs.render(name, True, (220, 230, 245))
                self.screen.blit(lbl, (sx - lbl.get_width() // 2, sy + r_px + 5))

    def _draw_trajectory_preview(self) -> None:
        pts = self._predicted_path
        if len(pts) < 3:
            return
        tx, ty = self.system.lagrange_points[self.cfg.target_lpoint]
        r_lim = self.cfg.target_radius
        n = len(pts)
        for i in range(1, n - 1, 2):
            p0 = self.camera.world_to_screen(pts[i][0], pts[i][1])
            p1 = self.camera.world_to_screen(pts[i + 1][0], pts[i + 1][1])
            fade = 1.0 - (i / n)
            inside = math.hypot(pts[i][0] - tx, pts[i][1] - ty) <= r_lim
            if inside:
                col = (int(90 * fade), int(230 * fade), int(185 * fade))
            else:
                col = (int(240 * fade), int(155 * fade), int(80 * fade))
            pygame.draw.line(self.screen, col, p0, p1, 1)

    def _draw_hud(self, craft_c: float) -> None:
        # Top-Left: Mission Panel
        panel_l = pygame.Surface((380, 118), pygame.SRCALPHA)
        panel_l.fill((10, 16, 30, 195))
        pygame.draw.rect(panel_l, (60, 110, 155, 180), panel_l.get_rect(), 1, border_radius=6)
        self.screen.blit(panel_l, (14, 14))

        self.screen.blit(self.font_md.render(self.cfg.title, True, (130, 225, 255)), (26, 22))
        self.screen.blit(self.font_xs.render(self.cfg.subtitle, True, (175, 195, 220)), (26, 46))

        # Station-Keeping Hold Bar
        prog = min(1.0, self.hold_timer / max(1e-6, self.cfg.hold_seconds))
        status_txt = "IN ZONE" if self.in_target_zone else "OUTSIDE ZONE"
        status_col = (95, 245, 165) if self.in_target_zone else (255, 185, 85)
        lbl = self.font_sm.render(
            f"HOLD {self.cfg.target_lpoint}: {self.hold_timer:4.1f} / {self.cfg.hold_seconds:.0f}s  [{status_txt}]",
            True,
            status_col,
        )
        self.screen.blit(lbl, (26, 70))

        bar_rect = pygame.Rect(26, 94, 352, 14)
        pygame.draw.rect(self.screen, (25, 38, 58), bar_rect, border_radius=4)
        fill_w = int(bar_rect.width * prog)
        if fill_w > 0:
            pygame.draw.rect(
                self.screen,
                (75, 230, 155) if self.in_target_zone else (225, 175, 65),
                (bar_rect.x, bar_rect.y, fill_w, bar_rect.height),
                border_radius=4,
            )
        pygame.draw.rect(self.screen, (90, 130, 170), bar_rect, 1, border_radius=4)

        # Top-Right: Telemetry & Delta-V Panel
        panel_r = pygame.Surface((320, 132), pygame.SRCALPHA)
        panel_r.fill((10, 16, 30, 195))
        pygame.draw.rect(panel_r, (60, 110, 155, 180), panel_r.get_rect(), 1, border_radius=6)
        rx = self.SCREEN_W - 334
        self.screen.blit(panel_r, (rx, 14))

        dv_ratio = self.craft.delta_v / max(1e-6, self.craft.delta_v_max)
        dv_col = (100, 235, 255) if dv_ratio > 0.25 else (255, 95, 95)
        self.screen.blit(
            self.font_sm.render(f"DELTA-V FUEL: {dv_ratio * 100:5.1f}%", True, dv_col),
            (rx + 12, 22),
        )
        dv_bar = pygame.Rect(rx + 12, 43, 294, 13)
        pygame.draw.rect(self.screen, (25, 38, 58), dv_bar, border_radius=4)
        if dv_ratio > 0:
            pygame.draw.rect(
                self.screen, dv_col, (dv_bar.x, dv_bar.y, int(dv_bar.width * dv_ratio), dv_bar.height), border_radius=4
            )
        pygame.draw.rect(self.screen, (90, 130, 170), dv_bar, 1, border_radius=4)

        speed = math.hypot(self.craft.vx, self.craft.vy)
        keys = pygame.key.get_pressed()
        fine = keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]
        cam_names = ("TARGET", "FOLLOW", "SYSTEM")

        self.screen.blit(
            self.font_xs.render(f"JACOBI C : {craft_c:7.4f}   SPEED: {speed:6.4f}", True, (190, 210, 235)),
            (rx + 12, 66),
        )
        self.screen.blit(
            self.font_xs.render(
                f"WARP: {self.time_warp}x   CAM: {cam_names[self.camera_mode]}   ZVC: {'ON' if self.show_zvc else 'OFF'}",
                True,
                (170, 195, 220),
            ),
            (rx + 12, 86),
        )
        rcs_txt = "RCS: FINE (28%)" if fine else "RCS: NORMAL (100%)"
        rcs_col = (155, 255, 200) if fine else (160, 185, 210)
        self.screen.blit(self.font_xs.render(rcs_txt, True, rcs_col), (rx + 12, 106))

        # Top-Center: Dynamic Alert Banner
        banner_text = ""
        banner_col = (255, 190, 90)
        if self.alert_timer > 0.0:
            banner_text = self.alert_text
            banner_col = self.alert_color
        elif self.solar_wind.flare_warning:
            banner_text = f"SOLAR FLARE INCOMING ({self.solar_wind.timer:.1f}s)"
            banner_col = (255, 195, 70)
        elif self.solar_wind.flare_active:
            banner_text = f"SOLAR FLARE ACTIVE ({self.solar_wind.timer:.1f}s)"
            banner_col = (255, 110, 70)

        if banner_text:
            txt_surf = self.font_md.render(banner_text, True, banner_col)
            bw = txt_surf.get_width() + 30
            bx = (self.SCREEN_W - bw) // 2
            banner = pygame.Surface((bw, 36), pygame.SRCALPHA)
            banner.fill((28, 16, 16, 205))
            pygame.draw.rect(banner, (*banner_col, 220), banner.get_rect(), 2, border_radius=6)
            self.screen.blit(banner, (bx, 18))
            self.screen.blit(txt_surf, (bx + 15, 26))

        # Bottom Controls Bar
        bar = pygame.Surface((self.SCREEN_W, 30), pygame.SRCALPHA)
        bar.fill((8, 12, 24, 210))
        self.screen.blit(bar, (0, self.SCREEN_H - 30))
        controls = (
            "[WASD/Arrows] RCS Burn   [Shift] Fine Burn   [T] Time Warp   "
            "[Z/X/Wheel] Zoom   [V] Camera   [C] Toggle ZVC   [R] Retry   [1-3] Stage   [H] Help"
        )
        c_surf = self.font_xs.render(controls, True, (165, 185, 210))
        self.screen.blit(c_surf, ((self.SCREEN_W - c_surf.get_width()) // 2, self.SCREEN_H - 22))

    def _draw_briefing_overlay(self) -> None:
        dim = pygame.Surface((self.SCREEN_W, self.SCREEN_H), pygame.SRCALPHA)
        dim.fill((4, 8, 18, 175))
        self.screen.blit(dim, (0, 0))

        box_w, box_h = 740, 390
        bx = (self.SCREEN_W - box_w) // 2
        by = (self.SCREEN_H - box_h) // 2
        box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        box.fill((12, 20, 38, 240))
        pygame.draw.rect(box, (95, 175, 235, 220), box.get_rect(), 2, border_radius=10)
        self.screen.blit(box, (bx, by))

        y = by + 26
        t1 = self.font_lg.render(self.cfg.title, True, (125, 230, 255))
        self.screen.blit(t1, (bx + 32, y))
        y += 38
        t2 = self.font_md.render(self.cfg.subtitle, True, (245, 210, 110))
        self.screen.blit(t2, (bx + 32, y))
        y += 36

        # Wrap description
        words = self.cfg.description.split()
        line = ""
        for w in words:
            test = (line + " " + w).strip()
            if self.font_sm.size(test)[0] > box_w - 64:
                self.screen.blit(self.font_sm.render(line, True, (220, 232, 245)), (bx + 32, y))
                y += 22
                line = w
            else:
                line = test
        if line:
            self.screen.blit(self.font_sm.render(line, True, (220, 232, 245)), (bx + 32, y))
            y += 32

        tips = [
            "PHYSICS GUIDE (Rotating Frame CR3BP):",
            " - Background contours show the Roche Potential (Zero-Velocity Curves).",
            " - L1 & L2 are saddle points: use gentle pulses to stay on the ridge.",
            " - The Coriolis force bends moving objects clockwise in the rotating frame.",
            " - Follow the dotted trajectory preview & hold SHIFT for fine RCS burns.",
            " - Bright cyan contour = your craft's live Zero-Velocity Curve (toggle: C).",
        ]
        for idx, tip in enumerate(tips):
            col = (140, 225, 195) if idx == 0 else (185, 205, 225)
            self.screen.blit(self.font_xs.render(tip, True, col), (bx + 32, y))
            y += 22

        prompt = self.font_md.render("Press SPACE or ENTER to Launch", True, (110, 255, 175))
        self.screen.blit(prompt, (bx + (box_w - prompt.get_width()) // 2, by + box_h - 46))

    def _draw_center_modal(
        self, title: str, subtitle: str, accent: Tuple[int, int, int]
    ) -> None:
        box_w, box_h = 720, 145
        bx = (self.SCREEN_W - box_w) // 2
        by = (self.SCREEN_H - box_h) // 2
        box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        box.fill((10, 16, 30, 232))
        pygame.draw.rect(box, (*accent, 230), box.get_rect(), 2, border_radius=10)
        self.screen.blit(box, (bx, by))

        t1 = self.font_xl.render(title, True, accent)
        t2 = self.font_sm.render(subtitle, True, (225, 235, 245))
        self.screen.blit(t1, (bx + (box_w - t1.get_width()) // 2, by + 26))
        self.screen.blit(t2, (bx + (box_w - t2.get_width()) // 2, by + 88))

    def run(self) -> None:
        running = True
        while running:
            real_dt = min(0.05, self.clock.tick(self.FPS) / 1000.0)
            running = self.handle_events()
            self.update(real_dt)
            self.draw()
        pygame.quit()


if __name__ == "__main__":
    StationKeepingGame().run()

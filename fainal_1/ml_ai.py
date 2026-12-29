import os
import numpy as np
import torch
import torch.nn as nn
import pygame
import Library as spm


class PolicyNet(nn.Module):
    def __init__(self, obs_dim=28, hidden_dim=256):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(obs_dim, hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, 2),
            nn.Tanh(),
        )

    def forward(self, obs):
        return self.net(obs)


class RLAIController:
    def __init__(
        self,
        policy: PolicyNet,
        world,
        ai_mallet,
        planet1,
        planet2,
        max_speed=11.5,
        action_smoothing=1.0,
        blackholes=None,
    ):
        self.policy = policy.eval()
        self.world = world
        self.ai = ai_mallet
        self.planet1 = planet1
        self.planet2 = planet2
        self.blackholes = list(blackholes) if blackholes is not None else list(getattr(ai_mallet, "blackholes", []))
        self.max_speed = max_speed
        self.action_smoothing = max(0.05, min(1.0, float(action_smoothing)))
        self._smooth_dir = pygame.Vector2(0, 0)

    def _predict_gravity_intercept(self, puck):
        """惑星・ブラックホールの重力と上下壁反射を考慮した到達Y・到達ステップ予測"""
        sim_dt = self.world.dt
        _, h = self.world.size
        sim_pos = pygame.Vector2(puck.pos)
        sim_vel = pygame.Vector2(puck.vel)
        planets = [p for p in (self.planet1, self.planet2) if p is not None]
        sim_angles = [p.angle for p in planets]
        r = getattr(puck, "radius", 12.0)
        defense_x = getattr(self.ai, "defense_x", self.ai.pos.x)
        max_steps = getattr(self.ai, "lookahead_steps", 60)

        for step in range(1, max_steps + 1):
            total_accel = pygame.Vector2(0, 0)
            for idx, pl in enumerate(planets):
                sim_angles[idx] += pl.angular_speed * sim_dt
                sim_planet_pos = pl.get_pos_at_angle(sim_angles[idx])
                total_accel += pl.compute_gravity_accel(sim_pos, sim_planet_pos)
            for bh in self.blackholes:
                total_accel += bh.compute_gravity_accel(sim_pos)

            sim_vel += total_accel * sim_dt
            if sim_vel.length_squared() > 18.0 * 18.0:
                sim_vel.scale_to_length(18.0)
            sim_pos += sim_vel * sim_dt

            if sim_pos.y < r:
                sim_pos.y = r
                sim_vel.y *= -1
            elif sim_pos.y > h - r:
                sim_pos.y = h - r
                sim_vel.y *= -1

            if sim_pos.x >= defense_x:
                return sim_pos.y, step / float(max_steps)

        return sim_pos.y, 1.0

    def get_obs(self) -> np.ndarray:
        w, h = self.world.size
        v_scale = 20.0
        puck = self.ai.puck  # 再生成後も常に最新のパックを参照
        p_pos = puck.pos
        p_vel = puck.vel
        pl_pos1 = self.planet1.get_pos_at_angle(self.planet1.angle)
        pl_pos2 = self.planet2.get_pos_at_angle(self.planet2.angle)

        # 上下壁反射だけを考慮した直線到達Y予測
        r = getattr(puck, "radius", 12.0)
        span = max(1.0, h - 2.0 * r)
        if p_vel.x > 0.5 and p_pos.x < self.ai.pos.x:
            t_hit = min((self.ai.pos.x - p_pos.x) / p_vel.x, 120.0)
            y_unbounded = (p_pos.y - r) + p_vel.y * t_hit
            mod = y_unbounded % (2.0 * span)
            y_proj = r + (2.0 * span - mod if mod > span else mod)
        elif p_vel.x > 0.5 and p_pos.x >= self.ai.pos.x:
            # ゴールライン際でパックがわずかに後ろへ抜けても中央へ戻らず追い切る
            y_proj = p_pos.y
        else:
            y_proj = h * 0.5

        in_right_half = 1.0 if p_pos.x >= w * 0.5 else 0.0

        # 重力・壁反射込みの到達予測と現在重力加速度
        if in_right_half > 0.5 or (p_vel.x > 0.5 and p_pos.x >= w * 0.25):
            y_grav, t_grav = self._predict_gravity_intercept(puck)
        else:
            y_grav, t_grav = h * 0.5, 1.0

        grav_acc = (
            self.planet1.compute_gravity_accel(p_pos, pl_pos1)
            + self.planet2.compute_gravity_accel(p_pos, pl_pos2)
        )
        bh_rel = [0.0, 0.0, 0.0, 0.0]
        for idx, bh in enumerate(self.blackholes[:2]):
            grav_acc += bh.compute_gravity_accel(p_pos)
            bh_rel[idx * 2] = (bh.pos.x - p_pos.x) / w
            bh_rel[idx * 2 + 1] = (bh.pos.y - p_pos.y) / h

        return np.array([
            self.ai.pos.x / w, self.ai.pos.y / h,
            self.ai.vel.x / v_scale, self.ai.vel.y / v_scale,
            p_pos.x / w, p_pos.y / h,
            p_vel.x / v_scale, p_vel.y / v_scale,
            (pl_pos1.x - p_pos.x) / w, (pl_pos1.y - p_pos.y) / h,
            np.cos(self.planet1.angle), np.sin(self.planet1.angle),
            (pl_pos2.x - p_pos.x) / w, (pl_pos2.y - p_pos.y) / h,
            np.cos(self.planet2.angle), np.sin(self.planet2.angle),
            # AIから見たパックの相対座標
            (p_pos.x - self.ai.pos.x) / w, (p_pos.y - self.ai.pos.y) / h,
            # 右コート判定・直線反射予測とのY差分
            in_right_half, (y_proj - self.ai.pos.y) / h,
            # 重力込みの到達Y差分・到達時間・現在重力加速度・ブラックホール相対座標
            (y_grav - self.ai.pos.y) / h, t_grav,
            grav_acc.x / 5.0, grav_acc.y / 5.0,
            bh_rel[0], bh_rel[1], bh_rel[2], bh_rel[3],
        ], dtype=np.float32)

    def step_mallet(self):
        puck = self.ai.puck
        if not (puck and puck.is_alive):
            return

        obs = torch.from_numpy(self.get_obs()).unsqueeze(0)
        with torch.no_grad():
            act = self.policy(obs).squeeze(0).numpy()

        move_dir = pygame.Vector2(float(act[0]), float(act[1]))
        # 右側の防衛ライン（defense_x）寄りに構えて裏側への回り込み・自爆を防ぐ
        max_x = self.world.size[0] - self.ai.radius2 - self.ai.max_x_margin
        if puck.pos.x > self.ai.pos.x:
            target_x = max_x
        else:
            target_x = self.ai.defense_x
        dx = target_x - self.ai.pos.x
        if abs(dx) > 1.0:
            move_dir.x = max(-1.0, min(1.0, dx / max(1.0, self.max_speed)))
        else:
            move_dir.x = 0.0

        if move_dir.length() > 1.0:
            move_dir.normalize_ip()

        # 人間らしい反応の遅れ・慣性（1.0 で即応、小さいほど切り返しが緩やか）
        a = self.action_smoothing
        self._smooth_dir = self._smooth_dir * (1.0 - a) + move_dir * a

        next_pos = self.ai.pos + self._smooth_dir * (self.max_speed * self.world.dt)
        next_pos = self.ai._clamp_to_right_half(next_pos)
        self.ai.move_and_resolve(next_pos)


class MLAIMallet(spm.AIMallet):
    """AIMallet の代わりに main.py にそのまま差し込める機械学習版マレット"""

    def __init__(
        self,
        home_pos,
        defense_x,
        planet1,
        planet2,
        world,
        puck,
        model_path="policy.pth",
        max_speed=11.5,
        action_smoothing=1.0,
        max_x_margin=20,
        blackholes=None,
    ):
        super().__init__(
            home_pos=home_pos,
            defense_x=defense_x,
            planet1=planet1,
            planet2=planet2,
            world=world,
            puck=puck,
            max_speed=max_speed,
            max_x_margin=max_x_margin,
            blackholes=blackholes,
        )
        self.policy = PolicyNet()

        # 学習済みの重みファイルがあれば読み込む
        if model_path and os.path.exists(model_path):
            try:
                state_dict = torch.load(model_path, map_location="cpu", weights_only=True)
                self.policy.load_state_dict(state_dict)
                print(f"[ML-AI] モデルを読み込みました: {model_path}")
            except RuntimeError as e:
                print(
                    f"[ML-AI] 重みファイルの形状が一致しないためスキップしました（train_ai.py で再学習してください）: {e}"
                )
        else:
            print("[ML-AI] 重みファイルが見つからないため、未学習の重みで動作します")

        self.controller = RLAIController(
            policy=self.policy,
            world=world,
            ai_mallet=self,
            planet1=planet1,
            planet2=planet2,
            max_speed=max_speed,
            action_smoothing=action_smoothing,
            blackholes=blackholes,
        )

    def update(self):
        # ルールベースの update() を上書きし、ニューラルネットの推論で動かす
        self.controller.step_mallet()

    def draw(self, screen):
        # デバッグ用のオレンジ点（ルールベースの予測点）は不要なので本体だけ描画
        spm.BaseMallet.draw(self, screen)
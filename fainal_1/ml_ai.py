import os
import numpy as np
import torch
import torch.nn as nn
import pygame
import Library as spm


class PolicyNet(nn.Module):
    def __init__(self, obs_dim=20, hidden_dim=256):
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
    ):
        self.policy = policy.eval()
        self.world = world
        self.ai = ai_mallet
        self.planet1 = planet1
        self.planet2 = planet2
        self.max_speed = max_speed
        self.action_smoothing = max(0.05, min(1.0, float(action_smoothing)))
        self._smooth_dir = pygame.Vector2(0, 0)

    def get_obs(self) -> np.ndarray:
        w, h = self.world.size
        v_scale = 20.0
        puck = self.ai.puck  # 再生成後も常に最新のパックを参照
        p_pos = puck.pos
        p_vel = puck.vel
        pl_pos1 = self.planet1.get_pos_at_angle(self.planet1.angle)
        pl_pos2 = self.planet2.get_pos_at_angle(self.planet2.angle)

        # 上下壁反射だけを考慮した直線到達Y予測（重力補正はNNが学習）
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
        ], dtype=np.float32)

    def step_mallet(self):
        puck = self.ai.puck
        if not (puck and puck.is_alive):
            return

        obs = torch.from_numpy(self.get_obs()).unsqueeze(0)
        with torch.no_grad():
            act = self.policy(obs).squeeze(0).numpy()

        move_dir = pygame.Vector2(float(act[0]), float(act[1]))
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
    ):
        super().__init__(
            home_pos=home_pos,
            defense_x=defense_x,
            planet1=planet1,
            planet2=planet2,
            world=world,
            puck=puck,
            max_speed=max_speed,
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
        )

    def update(self):
        # ルールベースの update() を上書きし、ニューラルネットの推論で動かす
        self.controller.step_mallet()

    def draw(self, screen):
        # デバッグ用のオレンジ点（ルールベースの予測点）は不要なので本体だけ描画
        spm.BaseMallet.draw(self, screen)
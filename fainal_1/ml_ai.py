import os
import numpy as np
import torch
import torch.nn as nn
import pygame
import Library as spm


class PolicyNet(nn.Module):
    def __init__(self, obs_dim=12, hidden_dim=128):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(obs_dim, hidden_dim),
            nn.Tanh(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.Tanh(),
            nn.Linear(hidden_dim, 2),
            nn.Tanh(),
        )

    def forward(self, obs):
        return self.net(obs)


class RLAIController:
    def __init__(self, policy: PolicyNet, world, ai_mallet, planet, max_speed=9.0):
        self.policy = policy.eval()
        self.world = world
        self.ai = ai_mallet
        self.planet = planet
        self.max_speed = max_speed

    def get_obs(self) -> np.ndarray:
        w, h = self.world.size
        v_scale = 20.0
        puck = self.ai.puck  # 再生成後も常に最新のパックを参照
        p_pos = puck.pos
        p_vel = puck.vel
        pl_pos = self.planet.get_pos_at_angle(self.planet.angle)
        return np.array([
            self.ai.pos.x / w, self.ai.pos.y / h,
            self.ai.vel.x / v_scale, self.ai.vel.y / v_scale,
            p_pos.x / w, p_pos.y / h,
            p_vel.x / v_scale, p_vel.y / v_scale,
            (pl_pos.x - p_pos.x) / w, (pl_pos.y - p_pos.y) / h,
            np.cos(self.planet.angle), np.sin(self.planet.angle),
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

        next_pos = self.ai.pos + move_dir * (self.max_speed * self.world.dt)
        next_pos = self.ai._clamp_to_right_half(next_pos)
        self.ai.move_and_resolve(next_pos)


class MLAIMallet(spm.AIMallet):
    """AIMallet の代わりに main.py にそのまま差し込める機械学習版マレット"""

    def __init__(
        self,
        home_pos,
        defense_x,
        planet,
        world,
        puck,
        model_path="policy.pth",
        max_speed=9.0,
    ):
        super().__init__(
            home_pos=home_pos,
            defense_x=defense_x,
            planet=planet,
            world=world,
            puck=puck,
            max_speed=max_speed,
        )
        self.policy = PolicyNet()

        # 学習済みの重みファイルがあれば読み込む
        if model_path and os.path.exists(model_path):
            state_dict = torch.load(model_path, map_location="cpu", weights_only=True)
            self.policy.load_state_dict(state_dict)
            print(f"[ML-AI] モデルを読み込みました: {model_path}")
        else:
            print("[ML-AI] 重みファイルが見つからないため、未学習の重みで動作します")

        self.controller = RLAIController(
            policy=self.policy,
            world=world,
            ai_mallet=self,
            planet=planet,
            max_speed=max_speed,
        )

    def update(self):
        # ルールベースの update() を上書きし、ニューラルネットの推論で動かす
        self.controller.step_mallet()

    def draw(self, screen):
        # デバッグ用のオレンジ点（ルールベースの予測点）は不要なので本体だけ描画
        spm.BaseMallet.draw(self, screen)
import math
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame

import Library as spm
from main import AppMain
from ml_ai import PolicyNet, RLAIController


class ScriptedOpponent(spm.BaseMallet):
    """評価・強化学習用の左側対戦相手（PlayerMallet の代わり）"""

    def __init__(self, pos, world, puck, max_speed=8.0, rng=None):
        super().__init__(
            pos=pos,
            radius1=35,
            radius2=10,
            color="cyan",
            world=world,
            puck=puck,
        )
        self.home_pos = pygame.Vector2(pos)
        self.max_speed = max_speed
        self.rng = rng or random.Random()
        self.aim_offset = 0.0
        self.frame_counter = 0

    def update(self):
        if not (self.puck and self.puck.is_alive):
            return

        self.frame_counter += 1
        if self.frame_counter % 20 == 0:
            self.aim_offset = self.rng.uniform(-22.0, 22.0)

        w, h = self.world.size
        p_pos = pygame.Vector2(self.puck.pos)
        p_vel = pygame.Vector2(self.puck.vel)

        if p_pos.x < w * 0.55 or p_vel.x < 0:
            target_x = min(w // 2 - self.radius2 - 20, max(100.0, p_pos.x - 10.0))
            if p_pos.x < self.pos.x:
                target_x = max(self.radius2 + 20, p_pos.x - 24.0)
            target_y = p_pos.y + self.aim_offset
        else:
            target_x = self.home_pos.x
            target_y = self.home_pos.y

        target_x = max(self.radius2 + 10, min(w // 2 - self.radius2 - 10, target_x))
        target_y = max(self.radius1, min(h - self.radius1, target_y))
        target = pygame.Vector2(target_x, target_y)

        to_target = target - self.pos
        dist = to_target.length()
        step = self.max_speed * self.world.dt
        if dist > 1.0:
            next_pos = self.pos + to_target.normalize() * min(dist, step)
        else:
            next_pos = self.pos

        self.move_and_resolve(next_pos)


class ControlledAIMallet(spm.AIMallet):
    """RL 環境から外部アクションで制御する AI マレット（物理更新順を main.py と完全一致させる）"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pending_action = np.zeros(2, dtype=np.float32)

    def set_action(self, act: np.ndarray):
        self._pending_action = np.asarray(act, dtype=np.float32)

    def update(self):
        if not (self.puck and self.puck.is_alive):
            return
        move_dir = pygame.Vector2(
            float(self._pending_action[0]), float(self._pending_action[1])
        )
        if move_dir.length() > 1.0:
            move_dir.normalize_ip()
        next_pos = self.pos + move_dir * (self.max_speed * self.world.dt)
        next_pos = self._clamp_to_right_half(next_pos)
        self.move_and_resolve(next_pos)


class AirHockeyRLEnv:
    """Air Hockey 強化学習・評価用ヘッドレス環境（2惑星+2ブラックホール・obs_dim=28）"""

    obs_dim = 28
    act_dim = 2

    def __init__(self, max_steps=600, use_rule_ai=False, seed=None, edge_shot_prob=0.0):
        self.max_steps = max_steps
        self.use_rule_ai = use_rule_ai
        self.edge_shot_prob = edge_shot_prob
        self.rng = random.Random(seed)

        self.app = AppMain()
        self.opponent = self._install_opponent()
        self.ai = self._install_ai(use_rule_ai=use_rule_ai)
        self.obs_helper = RLAIController(
            policy=PolicyNet(obs_dim=self.obs_dim),
            world=self.app.world,
            ai_mallet=self.ai,
            planet1=self.app.planet1,
            planet2=self.app.planet2,
            max_speed=self.ai.max_speed,
            blackholes=getattr(self.app, "blackholes", None),
        )

        self.steps = 0
        self.hit_cooldown = 0
        self.prev_action = np.zeros(self.act_dim, dtype=np.float32)

    def _install_opponent(self):
        old_player = self.app.player
        opp = ScriptedOpponent(
            pos=(120, self.app.height // 2),
            world=self.app.world,
            puck=self.app.puck,
            max_speed=8.0,
            rng=self.rng,
        )
        if old_player in self.app.actor_list:
            idx = self.app.actor_list.index(old_player)
            self.app.actor_list[idx] = opp
        else:
            self.app.actor_list.append(opp)
        self.app.player = opp
        return opp

    def _install_ai(self, use_rule_ai: bool):
        old_ai = self.app.ai
        ai_cls = spm.AIMallet if use_rule_ai else ControlledAIMallet
        ai = ai_cls(
            home_pos=old_ai.home_pos,
            defense_x=old_ai.defense_x,
            planet1=self.app.planet1,
            planet2=self.app.planet2,
            world=self.app.world,
            puck=self.app.puck,
            max_speed=old_ai.max_speed,
            lookahead_steps=getattr(old_ai, "lookahead_steps", 60),
            min_x_margin=getattr(old_ai, "min_x_margin", 20),
            max_x_margin=getattr(old_ai, "max_x_margin", 20),
            blackholes=getattr(self.app, "blackholes", None),
        )
        if old_ai in self.app.actor_list:
            idx = self.app.actor_list.index(old_ai)
            self.app.actor_list[idx] = ai
        else:
            self.app.actor_list.append(ai)
        self.app.ai = ai
        return ai

    def _ensure_live_puck(self):
        self.app.actor_list[:] = [
            a for a in self.app.actor_list if not isinstance(a, spm.PointMass)
        ]
        puck = self.app.factory.create_puck((self.app.width // 2, self.app.height // 2))
        self.app.puck = puck
        self.app.planet1.puck = puck
        self.app.planet2.puck = puck
        for bh in getattr(self.app, "blackholes", ()):
            bh.puck = puck
        self.app.player.puck = puck
        self.app.ai.puck = puck
        self.app.actor_list.append(puck)
        return puck

    def get_obs(self) -> np.ndarray:
        if not (self.app.puck and self.app.puck.is_alive):
            return np.zeros(self.obs_dim, dtype=np.float32)
        return self.obs_helper.get_obs()

    def reset(self, seed=None) -> np.ndarray:
        if seed is not None:
            self.rng.seed(seed)

        w, h = self.app.world.size
        self.steps = 0
        self.hit_cooldown = 0
        self.prev_action = np.zeros(self.act_dim, dtype=np.float32)
        self.app.respawn_timer = 0
        self.app.warp_cooldown = 0
        self.app.score_counter.mypoint = 0
        self.app.score_counter.enemypoint = 0

        # 2つの惑星の初期角度をランダム化
        for pl in (self.app.planet1, self.app.planet2):
            pl.angle = self.rng.uniform(0.0, 2.0 * math.pi)
            pl.pos = pl.get_pos_at_angle(pl.angle)

        # マレット初期化
        self.ai.pos = pygame.Vector2(self.ai.home_pos)
        self.ai.prev_pos = pygame.Vector2(self.ai.home_pos)
        self.ai.vel = pygame.Vector2(0, 0)
        self.ai.target_pos = pygame.Vector2(self.ai.home_pos)
        self.ai.frame_counter = 1

        self.opponent.pos = pygame.Vector2(self.opponent.home_pos)
        self.opponent.prev_pos = pygame.Vector2(self.opponent.home_pos)
        self.opponent.vel = pygame.Vector2(0, 0)
        self.opponent.frame_counter = 0

        # パック初期化（edge_shot_prob の確率で上下端・壁バウンドの厳しいショットを出題）
        puck = self._ensure_live_puck()
        r = puck.radius
        if self.edge_shot_prob > 0.0 and self.rng.random() < self.edge_shot_prob:
            ai_y = self.rng.uniform(220.0, h - 220.0)
            self.ai.pos = pygame.Vector2(self.ai.defense_x, ai_y)
            self.ai.prev_pos = pygame.Vector2(self.ai.defense_x, ai_y)
            top_side = self.rng.random() < 0.5
            shot_type = self.rng.random()
            if shot_type < 0.40:
                px = self.rng.uniform(w * 0.35, w * 0.49)
                py = self.rng.uniform(r + 2, 65.0) if top_side else self.rng.uniform(h - 65.0, h - r - 2)
                vx = self.rng.uniform(12.0, 18.0)
                vy = self.rng.uniform(-1.5, 1.5)
            elif shot_type < 0.75:
                px = self.rng.uniform(w * 0.38, w * 0.49)
                py = self.rng.uniform(h * 0.25, h * 0.75)
                target_y = (
                    self.rng.uniform(r + 4, 90.0)
                    if top_side
                    else self.rng.uniform(h - 90.0, h - r - 4)
                )
                vx = self.rng.uniform(11.0, 17.5)
                t_est = max(18.0, (self.ai.defense_x - px) / vx)
                vy = (target_y - py) / t_est
            else:
                px = self.rng.uniform(w * 0.35, w * 0.49)
                py = self.rng.uniform(r + 20, 200.0) if top_side else self.rng.uniform(h - 200.0, h - r - 20)
                vx = self.rng.uniform(10.0, 16.5)
                vy = self.rng.uniform(-12.0, -5.0) if top_side else self.rng.uniform(5.0, 12.0)

            vel = pygame.Vector2(vx, vy)
            if vel.length() > 18.0:
                vel.scale_to_length(18.0)
            puck.pos = pygame.Vector2(px, py)
            puck.vel = vel
        else:
            px = self.rng.uniform(w * 0.35, w * 0.65)
            py = self.rng.uniform(r + 60, h - r - 60)
            vx = self.rng.choice([-1.0, 1.0]) * self.rng.uniform(4.5, 11.0)
            vy = self.rng.uniform(-6.0, 6.0)
            puck.pos = pygame.Vector2(px, py)
            puck.vel = pygame.Vector2(vx, vy)

        return self.get_obs()

    def step(self, action):
        act = np.asarray(action, dtype=np.float32).reshape(-1)
        if act.shape[0] != self.act_dim:
            raise ValueError(f"action shape must be ({self.act_dim},), got {act.shape}")
        act = np.clip(act, -1.0, 1.0)
        norm = float(np.linalg.norm(act))
        if norm > 1.0:
            act = act / norm

        if not self.use_rule_ai:
            self.ai.set_action(act)

        prev_pos = pygame.Vector2(self.app.puck.pos)
        prev_vel = pygame.Vector2(self.app.puck.vel)
        prev_my = self.app.score_counter.mypoint
        prev_enemy = self.app.score_counter.enemypoint

        self.app.update()
        self.steps += 1

        reward = 0.0
        done = False
        outcome = "ongoing"

        if self.app.score_counter.enemypoint > prev_enemy:
            # 左ゴール（プレイヤー側）に入って AI の得点
            reward += 10.0
            done = True
            outcome = "win"
        elif self.app.score_counter.mypoint > prev_my:
            # 右ゴール（AI側）に入って AI の失点
            reward -= 10.0
            done = True
            outcome = "lose"
        elif not (self.app.puck and self.app.puck.is_alive):
            done = True
            outcome = "timeout"
        else:
            cur_pos = pygame.Vector2(self.app.puck.pos)
            cur_vel = pygame.Vector2(self.app.puck.vel)
            w, h = self.app.world.size

            # 1) パックが自分側へ向かっているとき、Y座標を合わせる動きを小さく評価
            if cur_vel.x > 0:
                prev_dy = abs(prev_pos.y - self.ai.pos.y)
                cur_dy = abs(cur_pos.y - self.ai.pos.y)
                reward += 0.005 * ((prev_dy - cur_dy) / max(1.0, self.ai.max_speed))

                # 近づいてくるのに上下端・右端の壁際に張り付き続けるのを軽く減点
                near_right_wall = (
                    self.ai.pos.x
                    >= w - self.ai.radius2 - getattr(self.ai, "max_x_margin", 20) - 8
                )
                near_y_wall = (
                    self.ai.pos.y <= self.ai.radius1 + 8
                    or self.ai.pos.y >= h - self.ai.radius1 - 8
                )
                if (
                    near_right_wall
                    and near_y_wall
                    and self.ai.radius1 + 80 < cur_pos.y < h - self.ai.radius1 - 80
                ):
                    reward -= 0.01

            # 2) AIマレット付近で左方向へ打ち返したときの補助報酬
            near_ai = cur_pos.distance_to(self.ai.pos) <= (
                self.ai.radius1 + self.ai.radius2 + self.app.puck.radius + 30
            )
            hit_left = (prev_vel.x >= -0.5 and cur_vel.x < -2.0) or (
                cur_vel.x < prev_vel.x - 2.5
            )
            if near_ai and hit_left and self.hit_cooldown == 0:
                reward += 0.3 + 0.02 * min(abs(cur_vel.x), 18.0)
                self.hit_cooldown = 15

            self.hit_cooldown = max(0, self.hit_cooldown - 1)

            # 3) 行動のガタつきを抑える平滑化ペナルティ
            if not self.use_rule_ai:
                reward -= 0.005 * float(np.sum((act - self.prev_action) ** 2))

            if self.steps >= self.max_steps:
                done = True
                outcome = "timeout"

        self.prev_action = act.copy()
        obs = self.get_obs()
        info = {"outcome": outcome, "steps": self.steps}
        return obs, float(reward), done, info

    def close(self, quit_pygame=False):
        if quit_pygame:
            pygame.quit()

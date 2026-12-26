import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame
import torch

from ml_ai import PolicyNet
from rl_env import AirHockeyRLEnv


def evaluate_rule_ai(episodes=100, seed=777, max_steps=600):
    env = AirHockeyRLEnv(max_steps=max_steps, use_rule_ai=True, seed=seed)
    wins = losses = draws = 0
    total_reward = 0.0
    dummy_act = np.zeros(AirHockeyRLEnv.act_dim, dtype=np.float32)

    for ep in range(episodes):
        env.reset(seed=seed + ep)
        done = False
        ep_reward = 0.0
        outcome = "timeout"
        while not done:
            _, reward, done, info = env.step(dummy_act)
            ep_reward += reward
            outcome = info["outcome"]

        total_reward += ep_reward
        if outcome == "win":
            wins += 1
        elif outcome == "lose":
            losses += 1
        else:
            draws += 1

    env.close()
    win_diff = (wins - losses) / max(1, episodes)
    avg_reward = total_reward / max(1, episodes)
    return wins, losses, draws, win_diff, avg_reward


def evaluate_ml_model(model_path: str, episodes=100, seed=777, max_steps=600):
    policy = PolicyNet(obs_dim=AirHockeyRLEnv.obs_dim)
    state_dict = torch.load(model_path, map_location="cpu", weights_only=True)
    policy.load_state_dict(state_dict)
    policy.eval()

    env = AirHockeyRLEnv(max_steps=max_steps, use_rule_ai=False, seed=seed)
    wins = losses = draws = 0
    total_reward = 0.0

    with torch.no_grad():
        for ep in range(episodes):
            obs = env.reset(seed=seed + ep)
            done = False
            ep_reward = 0.0
            outcome = "timeout"
            while not done:
                obs_t = torch.from_numpy(obs).unsqueeze(0)
                act = policy(obs_t).squeeze(0).numpy()
                obs, reward, done, info = env.step(act)
                ep_reward += reward
                outcome = info["outcome"]

            total_reward += ep_reward
            if outcome == "win":
                wins += 1
            elif outcome == "lose":
                losses += 1
            else:
                draws += 1

    env.close()
    win_diff = (wins - losses) / max(1, episodes)
    avg_reward = total_reward / max(1, episodes)
    return wins, losses, draws, win_diff, avg_reward


def reset_edge_shot(env: AirHockeyRLEnv, rng: random.Random):
    """実戦（人間対戦）で起きる厳しい上下端ショットを再現するテスト用リセット"""
    env.reset(seed=rng.randint(0, 10**9))
    w, h = env.app.world.size
    puck = env.app.puck
    r = puck.radius

    # AI もラリー中を想定して中央付近（y=250〜650）に配置
    ai_y = rng.uniform(250.0, 650.0)
    env.ai.pos = pygame.Vector2(env.ai.defense_x, ai_y)
    env.ai.prev_pos = pygame.Vector2(env.ai.defense_x, ai_y)

    # 上端(0)か下端(1)をランダムに選択（逆サイド狙いも含む）
    top_side = rng.random() < 0.5
    shot_type = rng.random()

    if shot_type < 0.40:
        # 1) 壁際ギリギリを這う高速ストレート（y=14〜65 or 835〜886）
        px = rng.uniform(w * 0.35, w * 0.49)
        py = rng.uniform(r + 2, 65.0) if top_side else rng.uniform(h - 65.0, h - r - 2)
        vx = rng.uniform(13.0, 18.0)
        vy = rng.uniform(-1.5, 1.5)
    elif shot_type < 0.75:
        # 2) センター付近からのコーナー直撃ショット（高角度・高速）
        px = rng.uniform(w * 0.38, w * 0.49)
        py = rng.uniform(h * 0.25, h * 0.75)
        target_y = (
            rng.uniform(r + 4, 85.0)
            if top_side
            else rng.uniform(h - 85.0, h - r - 4)
        )
        vx = rng.uniform(12.0, 17.5)
        t_est = max(18.0, (env.ai.defense_x - px) / vx)
        vy = (target_y - py) / t_est
    else:
        # 3) 上下壁での高速バンクショット
        px = rng.uniform(w * 0.35, w * 0.49)
        py = rng.uniform(r + 20, 200.0) if top_side else rng.uniform(h - 200.0, h - r - 20)
        vx = rng.uniform(11.0, 16.5)
        vy = rng.uniform(-12.0, -5.0) if top_side else rng.uniform(5.0, 12.0)

    vel = pygame.Vector2(vx, vy)
    if vel.length() > 18.0:
        vel.scale_to_length(18.0)
    puck.pos = pygame.Vector2(px, py)
    puck.vel = vel
    return env.get_obs()


def evaluate_edge_defense(model_path=None, episodes=100, seed=999, max_steps=220):
    """端ボール100本に対するセーブ率（失点しなかった率）を測定"""
    use_rule = model_path is None
    policy = None
    if not use_rule:
        policy = PolicyNet(obs_dim=AirHockeyRLEnv.obs_dim)
        state_dict = torch.load(model_path, map_location="cpu", weights_only=True)
        policy.load_state_dict(state_dict)
        policy.eval()

    env = AirHockeyRLEnv(max_steps=max_steps, use_rule_ai=use_rule, seed=seed)
    rng = random.Random(seed)
    dummy_act = np.zeros(AirHockeyRLEnv.act_dim, dtype=np.float32)

    saved = conceded = 0
    with torch.no_grad():
        for _ in range(episodes):
            obs = reset_edge_shot(env, rng)
            done = False
            outcome = "timeout"
            while not done:
                if use_rule:
                    act = dummy_act
                else:
                    obs_t = torch.from_numpy(obs).unsqueeze(0)
                    act = policy(obs_t).squeeze(0).numpy()
                obs, _, done, info = env.step(act)
                outcome = info["outcome"]

            if outcome == "lose":
                conceded += 1
            else:
                saved += 1

    env.close()
    save_rate = 100.0 * saved / max(1, episodes)
    return saved, conceded, save_rate


def format_result(label, wins, losses, draws, win_diff, avg_reward):
    return (
        f"{label:24s} | 勝: {wins:2d} 負: {losses:2d} 引: {draws:2d} | "
        f"勝敗差:{win_diff:+.3f} | 平均報酬:{avg_reward:+.2f}"
    )


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    episodes = 100
    seed = 777

    print("=== 通常ラリー評価 (100試合) ===")
    # 1. ルールベース
    res_rule = evaluate_rule_ai(episodes=episodes, seed=seed)
    print(format_result("ルールベース (AIMallet)", *res_rule))

    # 2. 模倣学習 / 強化学習モデル
    targets = [
        ("模倣学習 (policy.pth)", os.path.join(script_dir, "policy.pth")),
        ("強化学習 (policy_rl_best)", os.path.join(script_dir, "policy_rl_best.pth")),
    ]
    for label, path in targets:
        if not os.path.exists(path):
            print(f"{label:24s} | ファイルが見つかりません: {path}")
            continue
        try:
            res = evaluate_ml_model(path, episodes=episodes, seed=seed)
            print(format_result(label, *res))
        except RuntimeError as e:
            print(f"{label:24s} | 形状不一致（再学習が必要です）: {e}")

    print("\n=== 端ボール守備検証 (100本: 壁際直撃＋壁バウンド) ===")
    s, c, rate = evaluate_edge_defense(model_path=None, episodes=100, seed=999)
    print(f"{'ルールベース (AIMallet)':24s} | セーブ: {s:3d} 失点: {c:2d} | セーブ率: {rate:5.1f}%")
    for label, path in targets:
        if not os.path.exists(path):
            print(f"{label:24s} | ファイルが見つかりません: {path}")
            continue
        try:
            s, c, rate = evaluate_edge_defense(model_path=path, episodes=100, seed=999)
            print(f"{label:24s} | セーブ: {s:3d} 失点: {c:2d} | セーブ率: {rate:5.1f}%")
        except RuntimeError as e:
            print(f"{label:24s} | 形状不一致: {e}")


if __name__ == "__main__":
    main()

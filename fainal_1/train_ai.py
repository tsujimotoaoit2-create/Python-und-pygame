import copy
import math
import os
import random

# pygame を import する前にダミードライバを指定（ウィンドウなしで高速実行）
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

import Library as spm
from main import AppMain
from ml_ai import MLAIMallet, PolicyNet, RLAIController


def make_teacher_ai(app):
    """app.ai が MLAIMallet になっていてもルールベース AIMallet に差し替える"""
    old_ai = app.ai
    if not isinstance(old_ai, MLAIMallet):
        return old_ai

    teacher = spm.AIMallet(
        home_pos=old_ai.home_pos,
        defense_x=old_ai.defense_x,
        planet=app.planet,
        world=app.world,
        puck=app.puck,
        max_speed=old_ai.max_speed,
        lookahead_steps=getattr(old_ai, "lookahead_steps", 60),
        min_x_margin=getattr(old_ai, "min_x_margin", 20),
        max_x_margin=getattr(old_ai, "max_x_margin", 20),
    )
    if old_ai in app.actor_list:
        idx = app.actor_list.index(old_ai)
        app.actor_list[idx] = teacher
    app.ai = teacher
    return teacher


def randomize_episode(app, teacher_ai):
    """特定の軌道だけ暗記しないよう、パック・惑星・AI位置を毎回ランダム化"""
    w, h = app.world.size
    r = getattr(app.puck, "radius", 10)

    # 惑星の初期角度をランダム化
    app.planet.angle = random.uniform(0.0, 2.0 * math.pi)

    # AIマレットを右半分に配置
    min_x = w // 2 + teacher_ai.radius2 + getattr(teacher_ai, "min_x_margin", 20)
    max_x = w - teacher_ai.radius2 - getattr(teacher_ai, "max_x_margin", 20)
    ai_x = random.uniform(min_x, max_x)
    ai_y = random.uniform(teacher_ai.radius1, h - teacher_ai.radius1)
    teacher_ai.pos = pygame.Vector2(ai_x, ai_y)
    teacher_ai.prev_pos = pygame.Vector2(ai_x, ai_y)
    teacher_ai.vel = pygame.Vector2(0, 0)
    teacher_ai.target_pos = pygame.Vector2(teacher_ai.home_pos)

    # パックの初期状態（7割は右へ向かうショット、3割は右半分からの展開）
    if random.random() < 0.7:
        px = random.uniform(w * 0.15, w * 0.55)
        py = random.uniform(r + 20, h - r - 20)
        vx = random.uniform(4.0, 16.0)
        vy = random.uniform(-10.0, 10.0)
    else:
        px = random.uniform(w * 0.52, w * 0.88)
        py = random.uniform(r + 20, h - r - 20)
        vx = random.uniform(-10.0, 8.0)
        vy = random.uniform(-8.0, 8.0)

    vel = pygame.Vector2(vx, vy)
    if vel.length() > 18.0:
        vel.scale_to_length(18.0)

    app.puck.pos = pygame.Vector2(px, py)
    app.puck.vel = vel


def collect_teacher_data(num_samples=30000, steps_per_episode=150):
    """AIMallet の行動ログ (obs, action) を収集する"""
    app = AppMain()
    teacher_ai = make_teacher_ai(app)

    # ml_ai.py と全く同じ特徴量生成関数を使い回してズレを防ぐ
    obs_helper = RLAIController(PolicyNet(), app.world, teacher_ai, app.planet)

    obs_list = []
    act_list = []
    step_in_ep = 0
    max_iters = num_samples * 5

    for _ in range(max_iters):
        if len(obs_list) >= num_samples:
            break

        # パックが消滅中なら再生成を待つ
        if not (app.puck and app.puck.is_alive):
            app.update()
            step_in_ep = 0
            continue

        if step_in_ep == 0 or step_in_ep >= steps_per_episode:
            randomize_episode(app, teacher_ai)
            step_in_ep = 0

        # update() 前の観測と位置を記録（推論時と同じタイミング）
        obs = obs_helper.get_obs()
        pos_before = pygame.Vector2(teacher_ai.pos)

        app.update()
        step_in_ep += 1

        if not (app.puck and app.puck.is_alive):
            step_in_ep = 0
            continue

        # 実際の移動量を [-1, 1]（ノルム1以内）の行動ベクトルに変換
        max_step = max(1e-6, teacher_ai.max_speed * app.world.dt)
        delta = pygame.Vector2(teacher_ai.pos) - pos_before
        act = np.array([delta.x / max_step, delta.y / max_step], dtype=np.float32)

        norm = float(np.linalg.norm(act))
        if norm > 1.0:
            act /= norm

        obs_list.append(obs)
        act_list.append(act)

    pygame.quit()
    return np.asarray(obs_list, dtype=np.float32), np.asarray(act_list, dtype=np.float32)


def train(obs_arr, act_arr, model_path, epochs=25, batch_size=256, lr=1e-3):
    if len(obs_arr) < 100:
        raise RuntimeError(f"収集データが少なすぎます: {len(obs_arr)} 件")

    device = torch.device("cpu")

    # 学習用9割 / 検証用1割に分割
    total = len(obs_arr)
    perm = np.random.permutation(total)
    obs_arr = obs_arr[perm]
    act_arr = act_arr[perm]

    val_size = max(1, int(total * 0.1))
    train_obs = torch.from_numpy(obs_arr[val_size:])
    train_act = torch.from_numpy(act_arr[val_size:])
    val_obs = torch.from_numpy(obs_arr[:val_size]).to(device)
    val_act = torch.from_numpy(act_arr[:val_size]).to(device)

    train_loader = DataLoader(
        TensorDataset(train_obs, train_act),
        batch_size=batch_size,
        shuffle=True,
    )

    model = PolicyNet().to(device)
    criterion = nn.MSELoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)

    best_val_loss = float("inf")
    best_state = copy.deepcopy(model.state_dict())

    for epoch in range(1, epochs + 1):
        model.train()
        running_loss = 0.0
        for bx, by in train_loader:
            bx, by = bx.to(device), by.to(device)
            optimizer.zero_grad()
            pred = model(bx)
            loss = criterion(pred, by)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * len(bx)

        train_loss = running_loss / len(train_obs)

        model.eval()
        with torch.no_grad():
            val_loss = criterion(model(val_obs), val_act).item()

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())

        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            print(f"Epoch {epoch:2d}/{epochs} | train MSE: {train_loss:.5f} | val MSE: {val_loss:.5f}")

    torch.save(best_state, model_path)
    print(f"学習完了: {model_path} (best val MSE: {best_val_loss:.5f})")


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(script_dir, "policy.pth")

    print("1/2 先生AI（AIMallet）のデータを収集中...")
    obs_arr, act_arr = collect_teacher_data(num_samples=30000, steps_per_episode=150)
    print(f"収集完了: {len(obs_arr)} サンプル")

    print("2/2 PolicyNet を学習中...")
    train(obs_arr, act_arr, model_path=model_path, epochs=25, batch_size=256, lr=1e-3)


if __name__ == "__main__":
    main()
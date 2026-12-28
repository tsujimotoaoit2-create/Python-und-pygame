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
from ml_ai import PolicyNet
from rl_env import AirHockeyRLEnv


def query_teacher_action(env: AirHockeyRLEnv, teacher_probe: spm.AIMallet) -> np.ndarray:
    """現在の env 状態（パック・惑星・AI位置）に対する教師AIの理想アクションを副作用なしで計算"""
    ai = env.ai
    puck = env.app.puck
    w, _ = env.app.world.size

    teacher_probe.pos = pygame.Vector2(ai.pos)
    teacher_probe.puck = puck

    puck_pos = pygame.Vector2(puck.pos)
    puck_vel = pygame.Vector2(puck.vel)

    in_right_half = puck_pos.x >= w // 2
    approaching = puck_vel.x > 2.0 and puck_pos.x >= w * 0.32

    if in_right_half or approaching:
        pred = teacher_probe.predict_intercept(add_noise=False)
        target_pos = pygame.Vector2(pred.x, pred.y)

        if puck_pos.x > ai.pos.x + ai.radius2 * 0.5:
            target_pos.x = puck_pos.x - (ai.radius2 + puck.radius + 18)
            target_pos.y = puck_pos.y
        else:
            lead_x = puck_pos.x - 12
            target_pos.x = max(
                teacher_probe.defense_x, min(w - teacher_probe.max_x_margin, lead_x)
            )
    else:
        target_pos = pygame.Vector2(teacher_probe.home_pos)

    target_pos = teacher_probe._clamp_to_right_half(target_pos)

    to_target = target_pos - ai.pos
    dist = to_target.length()
    max_step = max(1e-6, ai.max_speed * env.app.world.dt)
    if dist > 1.0:
        step_vec = to_target.normalize() * min(dist, max_step)
        act = np.array([step_vec.x / max_step, step_vec.y / max_step], dtype=np.float32)
    else:
        act = np.zeros(2, dtype=np.float32)

    norm = float(np.linalg.norm(act))
    if norm > 1.0:
        act /= norm
    return act


def make_teacher_probe(env: AirHockeyRLEnv) -> spm.AIMallet:
    ai = env.ai
    return spm.AIMallet(
        home_pos=ai.home_pos,
        defense_x=ai.defense_x,
        planet1=env.app.planet1,
        planet2=env.app.planet2,
        world=env.app.world,
        puck=env.app.puck,
        max_speed=ai.max_speed,
        lookahead_steps=getattr(ai, "lookahead_steps", 60),
        min_x_margin=getattr(ai, "min_x_margin", 20),
        max_x_margin=getattr(ai, "max_x_margin", 20),
        blackholes=getattr(env.app, "blackholes", None),
    )


def collect_teacher_data(num_samples=60000, max_steps_per_ep=600, seed=1234):
    """教師AI（AIMallet）のラリー＋端ボール特訓から初期データを収集"""
    env = AirHockeyRLEnv(
        max_steps=max_steps_per_ep, use_rule_ai=True, seed=seed, edge_shot_prob=0.35
    )
    teacher_probe = make_teacher_probe(env)
    rng = random.Random(seed)
    dummy_act = np.zeros(AirHockeyRLEnv.act_dim, dtype=np.float32)

    obs_list = []
    act_list = []
    ep_idx = 0

    while len(obs_list) < num_samples:
        obs = env.reset(seed=seed + ep_idx)
        ep_idx += 1

        if rng.random() < 0.2:
            w, h = env.app.world.size
            ai = env.ai
            min_x = max(w // 2 + ai.radius2 + 20, ai.defense_x - 180)
            max_x = w - ai.radius2 - getattr(ai, "max_x_margin", 20)
            ai_x = rng.uniform(min_x, max_x)
            ai_y = rng.uniform(ai.radius1, h - ai.radius1)
            ai.pos = pygame.Vector2(ai_x, ai_y)
            ai.prev_pos = pygame.Vector2(ai_x, ai_y)
            obs = env.get_obs()

        done = False
        while not done and len(obs_list) < num_samples:
            teacher_act = query_teacher_action(env, teacher_probe)
            obs_list.append(obs)
            act_list.append(teacher_act)
            obs, _, done, _ = env.step(dummy_act)

    env.close(quit_pygame=False)
    return np.asarray(obs_list, dtype=np.float32), np.asarray(act_list, dtype=np.float32)


def collect_dagger_data(
    model: PolicyNet, num_samples=30000, max_steps_per_ep=600, seed=5000
):
    """DAgger: 現在の学習済みモデルを実際に動かし、訪れた状態で教師AIの正解行動をラベル付け"""
    env = AirHockeyRLEnv(
        max_steps=max_steps_per_ep, use_rule_ai=False, seed=seed, edge_shot_prob=0.35
    )
    teacher_probe = make_teacher_probe(env)
    device = next(model.parameters()).device
    model.eval()

    obs_list = []
    act_list = []
    ep_idx = 0

    with torch.no_grad():
        while len(obs_list) < num_samples:
            obs = env.reset(seed=seed + ep_idx)
            ep_idx += 1
            done = False
            while not done and len(obs_list) < num_samples:
                teacher_act = query_teacher_action(env, teacher_probe)
                obs_list.append(obs)
                act_list.append(teacher_act)

                obs_t = torch.from_numpy(obs).unsqueeze(0).to(device)
                student_act = model(obs_t).squeeze(0).cpu().numpy()
                obs, _, done, _ = env.step(student_act)

    env.close(quit_pygame=False)
    return np.asarray(obs_list, dtype=np.float32), np.asarray(act_list, dtype=np.float32)


def train(obs_arr, act_arr, model_path, epochs=35, batch_size=512, lr=1e-3, init_model=None):
    if len(obs_arr) < 100:
        raise RuntimeError(f"収集データが少なすぎます: {len(obs_arr)} 件")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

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

    model = init_model.to(device) if init_model is not None else PolicyNet(obs_dim=obs_arr.shape[1]).to(device)
    criterion = nn.MSELoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=epochs, eta_min=1e-5
    )

    best_val_loss = float("inf")
    best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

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

        scheduler.step()
        train_loss = running_loss / len(train_obs)

        model.eval()
        with torch.no_grad():
            val_loss = criterion(model(val_obs), val_act).item()

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            print(f"Epoch {epoch:2d}/{epochs} | train MSE: {train_loss:.5f} | val MSE: {val_loss:.5f}")

    model.load_state_dict(best_state)
    torch.save(best_state, model_path)
    print(f"保存完了: {model_path} (best val MSE: {best_val_loss:.5f})")
    return model


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(script_dir, "policy.pth")

    print("=== Round 0: 先生AIの初期データ収集 ===")
    obs_arr, act_arr = collect_teacher_data(num_samples=60000, max_steps_per_ep=600, seed=1234)
    print(
        f"収集完了: {len(obs_arr)} サンプル | "
        f"act mean={np.round(act_arr.mean(axis=0), 3)} std={np.round(act_arr.std(axis=0), 3)}"
    )
    model = train(obs_arr, act_arr, model_path=model_path, epochs=25, batch_size=512, lr=1e-3)

    for dagger_round in (1, 2):
        print(f"\n=== DAgger Round {dagger_round}: 生徒AIの訪問状態に教師ラベル付け ===")
        d_obs, d_act = collect_dagger_data(
            model, num_samples=30000, max_steps_per_ep=600, seed=5000 + dagger_round * 1000
        )
        obs_arr = np.concatenate([obs_arr, d_obs], axis=0)
        act_arr = np.concatenate([act_arr, d_act], axis=0)
        print(f"累積データ数: {len(obs_arr)} サンプル")
        epochs = 25 if dagger_round == 1 else 35
        model = train(
            obs_arr,
            act_arr,
            model_path=model_path,
            epochs=epochs,
            batch_size=512,
            lr=5e-4,
            init_model=model,
        )

    pygame.quit()


if __name__ == "__main__":
    main()

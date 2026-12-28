import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Normal

from ml_ai import PolicyNet
from rl_env import AirHockeyRLEnv


class ActorCritic(nn.Module):
    """PolicyNet を Actor として共有する PPO 用 Actor-Critic"""

    def __init__(self, obs_dim=28, hidden_dim=256, init_log_std=-1.2):
        super().__init__()
        self.actor = PolicyNet(obs_dim=obs_dim, hidden_dim=hidden_dim)
        self.log_std = nn.Parameter(torch.full((2,), init_log_std, dtype=torch.float32))
        self.critic = nn.Sequential(
            nn.Linear(obs_dim, hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, 1),
        )

    def get_value(self, obs: torch.Tensor) -> torch.Tensor:
        return self.critic(obs).squeeze(-1)

    def get_action_and_value(self, obs: torch.Tensor, action: torch.Tensor = None):
        mean = self.actor(obs)
        std = torch.exp(torch.clamp(self.log_std, -3.0, 0.5)).expand_as(mean)
        dist = Normal(mean, std)
        if action is None:
            action = dist.sample()
        log_prob = dist.log_prob(action).sum(dim=-1)
        entropy = dist.entropy().sum(dim=-1)
        value = self.critic(obs).squeeze(-1)
        return action, log_prob, entropy, value


def eval_policy(policy_net: PolicyNet, episodes=100, seed=2026, max_steps=600):
    env = AirHockeyRLEnv(max_steps=max_steps, use_rule_ai=False, seed=seed)
    device = next(policy_net.parameters()).device
    policy_net.eval()

    wins = losses = draws = 0
    total_reward = 0.0

    with torch.no_grad():
        for ep in range(episodes):
            obs = env.reset(seed=seed + ep)
            done = False
            ep_reward = 0.0
            outcome = "timeout"
            while not done:
                obs_t = torch.from_numpy(obs).unsqueeze(0).to(device)
                act = policy_net(obs_t).squeeze(0).cpu().numpy()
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


def train_ppo(
    init_model_path: str,
    save_best_path: str,
    total_updates: int = 80,
    critic_warmup_updates: int = 5,
    rollout_steps: int = 4096,
    ppo_epochs: int = 5,
    minibatch_size: int = 256,
    gamma: float = 0.99,
    gae_lambda: float = 0.95,
    clip_eps: float = 0.2,
    actor_lr: float = 5e-5,
    critic_lr: float = 3e-4,
    ent_coef: float = 0.001,
    kl_coef: float = 0.02,
    vf_coef: float = 0.5,
    max_grad_norm: float = 0.5,
    eval_interval: int = 5,
    eval_episodes: int = 100,
    seed: int = 42,
):
    np.random.seed(seed)
    torch.manual_seed(seed)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    obs_dim = AirHockeyRLEnv.obs_dim
    act_dim = AirHockeyRLEnv.act_dim

    ac = ActorCritic(obs_dim=obs_dim, hidden_dim=256, init_log_std=-1.6).to(device)
    ref_actor = PolicyNet(obs_dim=obs_dim, hidden_dim=256).to(device)

    if init_model_path and os.path.exists(init_model_path):
        state_dict = torch.load(init_model_path, map_location=device, weights_only=True)
        ac.actor.load_state_dict(state_dict)
        ref_actor.load_state_dict(state_dict)
        print(f"[PPO] 初期重みを読み込みました: {init_model_path}")
    else:
        print(f"[PPO] 初期重み {init_model_path} が見つからないためランダム初期化から開始します")

    ref_actor.eval()
    for p in ref_actor.parameters():
        p.requires_grad_(False)

    # 初期状態のスコアを記録してベスト基準にする
    w0, l0, d0, best_win_diff, best_avg_reward = eval_policy(
        ac.actor, episodes=eval_episodes, seed=2026
    )
    print(
        f"[Eval Init] 勝:{w0:3d} 負:{l0:3d} 引:{d0:3d} | "
        f"勝敗差:{best_win_diff:+.3f} | 平均報酬:{best_avg_reward:+.2f}"
    )
    best_state = {k: v.detach().cpu().clone() for k, v in ac.actor.state_dict().items()}
    torch.save(best_state, save_best_path)

    optimizer = torch.optim.Adam(
        [
            {"params": list(ac.actor.parameters()) + [ac.log_std], "lr": actor_lr},
            {"params": ac.critic.parameters(), "lr": critic_lr},
        ],
        eps=1e-5,
    )
    env = AirHockeyRLEnv(
        max_steps=600, use_rule_ai=False, seed=seed, edge_shot_prob=0.35
    )

    obs_buf = np.zeros((rollout_steps, obs_dim), dtype=np.float32)
    act_buf = np.zeros((rollout_steps, act_dim), dtype=np.float32)
    logp_buf = np.zeros(rollout_steps, dtype=np.float32)
    rew_buf = np.zeros(rollout_steps, dtype=np.float32)
    done_buf = np.zeros(rollout_steps, dtype=np.float32)
    val_buf = np.zeros(rollout_steps, dtype=np.float32)

    obs = env.reset(seed=seed)

    for update in range(1, total_updates + 1):
        ac.eval()
        ep_wins = ep_losses = ep_draws = 0

        for t in range(rollout_steps):
            obs_buf[t] = obs
            obs_t = torch.from_numpy(obs).unsqueeze(0).to(device)
            with torch.no_grad():
                action_t, logp_t, _, val_t = ac.get_action_and_value(obs_t)

            act_np = action_t.squeeze(0).cpu().numpy()
            next_obs, reward, done, info = env.step(act_np)

            act_buf[t] = act_np
            logp_buf[t] = float(logp_t.item())
            rew_buf[t] = reward
            done_buf[t] = float(done)
            val_buf[t] = float(val_t.item())

            if done:
                if info["outcome"] == "win":
                    ep_wins += 1
                elif info["outcome"] == "lose":
                    ep_losses += 1
                else:
                    ep_draws += 1
                obs = env.reset()
            else:
                obs = next_obs

        # GAE (Generalized Advantage Estimation)
        with torch.no_grad():
            last_val = float(ac.get_value(torch.from_numpy(obs).unsqueeze(0).to(device)).item())

        adv_buf = np.zeros(rollout_steps, dtype=np.float32)
        last_gae = 0.0
        for t in reversed(range(rollout_steps)):
            next_non_terminal = 1.0 - done_buf[t]
            next_val = last_val if t == rollout_steps - 1 else val_buf[t + 1]
            delta = rew_buf[t] + gamma * next_val * next_non_terminal - val_buf[t]
            last_gae = delta + gamma * gae_lambda * next_non_terminal * last_gae
            adv_buf[t] = last_gae

        ret_buf = adv_buf + val_buf
        adv_buf = (adv_buf - adv_buf.mean()) / (adv_buf.std() + 1e-8)

        b_obs = torch.from_numpy(obs_buf).to(device)
        b_act = torch.from_numpy(act_buf).to(device)
        b_logp = torch.from_numpy(logp_buf).to(device)
        b_adv = torch.from_numpy(adv_buf).to(device)
        b_ret = torch.from_numpy(ret_buf).to(device)

        ac.train()
        indices = np.arange(rollout_steps)
        is_warmup = update <= critic_warmup_updates
        for _ in range(ppo_epochs):
            np.random.shuffle(indices)
            for start in range(0, rollout_steps, minibatch_size):
                mb_idx = indices[start : start + minibatch_size]
                mb_obs = b_obs[mb_idx]
                _, new_logp, entropy, new_val = ac.get_action_and_value(
                    mb_obs, b_act[mb_idx]
                )
                v_loss = 0.5 * ((new_val - b_ret[mb_idx]) ** 2).mean()

                if is_warmup:
                    loss = vf_coef * v_loss
                else:
                    ratio = torch.exp(new_logp - b_logp[mb_idx])
                    mb_adv = b_adv[mb_idx]

                    pg_loss1 = -mb_adv * ratio
                    pg_loss2 = -mb_adv * torch.clamp(ratio, 1.0 - clip_eps, 1.0 + clip_eps)
                    pg_loss = torch.max(pg_loss1, pg_loss2).mean()

                    # 初期BCポリシーから急激に壊れないように軽いアンカーをかける
                    with torch.no_grad():
                        ref_mean = ref_actor(mb_obs)
                    kl_anchor = ((ac.actor(mb_obs) - ref_mean) ** 2).mean()

                    ent_loss = entropy.mean()
                    loss = pg_loss + vf_coef * v_loss - ent_coef * ent_loss + kl_coef * kl_anchor

                optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(ac.parameters(), max_grad_norm)
                optimizer.step()

        if update == 1 or update % 5 == 0 or update == total_updates:
            print(
                f"Update {update:3d}/{total_updates} | "
                f"rollout 勝:{ep_wins:2d} 負:{ep_losses:2d} 引:{ep_draws:2d} | "
                f"mean_rew:{rew_buf.mean():+.4f}"
            )

        if update % eval_interval == 0 or update == total_updates:
            w, l, d, win_diff, avg_reward = eval_policy(
                ac.actor, episodes=eval_episodes, seed=2026
            )
            improved = (win_diff > best_win_diff) or (
                win_diff == best_win_diff and avg_reward > best_avg_reward
            )
            mark = " *BEST*" if improved else ""
            print(
                f"[Eval {update:3d}] 勝:{w:3d} 負:{l:3d} 引:{d:3d} | "
                f"勝敗差:{win_diff:+.3f} | 平均報酬:{avg_reward:+.2f}{mark}"
            )
            if improved:
                best_win_diff = win_diff
                best_avg_reward = avg_reward
                best_state = {
                    k: v.detach().cpu().clone() for k, v in ac.actor.state_dict().items()
                }
                torch.save(best_state, save_best_path)

    env.close()
    print(
        f"[PPO] 完了: ベストモデルを {save_best_path} に保存しました "
        f"(勝敗差:{best_win_diff:+.3f}, 平均報酬:{best_avg_reward:+.2f})"
    )


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    init_model_path = os.path.join(script_dir, "policy.pth")
    save_best_path = os.path.join(script_dir, "policy_rl_best.pth")
    train_ppo(init_model_path=init_model_path, save_best_path=save_best_path)


if __name__ == "__main__":
    main()

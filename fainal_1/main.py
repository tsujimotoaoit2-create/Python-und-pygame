import os
import pygame
import Library as spm
import random

class ActorFactory:
    def __init__(self, world, actor_list):
        self.world = world
        self.actor_list = actor_list

    def create_puck(self, pos):
        vel = (random.uniform(-6, 6), random.uniform(-4, 4))
        return spm.PointMass(
            pos, vel, self.world, radius=12, mass=10, restitution=1,
            drawer=spm.CircleDrawer("white", width=0)
        )

    def create_boundary(self, name):
        width, height = self.world.size
        goal_top = (height - self.world.goal_width) // 2
        goal_bottom = (height + self.world.goal_width) // 2

        geometry = {
            "top":          ((0, -1), (0, 0),          None),
            "bottom":       ((0,  1), (0, height),     None),
            "left_top":     ((-1, 0), (0, 0),          (0, goal_top)),
            "left_bottom":  ((-1, 0), (0, goal_bottom),(goal_bottom, height)),
            "right_top":    (( 1, 0), (width, 0),      (0, goal_top)),
            "right_bottom": (( 1, 0), (width, goal_bottom), (goal_bottom, height)),
        }
        normal, point_included, y_range = geometry[name]
        return spm.Boundary(normal, point_included, self.world, self.actor_list, y_range=y_range)
        
class AppMain:
    def __init__(self):
        pygame.init()
        self.width, self.height = 1600, 900
        self.screen = pygame.display.set_mode((self.width, self.height))

        # 元のコードと同じ dt=1.0 スケール
        self.world = spm.World(self.width, self.height, dt=1.0, gravity_acc=(0, 0))
        self.actor_list = []
        self.factory = ActorFactory(self.world, self.actor_list)
        self.puck = None

        # 壁の生成
        for side in ("top", "bottom"):
            self.actor_list.append(self.factory.create_boundary(side))


        # パック・惑星・プレイヤー・AIを生成してすべて actor_list に登録
        self.puck = self.factory.create_puck((self.width // 2 - 150, self.height // 2))
        
        self.planet1 = spm.OrbitingPlanet(
            center=(self.width // 4, self.height*3 // 4),
            orbit_radius=100,
            angular_speed=0.03,  # dt=1.0 なので1フレームあたりのラジアン角速度
            mass=10.0,
            world=self.world,
            puck=self.puck,
            G=400.0,
            radius=30,
            restitution=0.5,
            r_min= 2.0
        )
        self.planet2 = spm.OrbitingPlanet(
            center=(self.width*3 // 4, self.height // 4),
            orbit_radius=200,
            angular_speed=-0.02,
            mass=15.0,
            world=self.world,
            puck=self.puck,
            G=400.0,
            radius=40,
            restitution=0.5,
            r_min= 2.0
        )
        self.Blackhole1 = spm.Blackhole(
            pos=(self.width // 4, self.height // 4),
            mass=10.0,
            world=self.world,
            puck=self.puck,
            G=400.0,
        )
        self.Blackhole2 = spm.Blackhole(
            pos=(self.width*3 // 4, self.height*3 // 4),
            mass=15.0,
            world=self.world,
            puck=self.puck,
            G=400.0,
        )
        self.player = spm.PlayerMallet((120, self.height // 2), radius1=35, radius2=10, color="cyan", world=self.world, puck=self.puck)
        USE_ML_AI = True  # False に戻せばいつでも元のルールベースAIに戻せる
        AI_MAX_SPEED = 7.0  # 移動速度: 6.0(かんたん) / 7.0(ふつう) / 8.5(むずかしい) / 11.5(最強)
        AI_RESPONSE = 0.25  # 反応の鋭さ(0.1〜1.0): 小さいほど切り返しに人間らしい遅れが出る

        # AppMain.__init__ 内（既存の self.ai 生成箇所）
        if USE_ML_AI:
            from ml_ai import MLAIMallet
            base_dir = os.path.dirname(os.path.abspath(__file__))
            model_path = os.path.join(base_dir, "policy_rl_best.pth")
            self.ai = MLAIMallet(
                home_pos=(self.width - 100, self.height // 2),
                defense_x=self.width - 100,
                planet1=self.planet1,
                planet2=self.planet2,
                world=self.world,
                puck=self.puck,
                model_path=model_path,
                max_speed=AI_MAX_SPEED,
                action_smoothing=AI_RESPONSE,
                blackholes=[self.Blackhole1, self.Blackhole2],
            )
        else:
            self.ai = spm.AIMallet(
                home_pos=(self.width - 100, self.height // 2),
                defense_x=self.width - 100,
                planet1=self.planet1,
                planet2=self.planet2,
                world=self.world,
                puck=self.puck,
                max_speed=AI_MAX_SPEED,
                blackholes=[self.Blackhole1, self.Blackhole2],
            )
        self.score_counter = spm.ScoreCounter(self.width, self.actor_list)
        self.blackholes = [self.Blackhole1, self.Blackhole2]
        self.warp_cooldown = 0
        self.warp_cooldown_frames = 30
        self.resolver = spm.CollisionResolver(self.world, self.actor_list, target_condition=isinstance)
        self.actor_list.extend([
            self.planet1, self.planet2,
            self.Blackhole1, self.Blackhole2,
            self.puck, self.player, self.ai,
            self.resolver, self.score_counter,
        ])
        self.respawn_delay = 90
        self.respawn_timer = 0
    
    def spawn_new_puck(self):
        width, height = self.world.size
        offset_x = random.choice([-80, 80])
        new_puck = self.factory.create_puck((width // 2 + offset_x, height // 2))

        # 惑星・ブラックホール・プレイヤー・AIが見ているパックを新しいものに更新
        self.puck = new_puck
        self.planet1.puck = new_puck
        self.planet2.puck = new_puck
        self.Blackhole1.puck = new_puck
        self.Blackhole2.puck = new_puck
        self.player.puck = new_puck
        self.ai.puck = new_puck
        self.warp_cooldown = 0
        if self.resolver in self.actor_list:
            idx = self.actor_list.index(self.resolver)
            self.actor_list.insert(idx, new_puck)
        else:
            self.actor_list.append(new_puck)
            self.actor_list.append(self.resolver)

    def handle_blackhole_warp(self):
        if not (self.puck and self.puck.is_alive):
            return
        if self.warp_cooldown > 0:
            self.warp_cooldown -= 1
            return

        pairs = (
            (self.Blackhole1, self.Blackhole2),
            (self.Blackhole2, self.Blackhole1),
        )
        for src_bh, dst_bh in pairs:
            dist = (self.puck.pos - src_bh.pos).length()
            if dist <= src_bh.radius + self.puck.radius:
                prev_vel = pygame.Vector2(self.puck.vel)
                if prev_vel.length() > 0:
                    eject_dir = prev_vel.normalize()
                    eject_speed = max(prev_vel.length(), 10.0)
                else:
                    eject_dir = pygame.Vector2(1, 0).rotate(random.uniform(0, 360))
                    eject_speed = 10.0

                exit_offset = eject_dir * (dst_bh.radius + self.puck.radius + 6)
                src_bh.warp_pack_to_another(dst_bh.pos + exit_offset)
                self.puck.vel = eject_dir * eject_speed
                self.warp_cooldown = self.warp_cooldown_frames
                break
    
    def update(self):
        self.world.time += self.world.dt
        for a in self.actor_list:
            # ワープ直後のクールダウン中はブラックホールの引力を一時停止して脱出できるようにする
            if self.warp_cooldown > 0 and isinstance(a, spm.Blackhole):
                continue
            a.update()
        self.handle_blackhole_warp()
        max_speed = 18.0
        if self.puck and self.puck.is_alive:
            vel = pygame.Vector2(self.puck.vel)
            if vel.length() > max_speed:
                vel.scale_to_length(max_speed)
                self.puck.vel = vel
        self.score_counter.update()
        self.actor_list[:] = [a for a in self.actor_list if a.is_alive]
        has_puck = any(isinstance(a, spm.PointMass) for a in self.actor_list)

        
        if not has_puck:
            self.respawn_timer += 1
            if self.respawn_timer >= self.respawn_delay:
                self.spawn_new_puck()  # 90フレーム経ったら再生成
                self.respawn_timer = 0
        else:
            self.respawn_timer = 0

    def draw(self):
        self.screen.fill(pygame.Color("black"))
        # センターライン
        pygame.draw.line(self.screen, (50, 50, 50), (self.world.size[0] // 2, 0), (self.world.size[0] // 2, self.world.size[1]), 2)
        top_start, top_end = (0, 0), (self.width, 0)
        bottom_start, bottom_end = (0, self.height), (self.width, self.height)

        spm.draw_dashed_line(self.screen, pygame.Color("red"), top_start, top_end, 20)
        spm.draw_dashed_line(self.screen, pygame.Color("red"), bottom_start, bottom_end, 20)
        spm.draw_dashed_line(self.screen, pygame.Color("red"), (self.width, (self.height - self.world.goal_width)//2), (self.width, 0), 20)
        spm.draw_dashed_line(self.screen, pygame.Color("red"), (self.width, self.height), (self.width, (self.height + self.world.goal_width)//2), 20)
        spm.draw_dashed_line(self.screen, pygame.Color("red"), (0, (self.height - self.world.goal_width)//2), (0, 0), 20)
        spm.draw_dashed_line(self.screen, pygame.Color("red"), (0, self.height), (0, (self.height + self.world.goal_width)//2), 20)
        for a in self.actor_list:
            a.draw(self.screen)
        # ブラックホールは黒背景上で見えにくいため、輪郭のリングを描画する
        for bh in self.blackholes:
            pygame.draw.circle(self.screen, (140, 80, 220), bh.pos, bh.radius, 2)
        pygame.display.update()

    def run(self):
        clock = pygame.time.Clock()
        while True:
            clock.tick(60)
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    pygame.quit()
                    return
            self.update()
            self.draw()


if __name__ == "__main__":
    AppMain().run()
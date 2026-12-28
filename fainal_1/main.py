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
        geometry = {
            "top": ((0, -1), (0, 0)),
            "bottom": ((0, 1), (0, height)),
        }
        normal, point_included = geometry[name]
        return spm.Boundary(normal, point_included, self.world, self.actor_list)
    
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
            mass=100.0,
            world=self.world,
            puck=self.puck,
            G=800.0,
        )
        self.Blackhole2 = spm.Blackhole(
            pos=(self.width*3 // 4, self.height*3 // 4),
            mass=150.0,
            world=self.world,
            puck=self.puck,
            G=800.0,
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
            )
        self.score_counter = spm.ScoreCounter(self.width, self.actor_list)
        self.actor_list.extend([self.planet1, self.planet2, self.puck, self.player, self.ai, self.score_counter])
        self.resolver = spm.CollisionResolver(self.world, self.actor_list, target_condition=isinstance)
        self.respawn_delay = 90
        self.respawn_timer = 0
    
    def spawn_new_puck(self):
        width, height = self.world.size
        offset_x = random.choice([-80, 80])
        new_puck = self.factory.create_puck((width // 2 + offset_x, height // 2))

        # 惑星・プレイヤー・AIが見ているパックを新しいものに更新
        self.puck = new_puck
        self.planet1.puck = new_puck
        self.planet2.puck = new_puck
        self.player.puck = new_puck
        self.ai.puck = new_puck
        self.actor_list.append(self.Blackhole1)  # ブラックホールも再生成する場合はここに追加  
        self.actor_list.append(self.Blackhole2)  # ブラックホールも再生成する場合はここに追加  
        self.actor_list.append(self.resolver)  # CollisionResolver にも新しいパックを認識させる
        self.actor_list.append(new_puck)
    
    def update(self):
        self.world.time += self.world.dt
        for a in self.actor_list:
            a.update()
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
        for a in self.actor_list:
            a.draw(self.screen)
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
from collections import deque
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
            "left_top":     ((-1, 0), (0, 0),          (-float("inf"), goal_top)),
            "left_bottom":  ((-1, 0), (0, goal_bottom), (goal_bottom, float("inf"))),
            "right_top":    (( 1, 0), (width, 0),      (-float("inf"), goal_top)),
            "right_bottom": (( 1, 0), (width, goal_bottom), (goal_bottom, float("inf"))),
        }
        normal, point_included, y_range = geometry[name]
        return spm.Boundary(normal, point_included, self.world, self.actor_list, y_range=y_range)

    def create_player(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = (
            "../../assets/player/p1_walk{:02}.png",
            "../assets/player/p1_walk{:02}.png",
            "assets/player/p1_walk{:02}.png",
        )
        for rel in candidates:
            file_path = os.path.join(base_dir, rel)
            if os.path.exists(os.path.normpath(file_path.format(4))):
                player_images = []
                for i in range(4, 8):
                    path = os.path.normpath(file_path.format(i))
                    player_images.append(pygame.image.load(path).convert_alpha())
                print(f"[Player] キャラクタ画像を読み込みました: {os.path.normpath(file_path.format(4))}")
                return player_images
        print(f"[Player] キャラクタ画像が見つかりません（検索先: {candidates}）")
        return []
        
class AppMain:
    def __init__(self):
        pygame.init()
        self.width, self.height = 1600, 900
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption("GRAVITY AIR HOCKEY")

        # 元のコードと同じ dt=1.0 スケール
        self.world = spm.World(self.width, self.height, dt=1.0, gravity_acc=(0, 0))
        self.actor_list = []
        self.factory = ActorFactory(self.world, self.actor_list)
        self.puck = None

        # 壁の生成
        for side in ("top", "bottom", "left_top", "left_bottom", "right_top", "right_bottom"):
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
            restitution=1.0,
            r_min= 2.0,
            style="saturn",
        )
        self.planet2 = spm.OrbitingPlanet(
            center=(self.width*3 // 4, self.height // 4),
            orbit_radius=200,
            angular_speed=-0.02,
            mass=15.0,
            world=self.world,
            puck=self.puck,
            G=400.0,
            radius=30,
            restitution=1.0,
            r_min= 2.0,
            style="ice",
        )
        self.Blackhole1 = spm.Blackhole(
            pos=(self.width // 4, self.height // 4),
            mass=15.0,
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
        player_images = self.factory.create_player()
        self.player = spm.PlayerMallet(
            (120, self.height // 2),
            radius1=35,
            radius2=10,
            color="cyan",
            world=self.world,
            puck=self.puck,
            character_images=player_images,
        )
        USE_ML_AI = True  # False に戻せばいつでも元のルールベースAIに戻せる
        AI_MAX_SPEED = 4.5  # 移動速度: 4.5(とてもかんたん) / 5.2(ややかんたん) / 7.0(ふつう) / 8.5(むずかしい)
        AI_RESPONSE = 0.15  # 反応の鋭さ(0.1〜1.0): 小さいほど切り返しに人間らしい遅れが出る

        # AppMain.__init__ 内（既存の self.ai 生成箇所）
        ai_defense_x = self.width - 32
        if USE_ML_AI:
            from ml_ai import MLAIMallet
            base_dir = os.path.dirname(os.path.abspath(__file__))
            model_path = os.path.join(base_dir, "policy_rl_best.pth")
            self.ai = MLAIMallet(
                home_pos=(ai_defense_x, self.height // 2),
                defense_x=ai_defense_x,
                planet1=self.planet1,
                planet2=self.planet2,
                world=self.world,
                puck=self.puck,
                model_path=model_path,
                max_speed=AI_MAX_SPEED,
                action_smoothing=AI_RESPONSE,
                max_x_margin=4,
                blackholes=[self.Blackhole1, self.Blackhole2],
            )
        else:
            self.ai = spm.AIMallet(
                home_pos=(ai_defense_x, self.height // 2),
                defense_x=ai_defense_x,
                planet1=self.planet1,
                planet2=self.planet2,
                world=self.world,
                puck=self.puck,
                max_speed=AI_MAX_SPEED,
                max_x_margin=4,
                blackholes=[self.Blackhole1, self.Blackhole2],
            )
        self.score_counter = spm.ScoreCounter(self.width,self.height, self.actor_list, self.screen)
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
        self.state = "title"
        self.title_tick = 0
        self.bg_tick = 0
        self.space_bg = spm.SpaceBackground(self.width, self.height)
        self.puck_trail = deque(maxlen=14)
        self.title_font = pygame.font.SysFont(None, 120)
        self.subtitle_font = pygame.font.SysFont(None, 42)
        self.prompt_font = pygame.font.SysFont(None, 48)
        self.hint_font = pygame.font.SysFont(None, 32)
    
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
        self.puck_trail.clear()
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
                self.puck_trail.clear()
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
            self.puck_trail.append((self.puck.pos.x, self.puck.pos.y))
        else:
            self.puck_trail.clear()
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

    def reset_match(self):
        """新しい試合のためにスコア・パック・マレット・惑星を初期状態へ戻す"""
        self.score_counter.reset()
        self.respawn_timer = 0
        self.warp_cooldown = 0
        self.puck_trail.clear()
        self.actor_list[:] = [a for a in self.actor_list if not isinstance(a, spm.PointMass)]

        self.player.pos = pygame.Vector2(120, self.height // 2)
        self.player.prev_pos = pygame.Vector2(120, self.height // 2)
        self.player.vel = pygame.Vector2(0, 0)

        self.ai.pos = pygame.Vector2(self.ai.home_pos)
        self.ai.prev_pos = pygame.Vector2(self.ai.home_pos)
        self.ai.vel = pygame.Vector2(0, 0)

        self.spawn_new_puck()

    def draw(self, flip=True):
        self.bg_tick += 1
        self.space_bg.draw(self.screen, self.bg_tick)

        # 宇宙コートのセンターライン＆センターサークル
        pygame.draw.line(self.screen, (40, 70, 115), (self.width // 2, 0), (self.width // 2, self.height), 2)
        pygame.draw.circle(self.screen, (40, 70, 115), (self.width // 2, self.height // 2), 110, 2)
        pygame.draw.circle(self.screen, (70, 125, 190), (self.width // 2, self.height // 2), 6)

        # ネオンエネルギーバリア風の壁（上下＆ゴール左右）
        goal_top = (self.height - self.world.goal_width) // 2
        goal_bottom = (self.height + self.world.goal_width) // 2
        wall_col = (70, 190, 255)
        spm.draw_dashed_line(self.screen, wall_col, (0, 0), (self.width, 0), 16)
        spm.draw_dashed_line(self.screen, wall_col, (0, self.height), (self.width, self.height), 16)
        spm.draw_dashed_line(self.screen, (255, 85, 130), (self.width, goal_top), (self.width, 0), 16)
        spm.draw_dashed_line(self.screen, (255, 85, 130), (self.width, self.height), (self.width, goal_bottom), 16)
        spm.draw_dashed_line(self.screen, (75, 225, 255), (0, goal_top), (0, 0), 16)
        spm.draw_dashed_line(self.screen, (75, 225, 255), (0, self.height), (0, goal_bottom), 16)

        # ゴールポストのマーカー
        for gx, gcol in ((4, (110, 240, 255)), (self.width - 4, (255, 120, 160))):
            pygame.draw.circle(self.screen, gcol, (gx, goal_top), 7)
            pygame.draw.circle(self.screen, gcol, (gx, goal_bottom), 7)

        # パックの光の軌跡（彗星トレイル）
        if len(self.puck_trail) > 1:
            n = len(self.puck_trail)
            for idx, (tx, ty) in enumerate(self.puck_trail):
                ratio = (idx + 1) / n
                rad = max(2, int(self.puck.radius * 0.75 * ratio))
                col = (int(90 * ratio), int(210 * ratio), int(255 * ratio))
                pygame.draw.circle(self.screen, col, (int(tx), int(ty)), rad)

        for a in self.actor_list:
            a.draw(self.screen)

        # パック本体の光彩
        if self.puck and self.puck.is_alive:
            px, py = int(self.puck.pos.x), int(self.puck.pos.y)
            pygame.draw.circle(self.screen, (150, 240, 255), (px, py), self.puck.radius + 3, 2)

        if flip:
            pygame.display.update()

    def run(self):
        clock = pygame.time.Clock()
        continue_rect = None
        quit_rect = None

        while True:
            clock.tick(60)
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    pygame.quit()
                    return

                if self.state == "title":
                    if event.type == pygame.MOUSEBUTTONDOWN or (
                        event.type == pygame.KEYDOWN and event.key in (pygame.K_SPACE, pygame.K_RETURN)
                    ):
                        self.state = "playing"
                elif self.state == "choice":
                    if event.type == pygame.KEYDOWN:
                        if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                            self.reset_match()
                            self.state = "playing"
                        elif event.key == pygame.K_q:
                            pygame.quit()
                            return
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        if continue_rect and continue_rect.collidepoint(event.pos):
                            self.reset_match()
                            self.state = "playing"
                        elif quit_rect and quit_rect.collidepoint(event.pos):
                            pygame.quit()
                            return

            if self.state == "title":
                self.title_tick += 1
                for pl in (self.planet1, self.planet2):
                    pl.angle += pl.angular_speed * self.world.dt
                    pl.pos = pl.get_pos_at_angle(pl.angle)
                spm.draw_title(
                    self.screen,
                    self.title_font,
                    self.subtitle_font,
                    self.prompt_font,
                    self.hint_font,
                    self.title_tick,
                    self.width,
                    self.height,
                    self.planet1,
                    self.planet2,
                    self.blackholes,
                    background=self.space_bg,
                )
            elif self.state == "playing":
                self.update()
                if self.score_counter.get_winner() is not None:
                    self.state = "choice"
                self.draw()
            elif self.state == "choice":
                self.draw(flip=False)
                continue_rect, quit_rect = self.score_counter.draw_choice(
                    self.screen, mouse_pos=pygame.mouse.get_pos()
                )
                pygame.display.update()



if __name__ == "__main__":
    AppMain().run()
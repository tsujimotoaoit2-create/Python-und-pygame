import pygame
import random
import math

PgVector = pygame.math.Vector2

class World:
    def __init__(self, width, height, dt=1.0, gravity_acc=(0, 0), goal_width=300):
        self.width = width
        self.height = height
        self.size = (width, height)
        self.dt = dt
        self.gravity_acc = PgVector(gravity_acc)
        self.time = 0.0
        self.entities = []
        self.goal_width = goal_width

    def add_entity(self, entity):
        self.entities.append(entity)

    def update(self):
        for entity in self.entities:
            entity.update()

    def draw(self, screen):
        for entity in self.entities:
            entity.draw(screen)

def draw_title(screen, title_font, subtitle_font, prompt_font, hint_font, title_tick, width, height, planet1, planet2, blackholes):
    screen.fill(pygame.Color("black"))
    # 背景としてコート・惑星・ブラックホールを描画
    pygame.draw.line(screen, (40, 40, 40), (width // 2, 0), (width // 2, height), 2)
    for pl in (planet1, planet2):
        pl.draw(screen)
    for bh in blackholes:
        bh.draw(screen)
        pygame.draw.circle(screen, (140, 80, 220), bh.pos, bh.radius, 2)

    # 半透明オーバーレイで文字を見やすくする
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    overlay.fill((0, 0, 12, 150))
    screen.blit(overlay, (0, 0))

    # タイトルロゴ（影付き）
    title_str = "GRAVITY AIR HOCKEY"
    shadow = title_font.render(title_str, True, (0, 90, 130))
    title = title_font.render(title_str, True, pygame.Color("cyan"))
    title_rect = title.get_rect(center=(width // 2, height // 2 - 120))
    screen.blit(shadow, title_rect.move(4, 4))
    screen.blit(title, title_rect)

    # サブタイトル
    sub = subtitle_font.render("Planets & Blackholes Edition", True, (200, 180, 255))
    screen.blit(sub, sub.get_rect(center=(width // 2, height // 2 - 45)))

    # 点滅するスタート案内
    if (title_tick // 30) % 2 == 0:
        prompt = prompt_font.render("CLICK or PRESS SPACE / ENTER TO START", True, pygame.Color("white"))
        screen.blit(prompt, prompt.get_rect(center=(width // 2, height // 2 + 80)))

    # 操作説明
    hint = hint_font.render("Mouse: Move Mallet (Left Half)   |   ESC: Quit", True, (150, 160, 175))
    screen.blit(hint, hint.get_rect(center=(width // 2, height - 90)))

    pygame.display.update()


def draw_dashed_line(surface, color, start, end, width=2, dash_length=12, gap_length=8):
    """start から end まで破線を描画する"""
    p1 = pygame.Vector2(start)
    p2 = pygame.Vector2(end)
    total_vec = p2 - p1
    total_len = total_vec.length()
    if total_len == 0:
        return

    direction = total_vec / total_len
    step = dash_length + gap_length
    dist = 0.0

    while dist < total_len:
        seg_start = p1 + direction * dist
        seg_end = p1 + direction * min(dist + dash_length, total_len)
        pygame.draw.line(surface, color, seg_start, seg_end, width)
        dist += step

def draw_arrow(surface, color, start, end, width=2, head_length=12, head_width=8,):
    start_v = pygame.Vector2(start)
    end_v = pygame.Vector2(end)
    diff = end_v - start_v
    length = diff.length()

    if length == 0:
        return

    unit = diff / length
    perp = pygame.Vector2(-unit.y, unit.x)  # 垂直な単位ベクトル

    # 矢印が先端より短い場合は三角形を縮小して崩れを防ぐ
    hl = min(head_length, length)
    head_base = end_v - unit * hl

    left = head_base + perp * (head_width / 2)
    right = head_base - perp * (head_width / 2)

    # 軸（太い線が先端からはみ出さないよう head_base まで描画）
    if length > hl:
        pygame.draw.line(surface, color, start_v, head_base, width)

    # 先端の三角形
    pygame.draw.polygon(surface, color, [end_v, left, right])


class Particle:
    def __init__(self, pos, vel, world, radius=10.0, color=(0, 128, 0),  postmove_strategy=None):
        self.is_alive = True
        self.pos = pygame.math.Vector2(pos)
        self.vel = pygame.math.Vector2(vel)
        self.world = world
        self.radius = radius
        self.color = pygame.Color(color)
        self.postmove_strategy = postmove_strategy
        self.bounce_count = 0  

    def update(self):
        self.vel += self.world.gravity_acc * self.world.dt
        self.pos += self.vel * self.world.dt
        if self.postmove_strategy is not None:
            self.postmove_strategy(self)
        else:
            self.update_after_move()

    def update_after_move(self):
        if self.x < 0 or self.x > self.world.width or self.y > self.world.height:
            self.is_alive = False

    def draw(self, screen):
        pygame.draw.circle(screen, self.color, (self.x, self.y), self.radius)

    @property
    def x(self):
        return self.pos.x

    @property
    def y(self):
        return self.pos.y

def compute_viscous_damping_force(viscous_damping, vel):
    return -viscous_damping * vel


def integrate_symplectic(pos, vel, force, mass, dt):
    vel_new = vel + force / mass * dt
    pos_new = pos + vel_new * dt
    return pos_new, vel_new


class CircleDrawer:
    def __init__(self, color, width):
        self.color = pygame.Color(color)
        self.width = width

    def __call__(self, screen, center, radius):
        pygame.draw.circle(screen, self.color, center, radius, self.width)

class PointMass:
    def __init__(self, pos, vel, world, radius=10.0, mass=10.0,
                viscous_damping=0.01, restitution=0.5, drawer=None):
        self.is_alive = True
        self.world = world
        self.drawer = drawer or CircleDrawer("blue", 1)

        self.pos = PgVector(pos)
        self.vel = PgVector(vel)
        self.radius = radius
        self.mass = mass
        self.viscous_damping = viscous_damping
        self.restitution = restitution

        self.total_force = PgVector((0, 0))
        self.message_list = []

    def update(self):
        self.generate_force()
        self.move()
        self.total_force = PgVector((0, 0))
        self.message_list.clear()

    def draw(self, screen):
        self.drawer(screen, self.pos, self.radius)

    def receive_force(self, force):
        self.total_force += PgVector(force)

    def receive_message(self, msg):
        self.message_list.append(msg)

    def generate_force(self):
        force_v = compute_viscous_damping_force(self.viscous_damping, self.vel)
        self.receive_force(force_v)

    def move(self):
        self.pos, self.vel = \
            integrate_symplectic(self.pos, self.vel, self.total_force, self.mass, self.world.dt)
        
        for msg in self.message_list:
            if msg["type"] == "floor_hit" and self.vel.y > 0:
                # constrain y on or above floor
                self.pos.y = msg["y"] - self.radius

def compute_impact_force_by_fixture(p, normal, point_included, dt):
    invasion = normal.dot(p.pos - point_included)
    if invasion + p.radius > 0 and normal.dot(p.vel) > 0:
        e = p.restitution
        v = normal.dot(p.vel)
        m = p.mass
        f = normal * (-(e + 1) * v) * m / dt
    else:
        f = None
    return f

class Boundary:
    def __init__(self, normal, point_included, world, actor_list,
                target_condition=None, drawer=None, y_range=None):
        self.is_alive = True
        self.world = world
        self.drawer = drawer or (lambda surface: None)

        self.normal = PgVector(normal).normalize()
        self.point_included = PgVector(point_included)
        self.actor_list = actor_list
        self.y_range = y_range
        if target_condition is None:
            self.target_condition = is_point_mass
        else:
            self.target_condition = target_condition

    def update(self):
        self.generate_force()

    def draw(self, surface):
        self.drawer(surface)

    def generate_force(self):
        plist = [a for a in self.actor_list if self.target_condition(a, PointMass)]
        for p in plist:
            if self.y_range is not None:
                y_min, y_max = self.y_range
                if not (y_min <= p.pos.y <= y_max):
                    continue  # ゴール領域なので跳ね返さない
            f = compute_impact_force_by_fixture(p, self.normal, self.point_included, self.world.dt)
            if f is None:
                continue
            p.receive_force(f)
                
class ScoreCounter:
    def __init__(self, width, height, actor_list, screen):
        self.width = width
        self.height = height
        self.actor_list = actor_list
        self.screen = screen
        self.mypoint = 0
        self.enemypoint = 0
        self.is_alive = True  # actor_list から消えないように True にする
        self.font = pygame.font.SysFont(None, 48)
        self.status_font = pygame.font.SysFont(None, 36)
        self.result_font = pygame.font.SysFont(None, 96)
        self.button_font = pygame.font.SysFont(None, 44)

    def get_winner(self):
        """10点先取、9-9以降は2点差がついた時点で勝者を返す"""
        if self.mypoint >= 10 and self.mypoint - self.enemypoint >= 2:
            return "player"
        if self.enemypoint >= 10 and self.enemypoint - self.mypoint >= 2:
            return "enemy"
        return None

    def is_deuce_phase(self):
        return self.mypoint >= 9 and self.enemypoint >= 9 and self.get_winner() is None

    def update(self):
        # actor_list の中からボール（PointMass）を探す
        for actor in self.actor_list:
            if isinstance(actor, PointMass) and actor.is_alive:
                # 完全に画面外へ出たか判定（半径分を考慮）
                if actor.pos.x < -actor.radius:
                    self.enemypoint += 1
                    actor.is_alive = False  # 二重カウント防止＆ボール消去
                elif actor.pos.x > self.width + actor.radius:
                    self.mypoint += 1
                    actor.is_alive = False  # 二重カウント防止＆ボール消去

    def draw(self, screen):
        # 画面上部中央にスコアを描画
        score_text = f"{self.mypoint}  -  {self.enemypoint}"
        img = self.font.render(score_text, True, pygame.Color("white"))
        rect = img.get_rect(center=(self.width // 2, 40))
        screen.blit(img, rect)

        # 9-9以降のデュース・アドバンテージ表示
        if self.is_deuce_phase():
            if self.mypoint == self.enemypoint:
                status_txt, status_color = "DEUCE (Win by 2)", pygame.Color("gold")
            elif self.mypoint > self.enemypoint:
                status_txt, status_color = "ADVANTAGE: PLAYER", pygame.Color("cyan")
            else:
                status_txt, status_color = "ADVANTAGE: AI", pygame.Color("orange")
            s_img = self.status_font.render(status_txt, True, status_color)
            screen.blit(s_img, s_img.get_rect(center=(self.width // 2, 80)))

    def finish(self):
        # ゲーム終了時の勝敗・最終スコア表示
        winner = self.get_winner()
        if winner == "player":
            title_txt, title_color = "YOU WIN!", pygame.Color("cyan")
        else:
            title_txt, title_color = "YOU LOSE!", pygame.Color("red")

        win_img = self.result_font.render(title_txt, True, title_color)
        self.screen.blit(win_img, win_img.get_rect(center=(self.width // 2, self.height // 2 - 110)))

        final_score_txt = f"Final Score: Player {self.mypoint} - {self.enemypoint} AI"
        if max(self.mypoint, self.enemypoint) > 10:
            final_score_txt += "  (DEUCE)"
        img1 = self.font.render(final_score_txt, True, pygame.Color("yellow"))
        self.screen.blit(img1, img1.get_rect(center=(self.width // 2, self.height // 2 - 25)))

    def reset(self):
        self.mypoint = 0
        self.enemypoint = 0
        self.is_alive = True

    def draw_choice(self, screen, mouse_pos=None):
        """勝敗画面に「続ける / やめる」ボタンを描画し、(continue_rect, quit_rect) を返す"""
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 12, 175))
        screen.blit(overlay, (0, 0))

        self.finish()

        btn_w, btn_h = 260, 64
        gap = 60
        cy = self.height // 2 + 80
        continue_rect = pygame.Rect(self.width // 2 - btn_w - gap // 2, cy - btn_h // 2, btn_w, btn_h)
        quit_rect = pygame.Rect(self.width // 2 + gap // 2, cy - btn_h // 2, btn_w, btn_h)

        for rect, label, base_col, hover_col in (
            (continue_rect, "CONTINUE", (20, 110, 140), (40, 165, 200)),
            (quit_rect, "QUIT", (130, 35, 45), (185, 55, 65)),
        ):
            is_hover = mouse_pos is not None and rect.collidepoint(mouse_pos)
            color = hover_col if is_hover else base_col
            pygame.draw.rect(screen, color, rect, border_radius=12)
            pygame.draw.rect(screen, pygame.Color("white"), rect, 2, border_radius=12)
            txt = self.button_font.render(label, True, pygame.Color("white"))
            screen.blit(txt, txt.get_rect(center=rect.center))

        hint_txt = "Click button  |  SPACE / ENTER: Continue   Q / ESC: Quit"
        hint_img = self.status_font.render(hint_txt, True, (180, 190, 205))
        screen.blit(hint_img, hint_img.get_rect(center=(self.width // 2, cy + 80)))
        return continue_rect, quit_rect

class Planet:
    """公転する惑星のクラス（予測計算でも共有利用）"""
    def __init__(self, center, orbit_radius, angular_speed, mass, G=500000, softening=30.0):
        self.center = pygame.Vector2(center)
        self.orbit_radius = orbit_radius
        self.angular_speed = angular_speed
        self.angle = 0.0
        self.mass = mass
        self.G = G
        self.softening = softening
        self.pos = self.get_pos_at_angle(self.angle)

    def get_pos_at_angle(self, angle):
        return self.center + pygame.Vector2(
            math.cos(angle) * self.orbit_radius,
            math.sin(angle) * self.orbit_radius
        )

    def update(self, dt):
        self.angle += self.angular_speed * dt
        self.pos = self.get_pos_at_angle(self.angle)


class OrbitingPlanet:
    """公転しながらパックに万有引力を与えるアクター"""
    def __init__(self, center, orbit_radius, angular_speed, mass, world, puck, G=500.0, radius=30, restitution=0.9, softening=35.0,planet=None, r_min= 2.0):
        self.center = pygame.Vector2(center)
        self.orbit_radius = orbit_radius
        self.angular_speed = angular_speed
        self.angle = 0.0
        self.mass = mass
        self.world = world
        self.puck = puck
        self.planet = planet
        self.G = G
        self.softening = softening
        self.restitution = restitution
        self.radius = radius
        self.radius_min = r_min
        self.is_alive = True
        self.pos = self.get_pos_at_angle(self.angle)

    def get_pos_at_angle(self, angle):
        return self.center + pygame.Vector2(
            math.cos(angle) * self.orbit_radius,
            math.sin(angle) * self.orbit_radius
        )

    def compute_gravity_accel(self, target_pos, planet_pos):
        """AIの予測計算からも共通で呼び出す重力加速度関数"""
        diff = planet_pos - pygame.Vector2(target_pos)
        dist_sq = diff.length_squared()
        if dist_sq == 0:
            return pygame.Vector2(0, 0)
        
        r_min_sq = self.radius_min ** 2
        effective_dist_sq = max(dist_sq, r_min_sq)
        accel_mag = (self.G * self.mass) / (effective_dist_sq + self.softening ** 2)
        return diff.normalize() * accel_mag
        

    def update(self):
        dt = self.world.dt
        self.angle += self.angular_speed * dt
        self.pos = self.get_pos_at_angle(self.angle)

        # パックが存在すれば重力を適用
        if self.puck and self.puck.is_alive:
            accel = self.compute_gravity_accel(self.puck.pos, self.pos)
            self.puck.vel = pygame.Vector2(self.puck.vel) + accel * dt

    def draw(self, screen):
        # 公転軌道と重力圏のガイド円
        pygame.draw.circle(screen, (40, 50, 65), self.center, self.orbit_radius, 1)
        pygame.draw.circle(screen, (60, 55, 35), self.pos, 80, 1)
        pygame.draw.circle(screen, pygame.Color("yellow"), self.pos, self.radius)

class Blackhole:
    """ブラックホールのようにパックを吸い込むアクター"""
    def __init__(self, pos, mass, world, puck, G=500.0, softening=35.0):
        self.pos = pygame.Vector2(pos)
        self.mass = mass
        self.world = world
        self.puck = puck
        self.G = G
        self.softening = softening
        self.radius = 18
        self.is_alive = True

    def compute_gravity_accel(self, target_pos):
        """AIの予測計算からも共通で呼び出す重力加速度関数"""
        diff = self.pos - pygame.Vector2(target_pos)
        dist_sq = diff.length_squared()
        force_mag = (self.G * self.mass) / (dist_sq + self.softening ** 2)
        if dist_sq > 0:
            return diff.normalize() * force_mag
        return pygame.Vector2(0, 0)

    def update(self):
        dt = self.world.dt

        # パックが存在すれば重力を適用
        if self.puck and self.puck.is_alive:
            accel = self.compute_gravity_accel(self.puck.pos)
            self.puck.vel = pygame.Vector2(self.puck.vel) + accel * dt

    def draw(self, screen):
        pygame.draw.circle(screen, (30, 30, 30), self.pos, 80, 1)
        pygame.draw.circle(screen, pygame.Color("black"), self.pos, self.radius)

    def warp_pack_to_another(self, target_pos):
        """パックを別の位置にワープさせる（ブラックホールの中心に吸い込まれたとき）"""
        if self.puck and self.puck.is_alive:
            self.puck.pos = pygame.Vector2(target_pos)
            self.puck.vel = pygame.Vector2(0, 0)


class BaseMallet:
    """四角いマレットの共通基底クラス（円形パックとの衝突判定）"""
    def __init__(self, pos, radius1, radius2, color, world, puck):
        self.pos = pygame.Vector2(pos)
        self.prev_pos = pygame.Vector2(pos)
        self.vel = pygame.Vector2(0, 0)
        self.radius1 = radius1  # 縦の半径（高さの半分）
        self.radius2 = radius2  # 横の半径（幅の半分）
        self.color = color
        self.world = world
        self.puck = puck
        self.is_alive = True

    def get_polygon_points(self):
        # 左上 → 右上 → 右下 → 左下 の4隅
        return [
            (self.pos.x - self.radius2, self.pos.y - self.radius1),
            (self.pos.x + self.radius2, self.pos.y - self.radius1),
            (self.pos.x + self.radius2, self.pos.y + self.radius1),
            (self.pos.x - self.radius2, self.pos.y + self.radius1),
        ]

    def resolve_puck_collision(self):
        if not (self.puck and self.puck.is_alive):
            return False

        puck_pos = pygame.Vector2(self.puck.pos)
        puck_vel = pygame.Vector2(self.puck.vel)
        r = self.puck.radius

        # 1. 四角形の上でパックの中心に一番近い点（最近接点）を求める
        closest_x = max(self.pos.x - self.radius2, min(puck_pos.x, self.pos.x + self.radius2))
        closest_y = max(self.pos.y - self.radius1, min(puck_pos.y, self.pos.y + self.radius1))
        closest = pygame.Vector2(closest_x, closest_y)

        diff = puck_pos - closest
        dist = diff.length()

        # 距離がパックの半径以上なら衝突していない
        if dist >= r:
            return False

        # 2. 法線ベクトルとめり込み量を決定
        if dist > 0:
            # 通常の衝突（辺や角に当たったとき）
            normal = diff.normalize()
            penetration = r - dist
        else:
            # パックの中心が四角形の中に入り込んだとき
            dx = puck_pos.x - self.pos.x
            dy = puck_pos.y - self.pos.y
            overlap_x = self.radius2 - abs(dx)
            overlap_y = self.radius1 - abs(dy)

            if overlap_x < overlap_y:
                normal = pygame.Vector2(1 if dx >= 0 else -1, 0)
                penetration = overlap_x + r
            else:
                normal = pygame.Vector2(0, 1 if dy >= 0 else -1)
                penetration = overlap_y + r

        # 3. めり込み解消と相対速度による跳ね返り
        puck_pos += normal * penetration
        rel_vel = puck_vel - self.vel
        vel_along_normal = rel_vel.dot(normal)

        if vel_along_normal < 0:
            restitution = 1.05
            puck_vel += normal * (-(1 + restitution) * vel_along_normal)

        self.puck.pos = puck_pos
        self.puck.vel = puck_vel
        return True

    def move_and_resolve(self, next_pos, step_size=4.0):
        """現在位置から next_pos まで step_size ごとに刻みながら衝突判定を行う"""
        dt = self.world.dt
        start_pos = pygame.Vector2(self.pos)
        next_pos = pygame.Vector2(next_pos)
        move_vec = next_pos - start_pos
        move_dist = move_vec.length()

        # 打ち返し計算用の速度を先に算出
        self.vel = move_vec / dt if dt > 0 else pygame.Vector2(0, 0)

        # 移動距離に応じて分割数を決定（静止時でも最低1回は判定）
        steps = max(1, int(move_dist / step_size) + 1)
        for i in range(1, steps + 1):
            self.pos = start_pos.lerp(next_pos, i / steps)
            self.resolve_puck_collision()

        self.prev_pos = pygame.Vector2(self.pos)

    def draw(self, screen):
        pygame.draw.polygon(screen, pygame.Color(self.color), self.get_polygon_points())

class PlayerMallet(BaseMallet):
    """マウスで操作するプレイヤー側マレット"""
    def update(self):
        width, height = self.world.size
        mx, my = pygame.mouse.get_pos()

        # 左半分のコート内に移動制限
        next_x = max(self.radius2, min(width // 2 - self.radius2, mx))
        next_y = max(self.radius1, min(height - self.radius1, my))
        self.move_and_resolve((next_x, next_y))

class AIMallet(BaseMallet):
    """重力を先読みして防衛ラインへ移動するAIマレット"""
    def __init__(
        self,
        home_pos,
        defense_x,
        planet1,
        planet2,
        world,
        puck,
        max_speed=11.5,
        lookahead_steps=60,
        min_x_margin=20,
        max_x_margin=20,
        blackholes=None,
    ):
        super().__init__(home_pos, radius1=35, radius2=10, color="red", world=world, puck=puck)
        self.home_pos = pygame.Vector2(home_pos)
        self.defense_x = defense_x
        self.planet1 = planet1
        self.planet2 = planet2
        self.blackholes = list(blackholes) if blackholes else []
        self.max_speed = max_speed
        self.lookahead_steps = lookahead_steps
        self.min_x_margin = min_x_margin
        self.max_x_margin = max_x_margin
        self.target_pos = pygame.Vector2(home_pos)
        self.frame_counter = 0
    
    def predict_intercept(self, add_noise=True):
        sim_dt = self.world.dt
        _, height = self.world.size
        sim_pos = pygame.Vector2(self.puck.pos)
        sim_vel = pygame.Vector2(self.puck.vel)
        planets = [p for p in (self.planet1, self.planet2) if p is not None]
        sim_angles = [p.angle for p in planets]
        r = self.puck.radius

        for _ in range(self.lookahead_steps):
            total_accel = pygame.Vector2(0, 0)
            for idx, pl in enumerate(planets):
                sim_angles[idx] += pl.angular_speed * sim_dt
                sim_planet_pos = pl.get_pos_at_angle(sim_angles[idx])
                total_accel += pl.compute_gravity_accel(sim_pos, sim_planet_pos)
            for bh in self.blackholes:
                total_accel += bh.compute_gravity_accel(sim_pos)

            sim_vel += total_accel * sim_dt
            if sim_vel.length_squared() > 18.0 * 18.0:
                sim_vel.scale_to_length(18.0)
            sim_pos += sim_vel * sim_dt

            # 上下壁の反射予測
            if sim_pos.y < r:
                sim_pos.y = r
                sim_vel.y *= -1
            elif sim_pos.y > height - r:
                sim_pos.y = height - r
                sim_vel.y *= -1

            if sim_pos.x >= self.defense_x:
                noise_y = random.uniform(-12, 12) if add_noise else 0.0
                pred_y = max(r, min(height - r, sim_pos.y + noise_y))
                return pygame.Vector2(self.defense_x, pred_y)

        return pygame.Vector2(self.defense_x, sim_pos.y)
    # predict_intercept() と draw() は元のまま

    def _clamp_to_right_half(self, pos):
        width, height = self.world.size
        min_x = width // 2 + self.radius2 + self.min_x_margin
        max_x = width - self.radius2 - self.max_x_margin
        min_y = self.radius1
        max_y = height - self.radius1

        x = max(min_x, min(max_x, pos.x))
        y = max(min_y, min(max_y, pos.y))
        return pygame.Vector2(x, y)

    def update(self):
        dt = self.world.dt
        self.frame_counter += 1
        puck_pos = pygame.Vector2(self.puck.pos)
        puck_vel = pygame.Vector2(self.puck.vel)
        width, _ = self.world.size

        in_right_half = puck_pos.x >= width // 2
        approaching = puck_vel.x > 0 and puck_pos.x > self.defense_x - 260

        if in_right_half or approaching:
            if self.frame_counter % 2 == 0:
                pred = self.predict_intercept()
                self.target_pos = pygame.Vector2(pred.x, pred.y)

            # パックがAIよりゴール側にあるときは追い越さず手前へ下がって構える
            if puck_pos.x > self.pos.x + self.radius2 * 0.5:
                self.target_pos.x = puck_pos.x - (self.radius2 + self.puck.radius + 18)
                self.target_pos.y = puck_pos.y
            else:
                lead_x = puck_pos.x - 12
                self.target_pos.x = max(self.defense_x, min(width - self.max_x_margin, lead_x))
        else:
            self.target_pos = pygame.Vector2(self.home_pos)

        self.target_pos = self._clamp_to_right_half(self.target_pos)

        to_target = self.target_pos - self.pos
        dist = to_target.length()
        if dist > 1.0:
            next_pos = self.pos + to_target.normalize() * min(dist, self.max_speed * dt)
        else:
            next_pos = self.pos

        self.move_and_resolve(next_pos)

    def resolve_puck_collision(self):
        prev_vel = pygame.Vector2(self.puck.vel)
        collided = super().resolve_puck_collision()
        if collided and self.puck and self.puck.is_alive:
            cur_vel = pygame.Vector2(self.puck.vel)
            # 自陣（左）方向への強い押し込みだけ抑える自爆ガード
            if self.puck.pos.x > self.pos.x and cur_vel.x < -abs(prev_vel.x) * 0.8:
                cur_vel.x *= 0.25
                self.puck.vel = cur_vel
        return collided

def compute_impact_force_between_points_and_planet(p, planet, dt):
    """惑星とパックの衝突時の力を計算する（惑星は固定されている前提）"""
    diff = p.pos - planet.pos
    dist = diff.length()
    if dist < p.radius + planet.radius and diff.dot(p.vel) < 0:
        normal = diff.normalize()
        e = planet.restitution
        v = normal.dot(p.vel)
        m = planet.mass
        f = normal * (-(e + 1) * v) * m / dt
        return f
    return None

def is_point_mass(actor, cls):
    return isinstance(actor, cls)
class CollisionResolver:
    def __init__(self, world, actor_list, target_condition=None):
        self.world = world
        self.actor_list = actor_list
        self.is_alive = True

        if target_condition is None:
            self.target_condition = is_point_mass
        else:
            self.target_condition = target_condition

    def update(self):
        self.resolve_collisions()

    def resolve_collisions(self):
        plist1 = [
            a for a in self.actor_list
            if self.target_condition(a, PointMass)
        ]
        plist2 = [
            a for a in self.actor_list
            if self.target_condition(a, OrbitingPlanet)
        ]

        for p1 in plist1:
            for p2 in plist2:
                if not (p1.is_alive and p2.is_alive):
                    continue

                diff = pygame.Vector2(p1.pos) - pygame.Vector2(p2.pos)
                dist = diff.length()
                min_dist = p1.radius + p2.radius

                if dist < min_dist:
                    if dist > 0:
                        normal = diff / dist
                    else:
                        # 完全に同じ座標になった場合のゼロ除算対策
                        normal = pygame.Vector2(1, 0)

                    # 1. めり込みを即座に解消して惑星の外側へ押し出す
                    p1.pos = pygame.Vector2(p2.pos) + normal * min_dist

                    # 2. 公転する惑星の速度を考慮した相対速度で跳ね返す
                    planet_vel = pygame.Vector2(
                        -math.sin(p2.angle), math.cos(p2.angle)
                    ) * (p2.orbit_radius * p2.angular_speed)
                    p1_vel = pygame.Vector2(p1.vel)
                    rel_vel = p1_vel - planet_vel
                    vel_along_normal = rel_vel.dot(normal)

                    if vel_along_normal < 0:
                        p1_vel += normal * (-(1.0 + p2.restitution) * vel_along_normal)
                        p1.vel = p1_vel
    
    def draw(self, screen):
        pass  # 衝突解決器自体は描画しない

import pygame

pygame.init()
screen = pygame.display.set_mode((600, 400))
clock = pygame.time.Clock()

while True:
    clock.tick(60)  # CPU負荷を抑えるためFPSを60に制限
    screen.fill(pygame.Color('black'))
    pygame.draw.polygon(screen, pygame.Color('red'), [(100, 100), (200, 100), (150, 50)])
    pygame.display.update()
    should_quit = False
    
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            should_quit = True
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                should_quit = True
            elif event.key == pygame.K_b:
                pass
    if should_quit:
        break

pygame.quit()
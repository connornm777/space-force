"""Space Force: build a rocket out of parts, then fly it. Run with: python main.py"""
import copy

import pygame

from editor import Editor
from flight import Flight

SIZE = (1400, 860)
FPS = 60


class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Space Force")
        self.surface = pygame.display.set_mode(SIZE, pygame.RESIZABLE)
        self.editor = Editor(self.launch)
        self.screen = self.editor

    def launch(self, parts, start):
        self.screen = Flight(lambda: copy.deepcopy(parts), start, self.land)

    def land(self):
        self.screen = self.editor

    def frame(self, events, dt):
        for e in events:
            self.screen.handle(e)
        self.screen.update(dt)
        self.screen.draw(pygame.display.get_surface())

    def run(self):
        clock = pygame.time.Clock()
        while True:
            dt = clock.tick(FPS) / 1000
            events = pygame.event.get()
            if any(e.type == pygame.QUIT for e in events):
                break
            self.frame(events, dt)
            pygame.display.flip()
        pygame.quit()


if __name__ == "__main__":
    Game().run()

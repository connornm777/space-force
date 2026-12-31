"""Space Force: build a rocket out of parts, then fly it. Run with: python main.py"""
import copy

import pygame

import missions
import sound
from career import Career
from editor import Editor
from flight import Flight
from menu import LevelMenu
from sound import Sound
from ui import INK, text

SIZE = (1400, 860)
FPS = 60


class Game:
    def __init__(self, size=SIZE, flags=pygame.RESIZABLE):
        pygame.mixer.pre_init(sound.RATE, -16, 2, sound.BUFFER, allowedchanges=0)     # opened once: browsers crash on a second time
        pygame.init()
        pygame.display.set_caption("Space Force")
        self.surface = pygame.display.set_mode(size, flags)
        self.speaker, self.volume_shown = Sound(), 0.0
        self.editor = Editor(self.launch, self.speaker, self.choose_level, Career())
        self.menu = LevelMenu(self.editor, self.back, self.speaker)
        self.screen = self.editor

    def choose_level(self):
        self.screen = self.menu

    def back(self):
        self.screen = self.editor

    def launch(self, parts, start):
        self.screen = Flight(lambda: copy.deepcopy(parts), start, self.land, self.speaker, self.editor.controls, self.editor.career.win if self.editor.career.on else None)

    def land(self):
        """Back to the hangar. A finished mission makes way for the next one."""
        run = self.screen.world.mission
        if run and run.done:
            if not self.editor.career.on:
                self.editor.start = missions.after(run.mission)
            elif not self.editor.career.finished:
                self.editor.start = self.editor.career.next()
        self.screen = self.editor

    def frame(self, events, dt):
        for e in events:
            if e.type == pygame.KEYDOWN and self.speaker.change(e.key):
                self.volume_shown = 1.5
            else:
                self.screen.handle(e)
        self.screen.update(dt)
        surf = pygame.display.get_surface()
        self.screen.draw(surf)
        self.volume_shown -= dt
        if self.volume_shown > 0:
            level = "off" if self.speaker.muted else f"{self.speaker.volume * 100:.0f}%"
            text(surf, f"Sound {level}", (surf.get_width() / 2, surf.get_height() * 0.8), INK, 30, "center")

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

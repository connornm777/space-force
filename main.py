"""Space Force: build a rocket out of parts, then fly it. Run with: python main.py"""
import copy

import pygame

import missions
import sound
from career import Career
from editor import Editor
from flight import Flight
from levels import TEST
from menu import LevelMenu
from sound import Sound
from soundmenu import SoundMenu
from ui import INK, pointers, text

SIZE = (1400, 860)
FPS = 60


class Game:
    def __init__(self, size=SIZE, flags=pygame.RESIZABLE):
        pygame.mixer.pre_init(sound.RATE, -16, 2, sound.BUFFER, allowedchanges=0)     # opened once: browsers crash on a second time
        pygame.init()
        pygame.display.set_caption("Space Force")
        self.surface = pygame.display.set_mode(size, flags)
        self.speaker, self.volume_shown = Sound(), 0.0
        self.sounds = SoundMenu(self.speaker)
        self.editor = Editor(self.launch, self.speaker, self.choose_level, Career())
        self.menu = LevelMenu(self.editor, self.back, self.speaker)
        self.screen = self.editor
        self.pointers = {**pointers(), "menu": pygame.Cursor(pygame.SYSTEM_CURSOR_ARROW)}
        self.aiming = "menu"         # which of these is shown
        self.parked = None           # a flight that goes on when the pilot launches again, see land

    def choose_level(self):
        self.screen = self.menu

    def back(self):
        self.screen = self.editor

    def launch(self, parts, start):
        """Fly. A flight that waits outside the hangar goes on, with the ship as it is now."""
        factory = lambda: copy.deepcopy(parts)
        if self.parked and start is self.parked.start:
            self.screen, self.parked = self.parked, None
            self.screen.come_out(factory)
            return
        if start != TEST:
            self.parked = None
        self.screen = Flight(factory, start, self.land, self.speaker, self.editor.controls, self.editor.career.win if self.editor.career.on else None, self.editor.career.reached)

    def land(self):
        """Back to the hangar. A finished mission makes way for the next one, and a flight at the hangar waits there."""
        flight, career = self.screen, self.editor.career
        self.screen = self.editor
        if flight.start == TEST:
            return
        run = flight.world.mission
        if run:
            if not career.on:
                self.editor.start = missions.after(run.mission) if run.done else flight.start
                if not career.reached(self.editor.start):
                    self.editor.start = flight.start
            elif not career.finished:
                self.editor.start = career.next()
            else:
                self.editor.start = flight.start
        over = run and run.done and not flight.next_wait             # nothing follows, so the next flight is a new one
        if flight.at_hangar and self.editor.start is flight.start and not over:
            self.parked = flight

    def frame(self, events, dt):
        for e in events:
            if e.type == pygame.KEYDOWN and self.speaker.change(e.key):
                self.volume_shown = 1.5
            elif self.speaker.options:
                self.sounds.handle(e)
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_F2:
                self.sounds.show(True)
                if isinstance(self.screen, Flight):
                    self.screen.drop_keys()
            else:
                self.screen.handle(e)
        if self.speaker.options:
            self.sounds.update(dt, getattr(self.screen, "theme", None))
        else:
            self.screen.update(dt)
        flying = isinstance(self.screen, Flight) and not self.screen.paused and not self.speaker.options
        wanted = self.screen.weapon if flying else "menu"
        if self.aiming != wanted:
            self.aiming = wanted
            try:
                pygame.mouse.set_cursor(self.pointers[self.aiming])
            except pygame.error:             # some systems cannot change it
                pass
        surf = pygame.display.get_surface()
        self.screen.draw(surf)
        if self.speaker.options:
            self.sounds.draw(surf)
        self.volume_shown -= dt
        if self.volume_shown > 0 and not self.speaker.options:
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

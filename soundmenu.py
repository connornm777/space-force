"""The sound options: a panel over whatever is on the screen. A flight waits while it is open."""
import pygame

from ui import ACCENT, DIM, INK, LINE, PANEL, Buttons, text

ROWS = [("volume", "Everything"), ("music", "Boss music"), ("effects", "Effects"), ("ambience", "Ambience")]
SAMPLE = "dark"                    # theme to listen to while the music is being set, if none is playing
WIDE, HIGH, BAR = 460, 330, 220


class SoundMenu:
    def __init__(self, speaker):
        self.speaker, self.buttons = speaker, Buttons()
        self.bars, self.drag, self.sample = {}, None, False      # bars: where each slider is on the screen

    def show(self, on):
        self.speaker.set_options(on)
        self.drag, self.sample = None, False
        self.speaker.play("click")

    def handle(self, e):
        if e.type == pygame.KEYDOWN:
            if e.key in (pygame.K_ESCAPE, pygame.K_F2, pygame.K_RETURN):
                self.show(False)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            self.drag = next((name for name, bar in self.bars.items() if bar.inflate(24, 24).collidepoint(e.pos)), None)
            if self.drag:
                self.move(e.pos[0])
            else:
                self.buttons.click(e.pos)
        elif e.type == pygame.MOUSEMOTION and self.drag:
            self.move(e.pos[0])
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1 and self.drag:
            if self.drag in ("volume", "effects"):
                self.speaker.play("gun")
            self.drag = None
            self.speaker.remember()

    def move(self, x):
        bar = self.bars[self.drag]
        self.speaker.set(self.drag, (x - bar.left) / bar.width)
        self.sample = self.sample or self.drag == "music"

    def update(self, dt, theme):
        self.speaker.update(dt, {"space": 0.6}, theme or (SAMPLE if self.sample else None))

    def draw(self, surf):
        w, h = surf.get_size()
        veil = pygame.Surface((w, h), pygame.SRCALPHA)
        veil.fill((5, 7, 12, 150))
        surf.blit(veil, (0, 0))
        box = pygame.Rect(0, 0, WIDE, HIGH)
        box.center = w // 2, h // 2
        pygame.draw.rect(surf, PANEL, box, border_radius=8)
        pygame.draw.rect(surf, LINE, box, 1, border_radius=8)
        text(surf, "Sound", (box.x + 24, box.y + 20), INK, 30)
        self.buttons.clear()
        for k, (name, label) in enumerate(ROWS):
            y, level = box.y + 84 + 44 * k, self.speaker.level_of(name)
            off = self.speaker.muted
            text(surf, label, (box.x + 24, y), DIM if off else INK, 22, "midleft")
            bar = self.bars[name] = pygame.Rect(box.x + 150, y - 3, BAR, 6)
            pygame.draw.rect(surf, LINE, bar, border_radius=3)
            pygame.draw.rect(surf, DIM if off else ACCENT, (bar.x, bar.y, int(level * BAR), 6), border_radius=3)
            pygame.draw.circle(surf, DIM if off else INK, (bar.x + int(level * BAR), y), 9)
            text(surf, f"{level * 100:.0f}%", (box.right - 24, y), DIM, 20, "midright")
        y = box.bottom - 56
        self.buttons.add(surf, (box.x + 24, y, 190, 34), "Muted" if self.speaker.muted else "Mute all", self.speaker.mute, self.speaker.muted)
        self.buttons.add(surf, (box.right - 214, y, 190, 34), "Close (F2)", lambda: self.show(False))

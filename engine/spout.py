"""Sortie Spout (#316) : partage l'image de la projection avec un autre logiciel du meme PC (MadMapper...), a une taille fixe a part.

Meme principe que l'enregistrement (`engine/recorder.py`) : le rendu dessine UNE fois par image (`Renderer.draw` integre ses animations image par image),
vers une cible hors ecran a la taille Spout ; la texture est envoyee directement (GPU, sans lecture CPU) et la fenetre en recoit une copie qui garde le
rapport. Pendant un enregistrement c'est lui qui garde la cible : Spout envoie alors l'image de l'enregistrement (sa taille).
`SpoutGL` est facultatif (`engine.deps`) ; une erreur ne plante jamais la projection (un message, sortie coupee jusqu'a ce que la case soit decochee)."""
from __future__ import annotations

import sys
from typing import Callable

from core import spout as core_spout
from engine import deps
from engine.deps import moderngl

GL_TEXTURE_2D = 0x0DE1


class SpoutSender:
    """Un expediteur Spout (enveloppe de `SpoutGL.SpoutSender`). `send` demande un contexte OpenGL courant (le fil GL)."""

    def __init__(self) -> None:
        self._snd = None

    @staticmethod
    def available() -> bool:
        return deps.SpoutGL is not None and sys.platform == "win32"

    def open(self, name: str) -> bool:
        try:
            self._snd = deps.SpoutGL.SpoutSender()
            self._snd.setSenderName(name)
            return True
        except Exception:
            self._snd = None
            return False

    def send(self, texture_id: int, size: tuple[int, int]) -> bool:
        """Envoie la texture OpenGL (inversee : le SDK Spout l'attend ainsi, a confirmer a l'oeil dans MadMapper). Faux en cas d'echec."""
        if self._snd is None:
            return False
        try:
            return bool(self._snd.sendTexture(int(texture_id), GL_TEXTURE_2D, int(size[0]), int(size[1]), True, 0))
        except Exception:
            return False

    def close(self) -> None:
        snd, self._snd = self._snd, None
        if snd is not None:
            try:
                snd.releaseSender()
            except Exception:
                pass


class SpoutControl:
    """Ce que la boucle GL possede : zero ou un expediteur Spout. Elle appelle `frame_target` avant `Renderer.draw` et `after_draw` apres ; `close` a la
    fermeture de la projection. `s.status["msg"]` recoit l'unique message d'erreur."""

    def __init__(self, s, ctx, renderer, sender_factory: Callable = SpoutSender, available: Callable[[], bool] | None = None) -> None:
        self.s, self.ctx, self.renderer = s, ctx, renderer
        self._factory = sender_factory
        self._available = available if available is not None else SpoutSender.available
        self._sender = None
        self._tex = self._fbo = None
        self._size: tuple[int, int] | None = None
        self._failed = False                    # erreur : la sortie reste coupee jusqu'a ce que la case soit decochee

    @property
    def active(self) -> bool:
        return self._sender is not None

    def _fail(self, reason: str) -> None:
        self.s.status["msg"] = f"Sortie Spout indisponible : {reason}"
        self._failed = True
        self._stop()

    def _stop(self) -> None:
        self._release_target()
        sender, self._sender = self._sender, None
        if sender is not None:
            sender.close()

    def _release_target(self) -> None:
        if self._fbo is not None:
            self._fbo.release()
        if self._tex is not None:
            self._tex.release()
        self._tex = self._fbo = self._size = None

    def frame_target(self, params: dict, target, draw_size: tuple[int, int], recording_active: bool):
        """(cible, taille) du rendu de cette image : celle recue si la sortie est coupee ou si un enregistrement est en cours, sinon la cible Spout."""
        try:
            wanted = float(params.get("spout_on", 0.0)) >= 0.5
        except (TypeError, ValueError):
            wanted = False
        if not wanted:
            self._stop()
            self._failed = False
            return target, draw_size
        if self._failed:
            return target, draw_size
        if self._sender is None:
            if not self._available():
                self._fail("module SpoutGL absent ou systeme non Windows")
                return target, draw_size
            sender = self._factory()
            if not sender.open(core_spout.SENDER_NAME):
                self._fail("l'expediteur n'a pas pu s'ouvrir")
                return target, draw_size
            self._sender = sender
        if recording_active:
            return target, draw_size
        want = core_spout.size_of(params.get("spout_size", core_spout.DEFAULT_SIZE))
        if self._size != want:
            self._release_target()
            self._tex = self.ctx.texture(want, 4)
            self._tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self._fbo = self.ctx.framebuffer(color_attachments=[self._tex])
            self._size = want
        return self._fbo, want

    def after_draw(self, screen, screen_size: tuple[int, int], rec_source) -> None:
        """Apres le rendu : envoie l'image (celle de l'enregistrement s'il y en a un, sinon la cible Spout) et, hors enregistrement, la copie dans la fenetre.
        `rec_source` : `(texture, taille)` de l'enregistrement, `None` sans enregistrement, `False` s'il s'est arrete pendant cette image (sa texture est liberee :
        rien n'est envoye, la cible Spout reprend a l'image suivante)."""
        if self._sender is None or rec_source is False:
            return
        if rec_source is not None:
            tex, size = rec_source
        elif self._tex is not None:
            tex, size = self._tex, self._size
            self.renderer.blit_fit(screen, tex, size, screen_size)
        else:
            return
        if not self._sender.send(tex.glo, size):
            self._fail("l'envoi a echoue")

    def close(self) -> None:
        self._stop()

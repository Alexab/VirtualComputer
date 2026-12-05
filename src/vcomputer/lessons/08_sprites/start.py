"""Урок 8. Маленький спрайт и прозрачный фон."""

import vcomputer as vc

vc.set_mode(vc.MODE_GFX)
vc.gfx.clear(vc.DARK_BLUE)
vc.gfx.sprite(40, 35, ["..##..", ".####.", "######", "##..##"], {"#": vc.YELLOW})
vc.gfx.sprite(80, 35, ["..##..", ".####.", "######", "##..##"], {"#": vc.PINK})
vc.vsync(60)

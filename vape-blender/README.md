# Vape app for Blender

An animated box-mod vape with live controls. Works in Blender 4.0 and newer.

1. Open `vape_app.blend` and choose **Allow Execution** when Blender asks about scripts.
2. In the 3D view press `N`, open the **Vape** tab, and press **Start app**.
3. Hold `F` (or the metal button on the vape) to inhale. Let go to blow.

| Key | Does |
| --- | --- |
| `1` `2` `3` `4` | Cloud, rings, tornado, dragon |
| `+` `-` | Watts: more power, bigger clouds |
| `C` | Next flavour |
| `L` | Lights: solid, rainbow, pulse, party |
| `X` | Take apart or put back together |
| `R` | Refill and charge |
| `Esc` | Stop |

Press Space without starting the app to play the built-in 18 second show.
The first start can look white for a moment while Blender prepares the materials.

`vape_app.py` builds everything. To rebuild from scratch, run it in Blender's Scripting tab.

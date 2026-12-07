"""The overlay hotkeys' clash check against the game's keyboard binds (app.keyclash)."""

import unittest

from app import keyclash

DEFAULTS = b"""<profile><actionmap name="spaceship_power">
  <action name="v_shields_up" keyboard="f7"/>
  <action name="v_shields_down" keyboard="f7+lalt"/>
  <action name="v_reset"><keyboard input="f8"/></action>
  <action name="v_mouse" keyboard="mouse1"/>
  <action name="v_moved" keyboard="rctrl+p"/>
</actionmap></profile>"""

PLAYER = b"""<ActionMaps><ActionProfiles profileName="default"><actionmap name="spaceship_power">
  <action name="v_moved"><rebind input="kb1_ralt+home"/></action>
  <action name="v_reset"><rebind input="kb1_ "/></action>
</actionmap></ActionProfiles></ActionMaps>"""


class KeyClashTest(unittest.TestCase):
    def test_combo_names(self):
        self.assertEqual(keyclash.combo("f7+lalt"), "Alt+F7")
        self.assertEqual(keyclash.combo("lalt+f7"), "Alt+F7")
        self.assertEqual(keyclash.combo("rctrl+lshift+o"), "Ctrl+Shift+O")
        self.assertEqual(keyclash.combo("pgdn"), "PgDown")
        self.assertIsNone(keyclash.combo("mouse1"))
        self.assertIsNone(keyclash.combo("np_5"))
        self.assertIsNone(keyclash.combo("lshift"))

    def test_defaults_and_rebinds(self):
        t = keyclash.build(DEFAULTS, PLAYER, {("spaceship_power", "v_shields_up"): "Shields - Increase"})
        self.assertEqual(t["F7"], ["Shields - Increase"])
        self.assertEqual(t["Alt+F7"], ["v_shields_down"])
        self.assertNotIn("F8", t)                 # unbound by the player
        self.assertNotIn("Ctrl+P", t)             # moved by the player…
        self.assertEqual(t["Alt+Home"], ["v_moved"])   # …to here


if __name__ == "__main__":
    unittest.main()

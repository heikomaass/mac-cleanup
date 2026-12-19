"""Feste Werte: Schutzlisten, Systemordner, Pfade."""

DAY = 86400
TRASH = "/usr/bin/trash"

# Nie anfassen, auch wenn keine passende App/kein Plugin gefunden wird.
PROTECTED_WORDS = (
    "apple", "ableton", "cycling74", "fabfilter", "soundtoys", "cableguys",
    "waldorf", "valhalla", "u-he", "d16", "sonicacademy", "focusrite",
    "paceap", "ilok", "keepass", "1password", "bitwarden", "keychain",
)
# Gemeinsam genutzte Frameworks: lassen sich keiner einzelnen App zuordnen.
SHARED_VENDORS = {"com.qtproject", "com.juce", "org.cups", "com.breakpad", "org.python", "com.android"}
# Sammel-Präfixe, unter denen viele verschiedene Hersteller Apps anbieten.
GENERIC_VENDORS = {"com.electron", "com.todesktop", "com.github", "io.github"}
TLDS = {"com", "org", "net", "de", "io", "us", "ai", "app", "dev", "co", "me",
        "eu", "uk", "ch", "at", "fr", "nl", "se", "tv", "info"}
GENERIC_WORDS = {"desktop", "helper", "update", "updater", "installer", "agent",
                 "client", "launcher", "electron", "macos", "app"}
# Systemordner in ~/Library/Caches, die nicht mit com.apple. beginnen.
SYSTEM_CACHES = {
    "amsdatamigratortool", "animoji", "arfilecache", "askpermissiond",
    "cleanup at startup", "cloudkit", "energykit", "familycircle",
    "familycircled", "features_config", "gamekit", "geoservices",
    "icloudmailagent", "jetpackcache", "passkit", "siritts",
}
BUNDLE_EXT = (".app", ".xpc", ".appex", ".framework", ".plugin", ".bundle",
              ".vst", ".vst3", ".component", ".aaxplugin", ".prefpane")
